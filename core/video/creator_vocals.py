"""Optional vocal guide for the timeline. Never retain the separator or change the mix."""
from pathlib import Path
from threading import Lock

import comfy.model_management as mm
import folder_paths
import torch
from comfy.audio import resample

from .creator_media import audio_key
from .video_loader import file_version

_lock = Lock()
_cache = {}
_RATE = 44100
_MODEL = "melbandroformer_fp16.safetensors"


def _separator():
    from nodes import NODE_CLASS_MAPPINGS

    loader = NODE_CLASS_MAPPINGS.get("MelBandRoFormerModelLoader")
    sampler = NODE_CLASS_MAPPINGS.get("MelBandRoFormerSampler")
    if not loader or not sampler:
        raise ValueError("Isolate vocals needs ComfyUI-MelBandRoFormer. Install it or select another conditioning track.")
    names = [name for name in folder_paths.get_filename_list("diffusion_models")
             if Path(name).name.casefold() == _MODEL]
    if len(names) != 1:
        raise ValueError("Isolate vocals needs one MelBandRoformer_fp16.safetensors under models/diffusion_models.")
    path = folder_paths.get_full_path_or_raise("diffusion_models", names[0])
    return loader, sampler, names[0], (path, file_version(path))


@torch.inference_mode()
def isolate_vocals(soundtrack):
    """Separate the fitted recording once, preserving its channel count, clock and sample boundaries."""
    if soundtrack is None:
        raise ValueError("Select a soundtrack before choosing Isolate vocals for conditioning.")
    wave, rate = soundtrack["waveform"], soundtrack["sample_rate"]
    if wave.ndim != 3 or wave.shape[0] != 1 or wave.shape[1] not in (1, 2) or not wave.shape[-1]:
        raise ValueError("Isolate vocals needs one mono or stereo soundtrack.")
    with _lock:
        loader, sampler, name, version = _separator()
        key = (version, audio_key(soundtrack), wave.shape)
        if key in _cache:
            return {"waveform": _cache[key].clone(), "sample_rate": rate}
        # The sampler computes its overlap and reflection boundaries at its native rate.
        native = resample(wave.detach().float().cpu(), rate, _RATE)
        device = mm.get_torch_device()
        if device.type != "cpu":
            # The extension moves its own network and eight-second working windows.
            mm.free_memory(2 * 1024**3 + 4 * native.nbytes, device)
        model = loader().loadmodel(name)[0]
        try:
            voice = sampler().process(model, {"waveform": native, "sample_rate": _RATE})[0]
        finally:
            model.to("cpu")
        stem = voice["waveform"].detach().float().cpu()
        if (voice["sample_rate"] != _RATE or stem.ndim != 3 or stem.shape[0] != 1
                or stem.shape[1] not in (wave.shape[1], 2) or stem.shape[-1] != native.shape[-1]
                or not torch.isfinite(stem).all()):
            raise ValueError("MelBand RoFormer returned an invalid vocal track. Check the separator model.")
        if wave.shape[1] == 1:
            stem = stem.mean(dim=1, keepdim=True)
        stem = resample(stem, _RATE, rate)[..., :wave.shape[-1]].contiguous()
        _cache.clear()
        if stem.nbytes <= 64 * 1024**2:
            _cache[key] = stem.clone()
        return {"waveform": stem, "sample_rate": rate}
