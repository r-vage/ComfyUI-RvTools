"""Fit only the render copy of a Creator reference. Checkpoints retain the source pixels."""

from dataclasses import dataclass

import comfy.utils
import torch.nn.functional as F
from torch import Tensor

from ..runtime.node_debug import debug_event

MAX_FLASH_FRAMES = 6  # A quarter second at H3's 24 fps.
OPENING_WINDOW = MAX_FLASH_FRAMES + 3  # Confirm that the new view persists.


@dataclass(frozen=True)
class OpeningReference:
    pixels: Tensor
    keyframe: bool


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


def _structure(pixels):
    """Compare spatial detail independently of the average color of each channel."""
    return (pixels - pixels.mean(dim=(2, 3), keepdim=True)).flatten(1)


def opening_flash_frames(images, storage):
    """Detect a brief, nearly stationary copy of the reference followed by one hard jump."""
    reference = getattr(storage, "opening_reference", None)
    if reference is None or len(images) < 6 or images.shape[-1] != 3:
        return 0
    frames = opening_thumbnail(images[:OPENING_WINDOW])
    # Mean RGB differences on a 0–1 scale. Stop at the first sign of motion.
    distance = (frames - reference.pixels).abs().mean((1, 2, 3))
    steps = (frames[1:] - frames[:-1]).abs().mean((1, 2, 3))
    for count in range(1, len(frames) - 2):
        if distance[count - 1] > .06:
            return 0
        jump = steps[count - 1]
        if jump <= .015:
            continue
        if not (jump > .12 and distance[count:count + 3].min() > .1 and steps[count:count + 2].max() < .035):
            return 0
        # A non-positional reference may be redrawn slightly. Require a strong
        # structural match for it, longer holds and less exact keyframe copies.
        if not reference.keyframe or count > 3 or distance[:count].max() > .035:
            similarity = F.cosine_similarity(_structure(frames[:count]), _structure(reference.pixels))
            if not (similarity >= .9).all():
                return 0
        debug_event("H3", "Replaced opening reference flash", frames=count)
        return count
    return 0
