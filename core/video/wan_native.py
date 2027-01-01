"""Native Wan template settings for the Studio editor and sampler."""

WAN21 = "Native Wan 2.1"
DUAL = "Native Wan 2.2 14B"
SMALL = "Native Wan 2.2 5B"
FPS = {WAN21: 16, DUAL: 16, SMALL: 24}
KIND = "RVTOOLS_NATIVE_WAN"
TEXT, FIRST, PAIR = MODES = ("Text to video", "First frame", "First and last")
VISION = "clip_vision_h.safetensors"
CONNECTED = "Use connected inputs"
DEFAULTS = {"wan_mode": FIRST, "wan5_mode": FIRST, "wan_seconds": 5, "wan_vision": VISION}
SAMPLER = {"wan_dual_preset": "Template", "wan_single_preset": "Template",
           "wan_shift": 5., "wan_negative": "", "wan_model": CONNECTED, "wan_low": CONNECTED,
           "wan_clip": "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
           "wan_vae": "Wan2_1_VAE_bf16.safetensors", "wan5_vae": "Wan2_2_VAE_bf16.safetensors"}


def vae_key(family):
    return "wan5_vae" if family == SMALL else "wan_vae"


def sampler_keys(family):
    # The expert split generates stage-two settings at execution time. Those
    # settings must never enable the general two-stage sampler on a branch.
    keys = ("seed", "increment", "preview", "steps", "cfg", "sampler_name", "scheduler", "wan_shift", "wan_negative",
            "wan_model", "wan_clip", vae_key(family))
    if family == DUAL:
        return (*keys, "wan_dual_preset", "wan_low", "end_step")
    return (*keys, "wan_single_preset", "denoise")


def files(folder, preferred):
    import folder_paths

    names = (f for f in folder_paths.get_filename_list(folder) if f.endswith(".safetensors"))
    return sorted(names, key=lambda f: (preferred not in f.lower(), f.lower()))


def resolve_file(folder, name, role):
    """Validate Studio's internal selections against the same roots as Smart Model Loader."""
    from ..models.diffusion.validation import resolve_model_file

    labels = {"low": "low-noise model", "clip": "UMT5 encoder", "vae": "VAE",
              "clip_vision": "CLIP Vision H encoder", "controlnet": "Wan 2.2 TI2V 5B depth model"}
    try:
        if not isinstance(name, str) or not name.endswith(".safetensors"):
            raise ValueError("A safetensors file is required.")
        return resolve_model_file(folder, name, reference_type="model" if role == "low" else role)
    except (ValueError, OSError) as exc:
        raise ValueError(f"Choose an installed {labels.get(role, 'model')} from {folder}.") from exc


def internal_files(family, sampler):
    """Only selected internal stages own files. Validate them at render time."""
    if family not in FPS:
        return {}
    selected = {}
    if sampler["wan_model"] != CONNECTED:
        selected.update(model=sampler["wan_model"], clip=sampler["wan_clip"], vae=sampler[vae_key(family)])
    if family == DUAL and sampler["wan_low"] != CONNECTED:
        selected["low"] = sampler["wan_low"]
    return selected


def modes(family):
    return MODES[:2] if family == SMALL else MODES


def mode_key(family):
    return "wan5_mode" if family == SMALL else "wan_mode"


def controls(raw):
    values = {k: raw.get(k, v) for k, v in DEFAULTS.items()}
    if values["wan_mode"] not in MODES or values["wan5_mode"] not in modes(SMALL):
        raise ValueError("Choose supported Wan guidance. The 5B model accepts text or a first frame.")
    if type(values["wan_seconds"]) is not int or not 1 <= values["wan_seconds"] <= 15:
        raise ValueError("Choose a maximum Wan part length from 1 to 15 whole seconds.")
    if not isinstance(values["wan_vision"], str) or not values["wan_vision"].endswith(".safetensors"):
        raise ValueError("Choose a CLIP Vision H model in models/clip_vision.")
    return values


def presets(family, mode):
    """Expose the same schedules to the editor and to headless Studio jobs."""
    if family == DUAL:
        pair = mode == PAIR
        return {"Template": {"steps": 20, "cfg": 4. if pair else 3.5, "wan_shift": 8. if pair else 5.},
                "4 steps": {"steps": 4, "cfg": 1., "wan_shift": 5.}}
    return {"Template": {"steps": 30 if family == WAN21 and mode == TEXT else 20,
                         "cfg": 5. if family == SMALL else (3. if mode == PAIR else 6.), "wan_shift": 8.}}


def sampler(values, family, mode):
    """Resolve both expert ranges from one schedule, with no noise restart."""
    dual = family == DUAL
    name = values["wan_dual_preset" if dual else "wan_single_preset"]
    if name != "Custom":
        choices = presets(family, mode)
        if name not in choices:
            raise ValueError("Select a Wan sampling preset.")
        values.update(choices[name], sampler_name="euler" if dual else "uni_pc", scheduler="simple", denoise=1.)
        if dual:
            values["end_step"] = values["steps"] // 2
    if type(values["wan_shift"]) not in (int, float) or not 0 < values["wan_shift"] <= 100:
        raise ValueError("Wan shift must be greater than 0 and at most 100.")
    if not isinstance(values["wan_negative"], str) or len(values["wan_negative"]) > 65536:
        raise ValueError("Enter a Wan negative prompt of at most 65536 characters.")
    values.update(two_stage=dual)
    if dual:
        split, steps = values["end_step"], values["steps"]
        if type(split) is not int or type(steps) is not int or not 0 < split < steps:
            raise ValueError("Choose a Wan split step between 1 and total steps minus one.")
        values.update(start_step=0, leftover_noise=True, second_add_noise=False, second_start=split,
                      second_end=steps, second_steps=steps, second_cfg=values["cfg"], denoise=1.,
                      second_sampler_name=values["sampler_name"], second_scheduler=values["scheduler"],
                      seed_offset=0)
