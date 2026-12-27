"""Shared sampling, VAE and preview handling for KSampler (Kargim) and KSampler Advanced."""

import secrets

import comfy.sample  # type: ignore
import comfy.utils  # type: ignore
import nodes  # type: ignore
import torch
from comfy_api.latest import io  # type: ignore

from ..runtime.common import get_workflow_node
from ..runtime.logger import log
from ..runtime.seed_cache import record_automatic_execution
from .sampler_configuration import MAX_SEED, sampler_fields, validate_sampler_fields
from .sampler_preview import prepare_callback

# The native seed follows the nine sampler controls, including the hidden tile size.
_KARGIM_SEED_INDEX = 9


def _noise_stream_seed(model, sampler_name, seed):
    # ComfyUI 0.48 increments the secondary noise seed on CPU, and DDIM
    # does so on every device. PyTorch accepts -1 as the signed spelling of
    # UINT64_MAX, allowing the increment to wrap without changing base noise.
    if seed != MAX_SEED:
        return seed
    cpu = getattr(getattr(model, "load_device", None), "type", None) == "cpu"
    cpu_streams = (
        "res_multistep",
        "euler_ancestral",
        "dpm_2_ancestral",
        "dpmpp_2s_ancestral",
        "dpm_fast",
        "dpm_adaptive",
        "ddpm",
        "lcm",
        "seeds_",
        "sa_solver",
        "er_sde",
    )
    if sampler_name == "ddim" or (cpu and sampler_name.startswith(cpu_streams)):
        return -1
    return seed


def _native_seed(seed, prompt_inputs, extra_pnginfo, unique_id):
    if type(seed) is not int or not -3 <= seed <= MAX_SEED:
        raise ValueError("KSampler (Kargim): expected an unsigned 64-bit seed or -1, -2, -3.")
    automatic = seed < 0
    if automatic:
        if seed in (-2, -3):
            log.warning("KSampler (Kargim)", "No frontend seed history for this request. Using a random seed.")
        seed = secrets.randbits(64)
    record_automatic_execution(automatic)

    # A linked INT or pipe seed may only be known at execution. Keep the link
    # executable and write the resolved value before PreviewImage embeds it.
    if "seed" in prompt_inputs and not isinstance(prompt_inputs["seed"], list):
        prompt_inputs["seed"] = seed
    saved = get_workflow_node(extra_pnginfo, str(unique_id)) if unique_id is not None else None
    if saved is not None:
        value = seed if seed < 2**53 else str(seed)
        values = saved.get("widgets_values")
        if isinstance(values, list) and len(values) > _KARGIM_SEED_INDEX:
            values[_KARGIM_SEED_INDEX] = value
        if isinstance(saved.get("widgets_values_named"), dict):
            saved["widgets_values_named"]["seed"] = value
    return seed


def _sample_kargim(
    *,
    model,
    samples,
    seed,
    steps,
    cfg,
    sampler_name,
    scheduler,
    denoise,
    positive,
    negative,
    batch_index,
    noise_mask,
    preview_mode,
):
    """Sample each batch item independently and release noise and preview data before decoding."""
    count = samples.shape[0]
    if count == 0:
        raise ValueError("KSampler (Kargim): the latent batch is empty.")
    noise = comfy.sample.prepare_noise(samples, seed, batch_index)
    stream_seed = _noise_stream_seed(model, sampler_name, seed)
    callback = prepare_callback(model, steps, preview_enabled=preview_mode != "None")
    try:
        # Keep a shared spatial mask whole. Slice per-item masks in sync with
        # the noise generated for the entire batch, including repeated indices.
        per_item = noise_mask is not None and noise_mask.ndim >= 3 and noise_mask.shape[0] >= count
        sampled = []
        for index in range(count):
            part = slice(index, index + 1)
            result = comfy.sample.sample(
                model,
                noise[part],
                steps,
                cfg,
                sampler_name,
                scheduler,
                positive,
                negative,
                samples[part],
                denoise=denoise,
                noise_mask=noise_mask[part] if per_item else noise_mask,
                callback=callback,
                disable_pbar=not comfy.utils.PROGRESS_BAR_ENABLED,
                seed=stream_seed,
            )
            sampled.append(result)
    finally:
        callback.release()
    if count == 1:
        return sampled[0]
    if sampled[0].is_nested:
        from comfy.nested_tensor import cat_nested

        return cat_nested(sampled, dim=0)
    return torch.cat(sampled, dim=0)


def sample_advanced(
    steps,
    cfg,
    sampler_name,
    scheduler,
    denoise,
    seed,
    model=None,
    vae=None,
    positive=None,
    negative=None,
    preview_mode="Preview",
    tiled_decode=False,
    tile_size=512,
    latent=None,
    image=None,
    pipe=None,
    allow_overwrite=False,
    *,
    prompt=None,
    extra_pnginfo=None,
    unique_id=None,
    alpha=True,
    sampling_function=None,
    decode=True,
    positive_only=False,
    latent_transform_only=False,
):
    native = sampling_function is None
    name = "KSampler (Kargim)" if native else "KSampler Advanced"
    if pipe is not None and not isinstance(pipe, dict):
        raise TypeError(f"{name}: expected a PIPE dictionary.")
    pipe = pipe or {}
    inputs = (prompt or {}).get(str(unique_id), {}).get("inputs", {})

    def setting(key, local):
        # A converted widget is a real connection, even when its value is zero.
        if allow_overwrite and pipe.get(key) is not None and not isinstance(inputs.get(key), list):
            return pipe[key]
        return local

    model = model if model is not None else pipe.get("model")
    vae = vae if vae is not None else pipe.get("vae")
    positive = positive if positive is not None else pipe.get("positive")
    negative = negative if negative is not None else pipe.get("negative")
    steps = setting("steps", steps)
    cfg = setting("cfg", cfg)
    sampler_name = setting("sampler_name", sampler_name)
    scheduler = setting("scheduler", scheduler)
    denoise = setting("denoise", denoise)
    seed = setting("seed", seed)

    # A wired latent overrides a pipe image. At a given priority Kargim
    # encodes the image when both image and latent are available.
    if image is None and latent is None:
        image, latent = pipe.get("image"), pipe.get("latent")
    if model is None and not latent_transform_only:
        raise ValueError(f"{name}: provide a model directly or through the pipe.")
    if vae is None and (decode or image is not None):
        raise ValueError(f"{name}: provide a vae directly or through the pipe.")
    if positive is None and not latent_transform_only:
        raise ValueError(f"{name}: provide positive conditioning directly or through the pipe.")
    if negative is None and not positive_only:
        raise ValueError(f"{name}: provide negative conditioning directly or through the pipe.")
    if native:
        # Pipes bypass ComfyUI's native widget validation. Check only the
        # effective values, before allocating a VAE or sampling a fallback.
        validate_sampler_fields(
            dict(
                steps=steps,
                cfg=cfg,
                sampler_name=sampler_name,
                scheduler=scheduler,
                denoise=denoise,
                preview_mode=preview_mode,
                tiled_decode=tiled_decode,
                tile_size=tile_size,
            ),
            sampler_fields(settings=False),
        )
        seed = _native_seed(seed, inputs, extra_pnginfo, unique_id)
    if image is not None:
        pixels = image["image"] if isinstance(image, dict) else image
        pixels = pixels[..., : getattr(vae, "output_channels", 3)]
        if tiled_decode:
            encoded = vae.encode_tiled(pixels, tile_x=tile_size, tile_y=tile_size, overlap=max(16, tile_size // 8))
        else:
            encoded = vae.encode(pixels)
        latent = {"samples": encoded}
    elif not isinstance(latent, dict) or latent.get("samples") is None:
        raise ValueError(f"{name}: provide a latent or an image directly or through the pipe.")

    latent_samples = latent["samples"]
    # Skipping both advanced stages must preserve the input format even without a model.
    if not latent_transform_only:
        latent_samples = comfy.sample.fix_empty_latent_channels(
            model,
            latent_samples,
            latent.get("downscale_ratio_spacial", None),
            latent.get("downscale_ratio_temporal", None),
        )

    if native:
        sampling_function = _sample_kargim
    samples = sampling_function(
        model=model,
        samples=latent_samples,
        seed=seed,
        steps=steps,
        cfg=cfg,
        sampler_name=sampler_name,
        scheduler=scheduler,
        denoise=denoise,
        positive=positive,
        negative=negative,
        batch_index=latent.get("batch_index"),
        noise_mask=latent.get("noise_mask"),
        preview_mode=preview_mode,
    )

    latent_output = latent.copy()
    latent_output.pop("downscale_ratio_spacial", None)
    latent_output.pop("downscale_ratio_temporal", None)
    latent_output["samples"] = samples

    if not decode:
        images = None
    elif tiled_decode:
        decoder = nodes.VAEDecodeTiled()
        overlap = max(16, tile_size // 8)
        images = decoder.decode(vae=vae, samples=latent_output, tile_size=tile_size, overlap=overlap)[0]
    else:
        latent_val = latent_output["samples"]
        if latent_val.is_nested:
            latent_val = latent_val.unbind()[0]
        images = vae.decode(latent_val)
        if len(images.shape) == 5:
            images = images.reshape(-1, images.shape[-3], images.shape[-2], images.shape[-1])

    # Apply the same channel policy to final previews, the image output and PIPE.
    # The native-widget node keeps its existing behavior via the default above.
    if images is not None and not alpha and images.shape[-1] == 4:
        images = images[..., :3]

    if images is None or preview_mode == "None":
        ui_output = {"images": []}
    else:
        preview_node = nodes.PreviewImage()
        save_result = preview_node.save_images(images=images, prompt=prompt, extra_pnginfo=extra_pnginfo)
        ui_output = save_result.get("ui", {})

    if native:
        ui_output["rvtools_seed"] = [str(seed)]

    # Extract dimensions from images tensor (shape: [batch, height, width, channels])
    height = pipe.get("height", 0)
    width = pipe.get("width", 0)
    if images is not None and len(images.shape) >= 3:
        height = int(images.shape[1])
        width = int(images.shape[2])

    # Construct updated output pipe
    pipe_out = pipe.copy()
    # The output describes the sampler's actual pass, including the resolved seed.
    pipe_out.pop("_loader_sampler_defaults", None)
    pipe_out.update(
        {
            "model": model,
            "vae": vae,
            "latent": latent_output,
            "image": images,
            "width": width,
            "height": height,
            "positive": positive,
            "negative": negative,
            "steps": steps,
            "cfg": cfg,
            "sampler_name": sampler_name,
            "scheduler": scheduler,
            "denoise": denoise,
            "seed": seed,
        }
    )

    return io.NodeOutput(
        pipe_out,
        model,
        vae,
        positive,
        negative,
        latent_output,
        images,
        ui=ui_output,
    )
