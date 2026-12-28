"""Fit only the render copy of a Creator reference. Checkpoints retain the source pixels."""

import comfy.utils
import torch.nn.functional as F

from ..runtime.node_debug import debug_event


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


def opening_thumbnail(images):
    """Keep only a small RGB sample for comparison after the warmup trim."""
    pixels = images.detach()[..., :3].movedim(-1, 1)
    return F.interpolate(pixels, size=(32, 32), mode="area").float().cpu()


def opening_flash_frames(images, storage):
    """Detect a brief, nearly stationary copy of the guide followed by one hard jump."""
    reference = getattr(storage, "opening_reference", None)
    if reference is None or len(images) < 6 or images.shape[-1] != 3:
        return 0
    frames = opening_thumbnail(images[:6])
    # Mean RGB differences on a 0–1 scale. Require both a close match to
    # the guide and three stable frames after the change. Leave motion alone.
    distance = (frames - reference).abs().mean((1, 2, 3))
    steps = (frames[1:] - frames[:-1]).abs().mean((1, 2, 3))
    for count in (1, 2, 3):
        if distance[count - 1] > .035:
            break
        jump = steps[count - 1]
        if jump > .12 and distance[count:count + 3].min() > .1 and steps[count:count + 2].max() < .035:
            debug_event("H3", "Replaced opening reference flash", frames=count)
            return count
        if jump > .015:
            break
    return 0
