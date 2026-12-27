"""Optional, reversible outline fitting for centered white-background Studio views."""

import numpy as np
from scipy.interpolate import PchipInterpolator
import torch


def _profile(image):
    """Measure separate torso spans at the chest, waist and hips in standing-height units."""
    pixels = image[0, ..., :3].detach().cpu().float().numpy()
    h, w = pixels.shape[:2]
    border = max(1, w // 20)
    edges = np.concatenate((pixels[:, :border], pixels[:, -border:]), axis=1)
    bg = np.median(edges, axis=1, keepdims=True)
    if bg.mean() < .76 or np.mean(np.abs(edges - bg) > .12) > .04:
        raise ValueError("Fit needs a single standing character against a plain light background.")
    mask = np.max(np.abs(pixels - bg), axis=2) > .105
    rows = np.flatnonzero(mask.sum(axis=1) > w * .019)
    if not len(rows) or rows[-1] - rows[0] < h * .55:
        raise ValueError("Fit needs a full-length standing character.")
    top, height = rows[0], rows[-1] - rows[0]
    y = (np.arange(h) - top) / height
    # Follow the connected span through the center, excluding separated arms.
    mid = w // 2
    left = mid - np.argmin(mask[:, :mid][:, ::-1], axis=1)
    right = mid + np.argmin(mask[:, mid:], axis=1)
    widths = (right - left) / height
    centers = (left + right) / 2
    valid = (widths > .064) & (widths < .32) & (np.abs(centers - mid) < .055 * height)
    arms = ((left - np.argmax(mask, axis=1) > .018 * height)
            & (w - np.argmax(mask[:, ::-1], axis=1) - right > .018 * height))

    def band(start, end, percentile, separate=False, optional=False):
        chosen = valid & (y >= start) & (y <= end)
        if separate:
            chosen &= arms
        if chosen.sum() < max(2, height * .004):
            if optional:
                # Sleeves can obscure the upper outline. Leave that region alone.
                return np.nan, np.nan
            raise ValueError("Cannot separate the torso from the arms. Use a straight view with arms held apart.")
        return np.percentile(widths[chosen], percentile), np.median(centers[chosen])

    measurements = [band(.23, .30, 85, True, True), band(.32, .375, 10, True), band(.425, .49, 90)]
    spans, offsets = np.array(measurements).T
    offsets = offsets[np.isfinite(offsets)]
    if np.ptp(offsets) > height * .04:
        raise ValueError("Fit needs a centered, upright front or rear view.")
    return y, height, np.median(offsets), spans


def outline_instructions(image, guide):
    """Translate visible guide differences into directions for a Qwen edit."""
    try:
        target = _profile(guide)[-1]
        actual = _profile(image)[-1]
    except ValueError:
        # A photograph with a busy background can still be edited by Qwen.
        return ""
    edits = []
    for label, change in zip(("chest", "waist", "hips"), target / actual - 1, strict=True):
        if np.isfinite(change) and abs(change) >= .04:
            direction = "narrower" if change < 0 else "wider"
            edits.append(f"Make the {label} about {abs(change):.0%} {direction} than in <image1>.")
    return " ".join(edits)


def fit_outline(image, guide):
    """Adjust only horizontal distances near the torso, tapering to zero before the knees."""
    _, _, _, target = _profile(guide)
    y, height, center, actual = _profile(image)
    if np.isnan(target[0]) or np.isnan(actual[0]):
        target[0] = actual[0] = actual[1]
    radius = actual * height / 2
    # Limit deformation for wide garments or a partially occluded outline.
    delta = radius * np.clip(target / actual - 1, -.28, .28)
    delta[np.abs(delta) < 1] = 0
    if not delta.any():
        return image
    knots = [.15, .25, .28, .345, .48, .67]
    change = PchipInterpolator(knots, [0, delta[0], *delta, 0])
    edge = PchipInterpolator(knots, [radius[0], radius[0], *radius, radius[-1]])
    result = image.clone()
    width = image.shape[2]
    x = np.arange(width, dtype=np.float32)
    distance = np.abs(x - center)
    start, stop = np.searchsorted(y, [knots[0], knots[-1]])
    # Sample rows in strips to bound scratch memory at the largest Studio resolutions.
    for row in range(start, stop, 64):
        section = slice(row, min(row + 64, stop))
        shift = change(y[section])[:, None]
        boundary = edge(y[section])[:, None] + shift
        weight = np.minimum(distance / boundary, np.maximum(0, 1 - (distance - boundary) / (.085 * height)))
        mapped = x - np.sign(x - center) * shift * weight
        position = torch.as_tensor(mapped, device=image.device, dtype=torch.float32).clamp_(0, width - 1)
        lo = position.long()
        src = image[0, section]
        indices = lo[..., None].expand_as(src)
        result[0, section] = torch.lerp(src.gather(1, indices), src.gather(1, (indices + 1).clamp_max(width - 1)),
                                        (position - lo)[..., None].to(image.dtype))
    return result
