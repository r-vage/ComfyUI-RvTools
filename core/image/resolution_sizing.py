# Shared dimension controls and validation for RvTools resolution and folder panels.

import math


def number(label, default, minimum, maximum, step=1):
    return {"label": label, "default": default, "min": minimum, "max": maximum, "step": step}


DIMENSIONS = {key: number(key.title(), 1024, 16, 32768) for key in ("width", "height")}
SIZING = {
    "aspects": {
        name: [int(part) for part in name.split(":")]
        for name in ["1:1", "16:9", "21:9", "2:1", "3:2", "4:3", "5:4", "9:16", "9:21", "1:2", "2:3", "3:4", "4:5"]
    },
    "resolutions": {
        **{
            f"square-{side}": {"label": f"{side}²", "area": side * side, "group": "Base size"}
            for side in [512, 768, 1024, 1536, 2048]
        },
        **{
            f"mp-{mp}": {"label": f"{mp} MP", "area": int(mp * 1_000_000), "group": "Megapixels"}
            for mp in [0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 2.5, 4, 8]
        },
    },
    "divisors": [8, 16, 32, 64],
    "divisor": number("Divisible by", 16, 1, 32768),
    "ratio": number("Ratio", 1, 0.01, 10000, 0.01),
    "megapixels": number("Megapixels", 1, 0.000256, 1073.741824, 0.000001),
}

# DaSiWa Director's video presets use 1024² pixels per unit. Keep the existing
# decimal MP choices and their serialized keys separate, including in video mode.
_VIDEO_FORMATS = {
    "144p": 0.0352, "240p": 0.0977, "360p": 0.22, "480p": 0.391, "540p": 0.494, "576p": 0.5625,
    "720p": 0.879, "900p": 1.373, "1024p": 1.00, "1080p": 1.978, "1152p": 2.25, "1440p": 3.516,
    "2K": 3.906, "2160p": 7.91, "4K": 7.91,
}
_VIDEO_MP = {
    0.26: "Preview", 0.36: "Small", 0.52: "SD", 0.65: "Balanced", 0.83: "HD", 1.00: "1024p",
    1.05: "HD+", 1.20: "HD++", 1.35: "2K lite", 1.55: "2K", 1.65: "2K+", 1.75: "QHD",
    2.10: "FHD", 3.30: "QHD+", 4.75: "2K Pro", 6.50: "Production", 8.30: "UHD",
}
VIDEO_SIZING = {
    **SIZING,
    "aspects": {**SIZING["aspects"], "9:7": [9, 7], "7:9": [7, 9]},
    "resolutions": {
        "video-native": {"label": "Native · 768 px", "shortEdge": 768, "group": "General"},
        **{
            f"video-{name}": {"label": name, "area": units * 1024**2, "group": "Video"}
            for name, units in _VIDEO_FORMATS.items()
        },
        **{
            f"video-mp-{units:.2f}": {"label": f"{units:.2f} MP · {name}", "area": units * 1024**2, "group": "Video MP"}
            for units, name in _VIDEO_MP.items()
        },
        **SIZING["resolutions"],
    },
}


def require_fields(value, required, optional=(), name="Configuration"):
    if not isinstance(value, dict) or not set(required) <= value.keys() or set(value) - set(required) - set(optional):
        raise ValueError(f"{name} has missing or unsupported fields.")


def require_number(value, field):
    if (
        type(value) not in (int, float)
        or not field["min"] <= value <= field["max"]
        or not math.isfinite(value)
        or (field["step"] == 1 and int(value) != value)
    ):
        raise ValueError(
            f"{field['label']} must be {'an integer ' if field['step'] == 1 else ''}between {field['min']} and {field['max']}."
        )
    return value


def require_choice(value, choices, label):
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"{label}: select one of {', '.join(choices)}.")


def aligned_dimensions(width, height, divisor, maximum=32768):
    resolved = tuple(
        int(max(math.ceil(16 / divisor), math.floor(value / divisor + 0.5)) * divisor) for value in (width, height)
    )
    if max(resolved) > maximum:
        raise ValueError(f"Dimensions exceed the supported size ({maximum} pixels per edge).")
    return resolved


def preset_dimensions(preset, ratio, divisor, maximum=32768):
    w, h = ratio
    if "shortEdge" in preset:
        scale = preset["shortEdge"] / min(w, h)
        width, height = w * scale, h * scale
    else:
        area = preset["area"]
        width, height = math.sqrt(area * w / h), math.sqrt(area * h / w)
    return aligned_dimensions(width, height, divisor, maximum)


def resolve_dimensions(size, spec=SIZING):
    sizing = size["sizing"]
    require_fields(
        sizing, ("mode", "divisor"), ("aspect", "ratioWidth", "ratioHeight", "resolution", "megapixels"), "Size"
    )
    require_choice(sizing["mode"], ("fixed", "preset", "megapixels"), "Size mode")
    divisor = require_number(sizing["divisor"], spec["divisor"])
    mode = sizing["mode"]
    required = {"mode", "divisor"}
    if mode == "fixed":
        width = require_number(size["width"], DIMENSIONS["width"])
        height = require_number(size["height"], DIMENSIONS["height"])
        require_fields(sizing, required, name="Size")
        return aligned_dimensions(width, height, divisor)

    required.add("aspect")
    aspect = sizing.get("aspect")
    require_choice(aspect, (*spec["aspects"], "custom"), "Aspect")
    if aspect == "custom":
        required.update(("ratioWidth", "ratioHeight"))
        ratio = [require_number(sizing.get(key), spec["ratio"]) for key in ("ratioWidth", "ratioHeight")]
    else:
        ratio = spec["aspects"][aspect]
    if mode == "preset":
        required.add("resolution")
        require_choice(sizing.get("resolution"), spec["resolutions"], "Resolution")
        preset = spec["resolutions"][sizing["resolution"]]
    else:
        required.add("megapixels")
        preset = {"area": require_number(sizing.get("megapixels"), spec["megapixels"]) * 1_000_000}
    require_fields(sizing, required, name="Size")
    return preset_dimensions(preset, ratio, divisor)


def default_image_size():
    sizing = {"mode": "preset", "aspect": "2:3", "resolution": "mp-1", "divisor": 16}
    width, height = resolve_dimensions({"sizing": sizing})
    return {"width": width, "height": height, "sizing": sizing}


def validate_size(size, spec=SIZING):
    require_fields(size, ("width", "height", "sizing"), name="Size")
    for key, field in DIMENSIONS.items():
        require_number(size[key], field)
    if (size["width"], size["height"]) != resolve_dimensions(size, spec):
        raise ValueError(
            "Dimensions do not match the aspect, resolution or divisor. Edit the size controls to align them."
        )
