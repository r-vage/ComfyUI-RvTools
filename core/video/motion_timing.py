"""Sample RGB footage on the model clock before extracting motion controls."""
from dataclasses import replace
from fractions import Fraction
import math

import numpy as np
import torch

from .video_timing import VideoTiming, _rgb_array, check_media_interrupt


def _between(first, second):
    from ..image.image_morph import MorphPair

    # Avoid morphing a hard cut even if scene detection is disabled. Compare
    # small RGB samples so changes between equally bright colors count too.
    step = max(1, max(first.shape[:2]) // 96)
    a = first[::step, ::step].astype(np.int16)
    if np.abs(a - second[::step, ::step]).mean() > 40 or np.array_equal(first, second):
        return None
    return MorphPair(*(torch.from_numpy(frame.copy()).float().div_(255) for frame in (first, second)))


def _sample(source, timing, joins):
    """Keep only the adjacent frames and reuse the pair for slow sources."""
    frames = iter(source.frames())
    try:
        left = right = None
        index = -1
        times = source.timing.timestamps
        for moment in timing.timestamps:
            check_media_interrupt()
            while index < 0 or (index + 1 < len(times) and times[index + 1] <= moment):
                check_media_interrupt()
                left = right if right is not None else _rgb_array(next(frames))
                index += 1
                right = pair = None
            if moment == times[index] or index + 1 == len(times) or index + 1 in joins:
                yield left
                continue
            if right is None:
                right = _rgb_array(next(frames))
                pair = _between(left, right)
            if pair is None:
                yield left
            else:
                fraction = (moment - times[index]) / source.timing.durations[index]
                yield pair.frame(float(fraction)).mul_(255).round_().clamp_(0, 255).byte().numpy()
    except StopIteration as exc:
        raise ValueError("Motion footage ended before its recorded timestamps.") from exc
    finally:
        if close := getattr(frames, "close", None):
            close()


def matches_rgb(mode, *, prepared):
    return mode == "Reference footage" or (not prepared and mode != "Prepared control video")


def match_guide_rate(source, fps, mode, *, prepared):
    """Interpolate RGB footage only. Prepared outlines and keypoints are already controls."""
    if matches_rgb(mode, prepared=prepared):
        return match_motion_rate(source, fps)
    return source


def match_motion_rate(source, fps, *, joins=()):
    """Keep the original audio and round only the final partial frame up."""
    if not fps:
        return source
    step = Fraction(1, fps)
    if all(value == step for value in source.timing.durations):
        return source
    timing = VideoTiming.constant(math.ceil(source.timing.duration * fps), fps)
    boundaries = {first for _, first, _ in source.timing.spans}
    boundaries.update(joins)
    return replace(source, timing=timing, frames=lambda: _sample(source, timing, boundaries))
