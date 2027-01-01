"""Native LTX 2.5 clip settings for Studio. No motion source or control adapter."""


FAMILY = "Native LTX 2.5"
KIND = "RVTOOLS_NATIVE_LTX_25"
FPS = 24
TEXT, FIRST, PAIR = MODES = ("Text to video", "First frame", "First and last")
UPSCALER = "ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors"
DEFAULTS = {"ltx_mode": FIRST, "ltx_seconds": 5, "ltx_upscale": True, "ltx_upscaler": UPSCALER}


def is_ltx(plan):
    return isinstance(plan, dict) and plan.get("kind") == KIND


def controls(raw):
    values = {k: raw.get(k, v) for k, v in DEFAULTS.items()}
    if values["ltx_mode"] not in MODES or type(values["ltx_upscale"]) is not bool:
        raise ValueError("Choose a native LTX conditioning mode and enable or disable spatial upscale.")
    if type(values["ltx_seconds"]) is not int or not 1 <= values["ltx_seconds"] <= 15:
        raise ValueError("Choose a maximum LTX part length from 1 to 15 whole seconds.")
    if not isinstance(values["ltx_upscaler"], str) or not values["ltx_upscaler"].endswith(".safetensors"):
        raise ValueError("Choose an LTX 2.5 spatial upscaler in latent_upscale_models.")
    return values


def validate_upscaler(settings):
    if (settings.get("upscaler") is not None and
            (settings["mode"] == PAIR or not isinstance(settings["upscaler"], str)
             or not settings["upscaler"].endswith(".safetensors"))):
        raise ValueError("Invalid native LTX 2.5 spatial upscaler.")
