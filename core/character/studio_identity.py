"""Isolate the head from a single portrait without changing the source or outfit."""
import json
from pathlib import Path

import torch
import torch.nn.functional as F

from .studio_media import resize, rgb


def _head_classes(logits):
    # CelebAMask-HQ face parsing order. Some releases label the lower lip
    # as neck and the garment as an earring in config.json.
    score = logits.softmax(0)
    skin = score[1] > .5
    if not skin.any():
        return None
    head = score[1:14].sum(0)
    # Long hair can follow the outfit down the torso. Stop just below the jaw.
    bottom = int(torch.where(skin)[0].max()) + 2
    head[bottom:] = 0
    return head


def _parsed_mask(image, folder):
    config = json.loads((folder / "config.json").read_text("utf-8"))
    labels = config.get("id2label", {})
    if (config.get("model_type") != "segformer" or len(labels) != 19
            or not labels.get("13", "").startswith("hair") or not labels.get("1", "").startswith("skin")):
        return None

    from transformers import SegformerForSemanticSegmentation, SegformerImageProcessor
    from ..detection.detection_matting import local_model

    def load():
        processor = SegformerImageProcessor.from_pretrained(folder, local_files_only=True)
        model = SegformerForSemanticSegmentation.from_pretrained(folder, local_files_only=True, use_safetensors=True)
        return model.eval(), processor

    # Keep the diffusion model resident. The parser sees one 512 px portrait.
    with local_model(load, "cpu") as (model, processor, device):
        inputs = processor(images=image.movedim(-1, 1), do_rescale=False, return_tensors="pt")
        return _head_classes(model(**inputs.to(device)).logits[0])


def _head_mask(image):
    import folder_paths
    from ..detection.detailer_models import yolo_files, yolo_regions

    folder = Path(folder_paths.models_dir) / "face_parsing"
    if all((folder / f).is_file() for f in ("config.json", "model.safetensors", "preprocessor_config.json")):
        mask = _parsed_mask(image, folder)
        if mask is not None:
            return mask
    available = yolo_files()
    for name in ("segm/Anzhc HeadHair seg y8m.pt", "segm/Anzhc HeadHair seg y8n.pt"):
        if name in available:
            regions = yolo_regions([image], {"yolo_model": name, "detection_device": "cpu",
                                             "detection": "all", "threshold": .3, "nms_iou": .5})[0]
            region = max(regions, key=lambda r: r["confidence"], default={})
            if "mask" in region:
                return torch.as_tensor(region["mask"])
            break
    return None


def head_only(image):
    """Keep the largest head on white. A manual crop still works without local masks."""
    pixels = rgb(image)
    mask = _head_mask(pixels)
    if mask is None:
        return image
    import cv2

    count, labels, stats, _ = cv2.connectedComponentsWithStats((mask > .5).byte().numpy())
    if count < 2:
        return image
    component = 1 + stats[1:, cv2.CC_STAT_AREA].argmax()
    x, y, w, h = stats[component, :4]
    height, width = pixels.shape[1:3]
    scale_x, scale_y = width / mask.shape[1], height / mask.shape[0]
    left, top = int(x * scale_x), int(y * scale_y)
    right, bottom = round((x + w) * scale_x), round((y + h) * scale_y)
    if right <= left or bottom <= top:
        return image
    # Feather only inside the outline so the background cannot bleed into a collar.
    alpha = mask * torch.from_numpy(labels == component)
    alpha = F.interpolate(alpha[None, None], (height, width), mode="bilinear", align_corners=False)[0, 0]
    alpha = ((alpha[top:bottom, left:right] - .5) * 2).clamp(0, 1)
    region = pixels[:, top:bottom, left:right]
    head = torch.lerp(torch.ones_like(region), region, alpha[..., None])
    h, w = head.shape[1:3]
    side = max(h, w) + 2 * max(1, round(max(h, w) * .05))
    x, y = (side - w) // 2, (side - h) // 2
    square = F.pad(head, (0, 0, x, side - w - x, y, side - h - y), value=1)
    size = min(height, width)
    return resize(square, size, size)
