"""Fit only the render copy of a Creator reference. Checkpoints retain the source pixels."""

import comfy.utils
import torch.nn.functional as F


def fit_reference(image, metadata, width=None, height=None, *, legacy_crop=None):
    creator = (metadata or {}).get("creator") or {}
    mode = creator.get("image_fit", "legacy")
    if image is None or (mode == "legacy" and legacy_crop is None):
        return image
    if width is None:
        width, height = creator["canvas"]
    pixels = image[:1, ..., :3]
    if mode == "legacy":
        return comfy.utils.common_upscale(pixels.movedim(-1, 1), width, height, "lanczos", legacy_crop).movedim(1, -1)
    if image.shape[-1] == 4:
        pixels = pixels * image[:1, ..., 3:4]
    h, w = pixels.shape[1:3]
    if (w, h) == (width, height):
        return pixels
    frame = pixels.movedim(-1, 1)
    if mode == "crop":
        return comfy.utils.common_upscale(frame, width, height, "lanczos", "center").movedim(1, -1)
    scale = min(width / w, height / h)
    w, h = max(1, round(w * scale)), max(1, round(h * scale))
    frame = comfy.utils.common_upscale(frame, w, h, "lanczos", "disabled")
    left, top = (width - w) // 2, (height - h) // 2
    return F.pad(frame, (left, width - w - left, top, height - h - top)).movedim(1, -1)
