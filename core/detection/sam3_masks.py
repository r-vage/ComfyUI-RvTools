"""Box-guided image segmentation with ComfyUI's native SAM3 and SAM3.1 decoder."""

import re
from contextlib import contextmanager
from functools import partial
from pathlib import Path

import torch
import torch.nn.functional as F

from .detection_matting import model_session
from ..llm.text_encoders import file_signature

DEFAULT = "sam3/sam3-fp16.safetensors"
_CHECKPOINT = re.compile(r"sam[-_ ]?3(?!d)", re.IGNORECASE)
_SIZE = 1008  # Native interactive decoder coordinates, in pixels.
_BOX_BATCH = 8


def _roots(folder):
    import folder_paths

    roots = [Path(folder_paths.models_dir) / folder] if getattr(folder_paths, "models_dir", None) else []
    if folder in getattr(folder_paths, "folder_names_and_paths", {}):
        roots.extend(map(Path, folder_paths.get_folder_paths(folder)))
    return tuple(dict.fromkeys(root.resolve() for root in roots))


def _valid(folder, relative):
    return (
        folder in ("sam3", "checkpoints")
        and relative.lower().endswith(".safetensors")
        and not any(c in relative for c in "\\:\0")
        and all(part not in ("", ".", "..") for part in relative.split("/"))
        and (folder == "sam3" or _CHECKPOINT.match(Path(relative).name) is not None)
    )


def resolve(name):
    if not isinstance(name, str) or len(name) > 1024:
        raise ValueError("Invalid SAM3 checkpoint name.")
    folder, _, relative = name.partition("/")
    if not _valid(folder, relative):
        raise ValueError("Choose a local SAM3 safetensors file from models/sam3 or models/checkpoints.")
    for root in _roots(folder):
        path = (root / relative).resolve()
        if path.is_relative_to(root) and path.suffix.lower() == ".safetensors" and path.is_file():
            return path
    raise FileNotFoundError(f"SAM3 checkpoint {name!r} is unavailable. Choose a local SAM3 or SAM3.1 file.")


def checkpoints():
    import folder_paths

    names = set()
    for folder in ("sam3", "checkpoints"):
        # ComfyUI caches the general checkpoint catalog. Never inspect unrelated weights.
        if folder == "checkpoints" and folder in getattr(folder_paths, "folder_names_and_paths", {}):
            entries = (Path(f).as_posix() for f in folder_paths.get_filename_list(folder))
        else:
            entries = (p.relative_to(root).as_posix() for root in _roots(folder) for p in root.rglob("*"))
        for relative in entries:
            if not _valid(folder, relative):
                continue
            name = f"{folder}/{relative}"
            try:
                resolve(name)
            except (OSError, ValueError, RuntimeError):
                continue
            names.add(name)
    return sorted(names, key=lambda n: (n != DEFAULT, n.casefold()))


def signature(name):
    try:
        return file_signature(resolve(name))
    except FileNotFoundError:
        return ("missing", name)


def _load(path, target):
    from safetensors import safe_open

    try:
        import comfy.sd
        from comfy.ldm.sam3.detector import SAM3Model
    except ImportError as exc:
        raise RuntimeError("SAM3 needs ComfyUI with native SAM3 image support. Update ComfyUI or select SAM2.") from exc
    # Check the architecture before passing anything to the general ComfyUI model loader.
    with safe_open(str(path), framework="pt", device="cpu") as weights:
        keys = set(weights.keys())
    multiplex = "detector.backbone.vision_backbone.propagation_convs.0.conv_1x1.weight" in keys
    decoder = "tracker.model.interactive_sam_prompt_encoder." if multiplex else "tracker.sam_prompt_encoder."
    if (
        not {
            "detector.backbone.vision_backbone.trunk.blocks.0.attn.qkv.weight",
            "detector.transformer.decoder.query_embed.weight",
            decoder + "point_embeddings.0.weight",
        }
        <= keys
    ):
        raise ValueError(f"{path.name} is not a native SAM3 or SAM3.1 interactive segmentation checkpoint.")
    if not hasattr(SAM3Model, "forward_segment"):
        raise RuntimeError("Update ComfyUI for SAM3 box guidance or select SAM2.")
    dtype = (
        torch.float16
        if target.type == "cuda" and comfy.model_management.should_use_fp16(device=target)
        else torch.float32
    )
    options = {"load_device": target, "offload_device": torch.device("cpu"), "dtype": dtype}
    return comfy.sd.load_diffusion_model(str(path), model_options=options, disable_dynamic=target.type == "cpu")


@contextmanager
def _model(name, device):
    import comfy.model_management as mm

    path = resolve(name)
    with model_session(device) as target:
        managed = target.type != "cpu"
        if managed and not hasattr(mm, "unload_model_and_clones"):
            raise RuntimeError("Update ComfyUI for native SAM3 model management or select SAM2.")
        patcher = _load(path, target)
        try:
            if managed:
                mm.load_model_gpu(patcher)
            else:
                # Forced CPU bypasses ComfyUI's accelerator patcher. Linear
                # layers can still have FP16 storage despite the FP32 plan.
                patcher.model.diffusion_model.float()
            yield patcher.model.diffusion_model, target
        finally:
            if managed:
                mm.unload_model_and_clones(patcher)


def _masks(model, target, frame, boxes, center):
    import comfy.model_management as mm
    import comfy.utils

    height, width = frame.shape[1:3]
    rgb = frame[..., :3].movedim(-1, 1)
    image = comfy.utils.common_upscale(rgb, _SIZE, _SIZE, "bilinear", crop="disabled").to(target, model.dtype)
    scale = torch.tensor([_SIZE / width, _SIZE / height], device=target)
    # A batch of independent box prompts shares a single image embedding. Bound
    # decoder scratch space even for a frame with hundreds of detections.
    for start in range(0, len(boxes), _BOX_BATCH):
        mm.throw_exception_if_processing_interrupted()
        batch = boxes[start : start + _BOX_BATCH]
        corners = torch.as_tensor(batch, dtype=torch.float32, device=target).reshape(-1, 2, 2) * scale
        points = None
        if center:
            points = {
                "point_coords": corners.mean(dim=1, keepdim=True),
                "point_labels": torch.ones((len(batch), 1), dtype=torch.int32, device=target),
            }
        logits = model.forward_segment(image, box_inputs=corners.to(model.dtype), point_inputs=points)
        if logits.ndim != 4 or logits.shape[:2] != (len(batch), 1):
            raise ValueError("SAM3 must return one mask per selected box.")
        for mask in logits:
            mm.throw_exception_if_processing_interrupted()
            resized = F.interpolate(mask[None].float(), size=(height, width), mode="bilinear", align_corners=False)
            yield (resized[0, 0] > 0).cpu().numpy()


@contextmanager
def predictor(name, device):
    with _model(name, device) as (model, target):
        yield partial(_masks, model, target)
