"""Branch-local PuLID support for Nunchaku FLUX.

Adapted from ComfyUI-nunchaku/nodes/models/pulid.py (Apache-2.0).
"""

from contextlib import contextmanager, nullcontext
from functools import partial
from pathlib import Path

import comfy.model_management
import folder_paths
import torch

from ....extern.nunchaku_compat import suppress_pulid_dependency_deprecations
from ...runtime.logger import log
from .lora_adapters import copy_flux_wrapper
from .validation import resolve_clip_file, resolve_model_file

_LOG = "Nunchaku PuLID"
_MISSING = object()


def _flux(model):
    from ..nunchaku_wrapper import ComfyFluxWrapper

    wrapper = model.get_model_object("diffusion_model")
    wrapper = getattr(wrapper, "_orig_mod", wrapper)
    if ComfyFluxWrapper is None:
        raise RuntimeError("Nunchaku FLUX is unavailable. Check your Nunchaku, PyTorch and CUDA installation.")
    if not isinstance(wrapper, ComfyFluxWrapper):
        raise TypeError("Select a Nunchaku FLUX model loaded by Smart Model Loader [RvTools].")
    return wrapper


@contextmanager
def _identity_context(transformer):
    # Nunchaku attaches a module during construction. Leaving it on the shared
    # transformer leaks state across branches and breaks strict LoRA state loads.
    block = transformer.transformer_blocks[0]
    previous = getattr(block, "pulid_ca", _MISSING)
    try:
        yield block
    finally:
        if previous is _MISSING:
            if hasattr(block, "pulid_ca"):
                del block.pulid_ca
        else:
            block.pulid_ca = previous


def _pipeline_class():
    try:
        from nunchaku.pipeline.pipeline_flux_pulid import PuLIDPipeline
    except (ImportError, OSError) as exc:
        raise RuntimeError(
            "Nunchaku PuLID needs a compatible Nunchaku build, InsightFace, ONNX Runtime and FaceXLib."
        ) from exc
    return PuLIDPipeline


def load_pipeline(model, pulid_file, eva_clip_file, provider):
    wrapper = _flux(model)
    if provider not in ("CPU", "CUDA", "ROCm"):
        raise ValueError("Invalid InsightFace provider.")
    if Path(pulid_file).suffix.lower() != ".safetensors":
        raise ValueError("Select a PuLID FLUX safetensors model.")
    pulid = resolve_model_file("pulid", pulid_file, reference_type="pulid")
    eva = resolve_clip_file(eva_clip_file)
    if eva.path.suffix.lower() not in {".pt", ".pth", ".bin"}:
        raise ValueError("Select an EVA CLIP checkpoint for Nunchaku PuLID.")
    if provider == "ROCm":
        log.warning(_LOG, "Nunchaku uses its GPU provider list. Check ONNX Runtime for CPU fallback.", notify=True)
    with suppress_pulid_dependency_deprecations(), _identity_context(wrapper.model):
        pipeline = _pipeline_class()(
            dit=wrapper.model,
            device=comfy.model_management.get_torch_device(),
            weight_dtype=wrapper.dtype,
            onnx_provider="cpu" if provider == "CPU" else "gpu",
            pulid_path=str(pulid.path),
            eva_clip_path=str(eva.path),
            insightface_dirpath=folder_paths.get_folder_paths("insightface")[0],
            facexlib_dirpath=folder_paths.get_folder_paths("facexlib")[0],
        )
    pipeline.rvtools_cpu_face = provider == "CPU"
    return pipeline


def _embedding(pipeline, image):
    cpu = getattr(pipeline, "rvtools_cpu_face", False)
    try:
        with torch.backends.cudnn.flags(enabled=False) if cpu else nullcontext():
            return pipeline.get_id_embedding(image)[0]
    except Exception as exc:
        # ONNX Runtime's native exception type is optional and version dependent.
        if str(exc) == "facexlib align face fail":
            return None
        if "CUDNN_STATUS_SUBLIBRARY_VERSION_MISMATCH" not in str(exc):
            raise
        action = (
            "Restart ComfyUI and check your cuDNN installation." if cpu else "Select CPU for insight_face_provider."
        )
        raise RuntimeError(f"PuLID face preprocessing encountered incompatible cuDNN libraries. {action}") from exc


def _identity_forward(transformer, *, cross_attention, **kwargs):
    from nunchaku.models.pulid.pulid_forward import pulid_forward

    with _identity_context(transformer) as block:
        block.pulid_ca = cross_attention
        return pulid_forward(transformer, **kwargs)


def apply_identity(model, pipeline, image, weight, start_at, end_at):
    original = _flux(model)
    if start_at > end_at:
        raise ValueError("PuLID start_at must be at or before end_at.")
    if image.ndim != 4 or image.shape[-1] not in (3, 4):
        raise ValueError("PuLID requires an RGB or RGBA image batch.")
    embeddings = []
    for frame in image:
        rgb = frame[..., :3].detach().mul(255).clamp(0, 255).to(device="cpu", dtype=torch.uint8).contiguous()
        embedding = _embedding(pipeline, rgb.numpy())
        if embedding is not None:
            embeddings.append(embedding)
    if not embeddings:
        log.warning(_LOG, "No face detected. Skipping PuLID.", notify=True)
        return model
    branch = copy_flux_wrapper(original)
    branch.customized_forward = partial(
        _identity_forward,
        cross_attention=pipeline.pulid_ca,
        id_embeddings=torch.stack(embeddings).mean(dim=0),
        id_weight=weight,
        start_timestep=start_at,
        end_timestep=end_at,
    )
    patched = model.clone()
    patched.add_object_patch("diffusion_model", branch)
    return patched
