"""Studio's native LTX 2.5 AV sampler, matching ComfyUI's three 2.5 templates."""
import torch

from ..sampling.sampler_execution import _noise_stream_seed
from ..sampling.sampler_preview import prepare_callback
from . import studio_clips
from .ltx_timeline import FPS

BASE_SIGMAS = (1., .99375, .9875, .98125, .975, .909375, .725, .421875, 0.)
REFINE_SIGMAS = (.85, .725, .4219, 0.)
REFINE_SEED = 42


def _upscaler(resources, name):
    import folder_paths
    from comfy_extras.nodes_hunyuan import LatentUpscaleModelLoader

    if name not in folder_paths.get_filename_list("latent_upscale_models") or not name.endswith(".safetensors"):
        raise ValueError(f"Missing LTX spatial upscaler {name}. Install it in models/latent_upscale_models "
                         "or disable 2× spatial upscale under Project → Model & size.")
    # Keep one patcher for this render queue. ComfyUI owns GPU residency.
    if "ltx_upscale_model" not in resources:
        resources["ltx_upscale_model"], = LatentUpscaleModelLoader.execute(name).result
    return resources["ltx_upscale_model"]


def _sample(model, positive, negative, video, audio, seed, sigmas, preview, *, bridge=False):
    import comfy.model_management
    import comfy.samplers
    from comfy_extras.nodes_custom_sampler import RandomNoise, SamplerEulerAncestral
    from comfy_extras.nodes_lt import LTXVConcatAVLatent, LTXVDualCFGGuider, LTXVSeparateAVLatent

    joint, = LTXVConcatAVLatent.execute(video, audio).result
    guider, = LTXVDualCFGGuider.execute(model, positive, negative, 1., 1.).result
    noise, = RandomNoise.execute(seed).result
    sampler = (SamplerEulerAncestral.execute(0., 1.).result[0] if bridge
               else comfy.samplers.sampler_object("euler_ancestral"))
    changes = prepare_callback(model, len(sigmas) - 1, preview_enabled=preview)
    denoised = None

    def callback(step, x0, x, total):
        nonlocal denoised
        if bridge and step + 1 == total:
            # First/last takes the denoised output of SamplerCustomAdvanced.
            denoised = x0
        changes(step, x0, x, total)

    try:
        stream_seed = _noise_stream_seed(model, "euler_ancestral", seed)
        samples = guider.sample(noise.generate_noise(joint), joint["samples"], sampler, torch.tensor(sigmas),
                                denoise_mask=joint.get("noise_mask"), callback=callback, seed=stream_seed)
    finally:
        changes.release()
    if denoised is not None:
        samples = model.model.process_latent_out(denoised.cpu())
    joint["samples"] = samples.to(comfy.model_management.intermediate_device())
    return LTXVSeparateAVLatent.execute(joint).result


def _conditioning(resources, prompt):
    from comfy_extras.nodes_lt import LTXVConditioning

    # Technical splits often repeat the same text. Retain one unmodified
    # encoding per queue so these parts need not swap Gemma back onto the GPU.
    clip = resources["clip"]
    last = resources.get("ltx_text")
    if not last or last[0] != prompt:
        positive = clip.encode_from_tokens_scheduled(clip.tokenize(prompt))
        negative = last[2] if last else clip.encode_from_tokens_scheduled(clip.tokenize(""))
        resources["ltx_text"] = (prompt, positive, negative)
    _, positive, negative = resources["ltx_text"]
    return LTXVConditioning.execute(positive, negative, FPS).result


def _retained_sound(sound, part, first):
    """Follow the generated pictures' crop and endpoint timing, before mixing any soundtrack."""
    rate = sound["sample_rate"]
    start = round(first * rate / FPS)
    count = round(part["keep"] * rate / FPS)
    wave = sound["waveform"][..., start:]
    # First/last renders span the padded interval up to the final guide.
    # Keep a late sound cue when those frames are compressed into a shorter shot.
    span = round((part["render"] - 1) * rate / FPS) - start
    if part["end_index"] is not None and part["closing"] and part["keep"] > 1 and span > count:
        from torchaudio.functional import phase_vocoder

        # Match the video speed without shifting pitch. Leave ordinary crops sample-exact.
        n_fft, hop = 1024, 256
        samples = wave[..., :span].flatten(0, 1).float()
        window = torch.hann_window(n_fft, device=samples.device)
        spectrum = torch.stft(samples, n_fft, hop, window=window, return_complex=True)
        phase = torch.linspace(0, torch.pi * hop, spectrum.size(-2), device=samples.device)[:, None]
        compressed = phase_vocoder(spectrum, span / count, phase)
        wave = torch.istft(compressed, n_fft, hop, window=window, length=count).reshape(*wave.shape[:2], count)
    return {**sound, "waveform": wave[..., :count]}


def render(data, index, previous, resources, preview, seed):
    from comfy_extras.nodes_lt import (
        EmptyLTXVLatentVideo, LTXVAddGuide, LTXVCropGuides, LTXVImgToVideoInplace,
    )
    from comfy_extras.nodes_lt_audio import LTXVAudioVAEDecode, LTXVEmptyLatentAudio
    from nodes import VAEDecodeTiled

    part = data.plan["clips"][index]
    model = resources["model"]
    vae, audio_vae = resources["vae"], resources["audio_vae"]
    name = data.plan["settings"]["upscaler"]
    upscaler = _upscaler(resources, name) if name else None
    scale = 2 if name else 1
    grid = 32 * scale
    width, height = (max(2, (size + grid - 1) // grid) * grid for size in (data.width, data.height))
    length, keep = part["render"], part["keep"]
    start, end, crop = studio_clips.pictures(data, part, previous, width, height)
    if start is not None:
        from comfy_extras.nodes_lt import LTXVPreprocess

        start, = LTXVPreprocess.execute(start, 18).result
        if end is not None:
            end, = LTXVPreprocess.execute(end, 18).result

    positive, negative = _conditioning(resources, part["prompt"])
    video, = EmptyLTXVLatentVideo.execute(width // scale, height // scale, length, 1).result
    audio, = LTXVEmptyLatentAudio.execute(length, FPS, 1, audio_vae).result
    if end is not None:
        for frame, picture in ((0, start), (-1, end)):
            positive, negative, video = LTXVAddGuide.execute(
                positive, negative, vae, video, picture, frame, .7).result
    elif start is not None:
        video, = LTXVImgToVideoInplace.execute(vae, start, video, .7).result
    video, audio = _sample(model, positive, negative, video, audio, seed, BASE_SIGMAS, preview, bridge=end is not None)
    if end is not None:
        _, _, video = LTXVCropGuides.execute(positive, negative, video).result
    if upscaler is not None:
        from comfy_extras.nodes_lt_upsampler import LTXVLatentUpsampler

        video, = LTXVLatentUpsampler.execute(video, upscaler, vae).result
        if start is not None:
            video, = LTXVImgToVideoInplace.execute(vae, start, video, 1.).result
        video, audio = _sample(model, positive, negative, video, audio, REFINE_SEED, REFINE_SIGMAS, preview)

    frames, = VAEDecodeTiled().decode(vae, video, 512, 64, 64, 16)
    sound, = LTXVAudioVAEDecode.execute(audio, audio_vae).result
    frames = studio_clips.retained_frames(data, part, frames, width, height, crop)
    return frames, _retained_sound(sound, part, crop), 0, keep
