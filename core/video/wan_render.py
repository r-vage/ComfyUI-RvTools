"""Prepare native Wan video inputs for Studio's shared two-stage sampler."""
from . import studio_clips, wan_native as wan


def _check_model(model, family, mode):
    base = model.model
    config = base.model_config.unet_config
    channels = 48 if family == wan.SMALL else 16
    expected = 48 if family == wan.SMALL else (16 if mode == wan.TEXT else 36)
    if (config.get("image_model") != "wan2.1" or base.latent_format.latent_channels != channels
            or config.get("in_dim") != expected):
        wanted = "TI2V" if family == wan.SMALL else "T2V" if mode == wan.TEXT else "I2V"
        if family == wan.WAN21 and mode == wan.PAIR:
            wanted = "FLF2V"
        raise ValueError(f"{family} · {mode} requires {wanted} weights. Check the diffusion model selection.")


def _vision(resources, name, image):
    if image is None:
        return None
    if "wan_vision" not in resources:
        from nodes import CLIPVisionLoader

        name = wan.resolve_file("clip_vision", name, "clip_vision").relative_path
        resources["wan_vision"], = CLIPVisionLoader().load_clip(name)
    return resources["wan_vision"].encode_image(image, crop=False)


def _encode(resources, key, text):
    # Keep one unmodified embedding of each sign across technical splits.
    last = resources.get(key)
    if not last or last[0] != text:
        clip = resources["clip"]
        resources[key] = (text, clip.encode_from_tokens_scheduled(clip.tokenize(text)))
    return resources[key][1]


def _size(data):
    grid = 32 if data.plan["family"] == wan.SMALL else 16
    return tuple(((n + grid - 1) // grid) * grid for n in (data.width, data.height))


def _models(resources, family, mode, shift):
    from comfy_extras.nodes_model_advanced import ModelSamplingSD3

    if "wan_models" not in resources:
        first, second = resources["model"], None
        _check_model(first, family, mode)
        if family == wan.DUAL:
            second = resources["model_2"]
            if second.model is first.model:
                raise ValueError("Select distinct high- and low-noise Wan 2.2 models.")
            _check_model(second, family, mode)
        # Clone each model once per queue. Match the template's sampling shift on both experts.
        resources["wan_models"] = tuple(ModelSamplingSD3().patch(m, shift)[0] if m is not None else None
                                        for m in (first, second))
    return resources["wan_models"]


def condition(data, index, previous, resources, settings):
    from comfy_extras.nodes_wan import Wan22ImageToVideoLatent, WanFirstLastFrameToVideo, WanImageToVideo

    plan, vae = data.plan, resources["vae"]
    family = plan["family"]
    mode = plan["settings"]["mode"]
    part = plan["clips"][index]
    if vae.latent_channels != (48 if family == wan.SMALL else 16):
        version = "2.2" if family == wan.SMALL else "2.1"
        raise ValueError(f"{family} requires the Wan {version} video VAE.")
    model, low = _models(resources, family, mode, settings["wan_shift"])
    width, height = _size(data)
    length = part["render"]
    start, end, crop = studio_clips.pictures(data, part, previous, width, height)
    positive = _encode(resources, "wan_positive", part["prompt"])
    negative = _encode(resources, "wan_negative", settings["wan_negative"])
    args = (vae, width, height, length, 1)
    if family == wan.SMALL:
        latent, = Wan22ImageToVideoLatent.execute(*args, start_image=start).result
    elif mode == wan.TEXT:
        from comfy_extras.nodes_hunyuan import EmptyHunyuanLatentVideo

        latent, = EmptyHunyuanLatentVideo.execute(width, height, length, 1).result
    else:
        vision = plan["settings"].get("vision")
        first_clip = _vision(resources, vision, start) if family == wan.WAN21 else None
        if mode == wan.PAIR:
            last_clip = _vision(resources, vision, end) if family == wan.WAN21 else None
            positive, negative, latent = WanFirstLastFrameToVideo.execute(
                positive, negative, *args, start_image=start, end_image=end,
                clip_vision_start_image=first_clip, clip_vision_end_image=last_clip).result
        else:
            positive, negative, latent = WanImageToVideo.execute(
                positive, negative, *args, start_image=start, clip_vision_output=first_clip).result
    return model, low, positive, negative, latent, crop, part["keep"]


def decode(data, index, vae, samples, crop, keep):
    from nodes import VAEDecodeTiled

    frames, = VAEDecodeTiled().decode(vae, samples, 512, 64, 64, 16)
    width, height = _size(data)
    part = data.plan["clips"][index]
    frames = studio_clips.retained_frames(data, part, frames, width, height, crop)
    return frames, None, 0, keep
