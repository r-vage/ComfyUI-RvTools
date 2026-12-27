"""Image-space transformations and native Qwen 2.1 sampling for Studio."""
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import torch
import torch.nn.functional as F

from .studio_config import bounded, fixed_size, local_size


def fit_reference(image, width, height):
    # Letterbox without stretching or cropping physique/garments. Retain precision.
    source_h, source_w = image.shape[1:3]
    scale = min(width / source_w, height / source_h)
    w, h = max(1, round(source_w * scale)), max(1, round(source_h * scale))
    resized = F.interpolate(image.movedim(-1, 1), size=(h, w), mode="bilinear", align_corners=False)
    left, top = (width - w) // 2, (height - h) // 2
    return F.pad(resized, (left, width - w - left, top, height - h - top), value=1).movedim(1, -1)


def dimensions(state, inputs, *, use_input=False):
    """Direct connections override individual edges. Smart Folder is read on request."""
    local_size(state)
    size = state["size"]
    folder = (inputs.get("folder_pipe") or {}) if use_input else {}
    edges = {}
    for key in ("width", "height"):
        value = inputs.get(key)
        if value is None:
            value = folder.get(key)
        if value is not None:
            edges[key] = value
    if use_input and not edges:
        raise ValueError("Connect width or height to Character Studio Inputs or enable dimensions in Smart Folder.")
    width, height = edges.get("width", size["width"]), edges.get("height", size["height"])
    if (any(type(n) is not int or not 32 <= n <= 8192 for n in (width, height))
            or width * height > 16 * 1024**2):
        raise ValueError("Studio supports 32–8192 pixels per edge and up to 16 megapixels.")
    if (width, height) != (size["width"], size["height"]):
        state["size"] = fixed_size(width, height)
    return [width, height]


def rgb(image):
    if image.shape[-1] == 4:
        return image[..., :3] * image[..., 3:] + (1 - image[..., 3:])
    return image[..., :3]


def resize(image, width, height):
    if image.shape[1:3] == (height, width):
        return image
    return F.interpolate(image.movedim(-1, 1), (height, width), mode="bilinear",
                         align_corners=False, antialias=True).movedim(1, -1)


def frame(image, size, framing, mask=None):
    """Resample both sources in a single pass through the same crop."""
    width, height = size
    x, y, zoom = framing
    h, w = image.shape[1:3]
    scale = min(w / width, h / height) / zoom
    cw, ch = max(1, round(width * scale)), max(1, round(height * scale))
    left, top = round((w - cw) * x), round((h - ch) * y)
    if mask is not None:
        if mask.shape != image.shape[:3]:
            raise ValueError("Connect a mask with the original scene dimensions.")
        image = torch.cat((image, mask[..., None]), dim=-1)
    result = resize(image[:, top:top + ch, left:left + cw], width, height)
    return (result[..., :-1], result[..., -1]) if mask is not None else (result, None)


def crop(image, box):
    h, w = image.shape[1:3]
    left, top, right, bottom = box
    return image[:, int(h * top):math.ceil(h * bottom), int(w * left):math.ceil(w * right)]


def portrait_crop(image, state):
    """Make the selected pixels Qwen's edit canvas without adding space for a torso."""
    face = crop(image, state["crop"])
    h, w = face.shape[1:3]
    width, height = state["dimensions"]
    scale = min(width / w, height / h)
    return resize(rgb(face), max(1, round(w * scale)), max(1, round(h * scale)))


def detect(image, state):
    from ..detection.detailer_models import yolo_regions

    boxes = yolo_regions([image], {"yolo_model": state["detector"], "threshold": .3, "detection_device": "auto",
                                   "detection": "all", "nms_iou": .5})[0]
    if not boxes:
        raise ValueError("No face detected. Adjust the crop manually or choose another face detector.")
    x1, y1, x2, y2 = max(boxes, key=lambda b: b["confidence"])["bbox"]
    h, w = image.shape[1:3]
    side = min(max(x2 - x1, y2 - y1) * state["padding"], w, h)
    left = max(0, min(w - side, (x1 + x2 - side) / 2))
    top = max(0, min(h - side, (y1 + y2 - side) / 2))
    return [left / w, top / h, (left + side) / w, (top + side) / h]


def placement(image, mask, state):
    mode = state["mask_mode"]
    if mode == "connected" and mask is None:
        raise ValueError("Import a connected mask or choose a drawn mask.")
    image, base = frame(rgb(image), state["dimensions"], state["framing"],
                        mask if mode in ("connected", "combined") else None)
    width, height = state["dimensions"]
    canvas = Image.new("L", (width, height))
    draw = ImageDraw.Draw(canvas)
    if mode in ("rectangle", "combined"):
        x1, y1, x2, y2 = state["rect"]
        draw.rectangle((int(x1 * width), int(y1 * height), math.ceil(x2 * width) - 1, math.ceil(y2 * height) - 1), 255)
    if mode in ("paint", "combined"):
        for stroke in state["strokes"]:
            points = [(round(bounded(x, 0, 1) * width), round(bounded(y, 0, 1) * height)) for x, y in stroke["points"]]
            thickness = max(1, round(bounded(stroke["size"], .001, 1) * min(width, height)))
            if points:
                draw.line([*points, points[-1]], fill=0 if stroke["erase"] else 255, width=thickness, joint="curve")
                r = thickness / 2
                for x, y in (points[0], points[-1]):
                    draw.ellipse((x - r, y - r, x + r, y + r), fill=0 if stroke["erase"] else 255)
    if state["feather"]:
        canvas = canvas.filter(ImageFilter.GaussianBlur(state["feather"]))
    painted = torch.from_numpy(np.asarray(canvas, dtype=np.float32) / 255)[None]
    return image, painted if base is None else torch.maximum(base, painted)


def settings(state, pipe, action=None):
    values = state["sampler"].copy()
    if values.pop("inherit"):
        values.update({k: pipe[k] for k in ("steps", "sampler_name", "scheduler", "cfg", "denoise") if k in pipe})
    bounded(values["steps"], 1, 1000)
    bounded(values["cfg"], 0, 100)
    bounded(values["denoise"], .001, 1)
    # The rear already has a dressed person to match. Starting it from the
    # grey pixels as well can leave the entire figure unpainted.
    if action == "front" and state["mode"] == "proportions" and state.get("edit_silhouette", True):
        values["edit_silhouette"] = True
        # KSampler truncates steps / denoise. Skip at least one full-noise
        # step even on short schedules so the initial image contributes.
        steps = values["steps"]
        values["denoise"] = min(.95, steps / (steps + 1), values["denoise"])
    return values


def conditioning_images(references):
    """Image 1 defines the latent. Bound the other vision inputs to Qwen's default pixel budget."""
    images = {}
    for i, value in enumerate(references, 1):
        image = rgb(value)
        height, width = image.shape[1:3]
        if i > 1 and width * height > 1024**2:
            scale = 1024 / math.sqrt(width * height)
            image = resize(image, max(1, round(width * scale / 32)) * 32,
                           max(1, round(height * scale / 32)) * 32)
        images[f"image_{i}"] = image
    return images


def sample(pipe, settings, prompt, references, seed):
    import nodes
    from comfy_extras.nodes_qwen import QwenImage21Cache, TextEncodeQwenImage21

    if any(pipe.get(k) is None for k in ("model", "clip", "vae")):
        raise ValueError("Connect a Qwen Image 2.1 Smart Model Loader with model, CLIP and VAE.")
    vae = pipe["vae"]
    height, width = references[0].shape[1:3]
    images = conditioning_images(references)
    positive, negative, latent = TextEncodeQwenImage21.execute(
        pipe["clip"], prompt, settings["negative"], vae, 0, images).result
    if settings.get("edit_silhouette"):
        # Qwen supplies a blank sampling canvas plus a VAE encoding of each
        # reference. Keep the background and one cell along the guide edge.
        # Starting from the solid gray interior can reproduce the mannequin.
        encoded = positive[0][1].get("reference_latents")
        if not encoded or encoded[0].shape != latent["samples"].shape:
            raise ValueError("Qwen did not return a matching guide latent. Disable Edit silhouette to use reference mode.")
        guide = encoded[0]
        # Studio draws on .945 white with the figure below .90. Area sampling
        # follows the encoder's rounded size even for custom working dimensions.
        outside = (images["image_1"][:, None, :, :, 0] > .90).float()
        keep = F.max_pool2d(F.interpolate(outside, size=guide.shape[-2:], mode="area"), 3, 1, 1)
        fmt = pipe["model"].get_model_object("latent_format")
        initial = fmt.process_out(fmt.process_in(guide) * keep.to(guide))
        latent = dict(latent, samples=initial)
    model = QwenImage21Cache.execute(pipe["model"], "auto", "default").result[0]
    samples = nodes.common_ksampler(model, seed, settings["steps"], settings["cfg"], settings["sampler_name"],
                                   settings["scheduler"], positive, negative, latent, denoise=settings["denoise"])[0]
    decoded = (vae.decode_tiled if settings["tiled"] else vae.decode)(samples["samples"])
    # The native encoder rounds latent dimensions to 32. Honor the exact folder size.
    return resize(rgb(decoded[:, 0] if decoded.ndim == 5 else decoded).cpu(), width, height)
