"""Save just the H3 latents needed to continue the selected Studio takes."""
from pathlib import Path

import torch
from safetensors import safe_open
from safetensors.torch import save_file

from .frame_timeline import FrameTimeline
from .h3_keystone import HELD
from .minimax_h3_clips import H3ClipPlan
from .minimax_h3_segment_plan import H3_FPS, PROTECTED_FRAMES
from .reference_fit import opening_flash_frames


def enabled(plan):
    meta = plan.source_metadata if isinstance(plan, H3ClipPlan) else plan.get("source_metadata")
    return (meta or {}).get("h3_anti_drift") is True


def history_frames(plan, index):
    if isinstance(plan, H3ClipPlan):
        return plan.clips[index].motion_frames
    task = plan["tasks"][index]
    return task["crop_start_frames"] if task["has_continuity"] else 0


def anchor_index(plan, index):
    """Follow actual protected joins, stopping at a fresh start or a shorter guide."""
    while index and history_frames(plan, index) == PROTECTED_FRAMES:
        index -= 1
    return index


def _file(source, index):
    # The verified take owns the sidecar, including when a previous take is reselected.
    media = (source.chunks[index].path if isinstance(source, FrameTimeline)
             else source.videos[index].get_stream_source())
    path = Path(str(media) + ".h3.safetensors")
    if path.is_symlink():
        raise ValueError("Invalid H3 continuation file.")
    return path


def copy_prefix(source, target, count):
    from .video_resume import _copy_media

    for index in range(count):
        path = _file(source, index)
        if path.is_file():
            _copy_media(path, _file(target, index))


def _read(source, index, field, target):
    path = _file(source, index)
    if not path.is_file():
        raise ValueError(f"H3 anti-drift needs the saved context for part {index + 1}. Retake it and pick the new take.")
    with safe_open(path, framework="pt", device="cpu") as data:
        if field not in data.keys() or data.get_slice(field).get_shape() != list(target.shape):
            raise ValueError(f"Incompatible H3 {field} in part {index + 1}.")
        value = data.get_tensor(field)
        if not value.is_floating_point() or not torch.isfinite(value).all():
            raise ValueError(f"Invalid H3 {field} in part {index + 1}.")
        target.copy_(value)


def protect(latent, previous, index, anchor):
    from comfy.nested_tensor import NestedTensor
    from comfy_extras.nodes_minimax_h3 import temporal_shape

    video, audio = latent["samples"].tensors
    video = video.clone()
    _read(previous, index - 1, "tail", video[:, :, :HELD])
    _read(previous, anchor, "anchor", video[:, :, :1])
    weights = torch.ones_like(video, dtype=torch.float32)
    weights[:, :, 0] = 0
    weights[:, :, 1:HELD] = torch.linspace(1., 0., HELD - 1, device=video.device)[:, None, None]
    if "noise_mask" in latent:
        # Source audio and lip-sync already have their exact timed, frozen excerpt.
        audio_mask = latent["noise_mask"].tensors[1]
    else:
        ticks = temporal_shape(PROTECTED_FRAMES)[2]
        audio = audio.clone()
        _read(previous, index - 1, "audio", audio[..., :ticks])
        audio_mask = torch.ones_like(audio, dtype=torch.float32)
        audio_mask[..., :ticks] = 0
    return {**latent, "samples": NestedTensor((video, audio)), "noise_mask": NestedTensor((weights, audio_mask))}


def capture(samples, images, crop, keep, vae, storage, *, fresh):
    from comfy_extras.nodes_minimax_h3 import AUDIO_LATENT_FPS, temporal_shape

    if keep < PROTECTED_FRAMES:
        return {}
    video, audio = samples["samples"].tensors
    end = crop + keep
    aligned, slots, _ = temporal_shape(end)
    if aligned == end:
        tail = video[:, :, slots - HELD:slots]
    else:
        # H3 pads to 17k+5. Encoding the exact visible window here prevents the
        # discarded motion beyond the cut from becoming the next starting pose.
        tail = vae.encode(images[end - PROTECTED_FRAMES:end, ..., :3])
    audio_end = round(end * AUDIO_LATENT_FPS / H3_FPS)
    ticks = temporal_shape(PROTECTED_FRAMES)[2]
    result = {"tail": tail, "audio": audio[..., audio_end - ticks:audio_end]}
    if fresh:
        first = crop + opening_flash_frames(images[crop:end], storage)
        result["anchor"] = (vae.encode(images[first:first + 1, ..., :3]) if first else video)[:, :, :1]
    # Never retain a view of the full sampled window or share storage between fields.
    return {name: part.detach().to(device="cpu", copy=True).contiguous() for name, part in result.items()}


def save(source, index, context):
    if context:
        save_file(context, _file(source, index))
