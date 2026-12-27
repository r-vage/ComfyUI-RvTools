"""Settings envelopes and prompt composition shared by RvTools pipe producers."""

from .lm_io import runtime_inputs

LM_PROMPT_KEYS = ("user_prompt", "system_prompt")
SYSTEM_PROMPT_SPEC = {
    "type": "STRING",
    "label": "System prompt",
    "default": "",
    "optional": True,
    "multiline": True,
    "tip": "Complete system instructions. Nonblank text uses Direct Chat for supported models; leave empty to use the selected task's instructions.",
}


def unpack_settings_pipe(raw, kind):
    """Read one envelope; callers validate fields against their own schema."""
    while isinstance(raw, (list, tuple)):
        if len(raw) > 1:
            raise ValueError("pipe_opt accepts one settings pipe, not a list of configurations.")
        raw = raw[0] if raw else None
    if raw is None:
        return {}, {}
    keys = {"version", "kind", "parameters"}
    if kind in {"loader", "detection"} and isinstance(raw, dict) and "inputs" in raw:
        keys.add("inputs")
    if (
        not isinstance(raw, dict)
        or set(raw) != keys
        or type(raw["version"]) is not int
        or raw["version"] != 1
        or raw["kind"] != kind
        or not isinstance(raw["parameters"], dict)
    ):
        raise ValueError(f"pipe_opt requires version 1 {kind} settings.")
    values = raw.get("inputs", {})
    runtime = _detection_inputs(values) if kind == "detection" else runtime_inputs(values)
    return dict(raw["parameters"]), runtime


def settings_pipe_parameters(raw, kind):
    return unpack_settings_pipe(raw, kind)[0]


def validate_pipe_prompt(value, key):
    if key == "user_prompt" and isinstance(value, (list, tuple)):
        if not value or any(not isinstance(item, str) for item in value):
            raise ValueError("User prompt must be text or a nonempty list of text prompts.")
        return list(value)
    if not isinstance(value, str):
        raise TypeError(f"{key.replace('_', ' ').capitalize()} must be text.")
    return value


def append_user_guidance(prompt, guidance):
    """Keep connected context first, including scene JSON and prompt-list order."""
    if not guidance.strip():
        return prompt

    def append(text):
        return f"{text}\n\nAdditional user guidance:\n{guidance}" if text.strip() else guidance

    return [append(text) for text in prompt] if isinstance(prompt, list) else append(prompt)


def merge_lm_prompt_pipe(pipe_opt=None, user_prompt=None, system_prompt=None, *, story_clips=None, **inputs):
    """Connected prompts and clip count override a settings pipe without changing its producer."""
    params, runtime = unpack_settings_pipe(pipe_opt, "loader")
    runtime.update(runtime_inputs(inputs))
    # One shared count for the whole prompt list. Zero explicitly selects automatic sizing.
    if isinstance(story_clips, (list, tuple)):
        if len(story_clips) > 1:
            raise ValueError("Supply a single Story clips count for the prompt list.")
        story_clips = story_clips[0] if story_clips else None
    if story_clips is not None:
        if type(story_clips) is not int or story_clips < 0:
            raise ValueError("Story clips must be a nonnegative integer.")
        params["story_clips"] = story_clips
    for key, value in (("user_prompt", user_prompt), ("system_prompt", system_prompt)):
        if value is None or isinstance(value, (list, tuple)) and not value:
            continue
        if key == "system_prompt" and isinstance(value, (list, tuple)):
            if len(value) != 1:
                raise ValueError("Supply one system prompt shared by all user prompts.")
            value = value[0]
        params[key] = value
    for key in LM_PROMPT_KEYS:
        if key in params:
            params[key] = validate_pipe_prompt(params[key], key)
    payload = {"version": 1, "kind": "loader", "parameters": params}
    if runtime:
        payload["inputs"] = runtime
    return payload


def _detection_inputs(values):
    """Keep the original batch or nested list, with one seed for the entire detection run."""
    if not isinstance(values, dict) or values.keys() - {"image", "seed_input"}:
        raise ValueError("Detection pipe accepts only image and seed_input as runtime inputs.")
    runtime = {}
    image = values.get("image")
    if image is not None and not (isinstance(image, (tuple, list)) and not image):
        runtime["image"] = image
    seed = values.get("seed_input")
    while isinstance(seed, (tuple, list)):
        if len(seed) > 1:
            raise ValueError("Supply one seed_input for the detection batch.")
        seed = seed[0] if seed else None
    if seed is not None:
        if type(seed) is not int or not 0 <= seed < 1 << 64:
            raise ValueError("Detection seed_input must be an unsigned 64-bit integer.")
        runtime["seed_input"] = seed
    return runtime


def merge_detection_prompt_pipe(pipe_opt=None, user_input=None, image=None, seed_input=None):
    """Compose detection settings and runtime inputs without modifying the source pipe."""
    params, runtime = unpack_settings_pipe(pipe_opt, "detection")
    runtime.update(_detection_inputs({"image": image, "seed_input": seed_input}))
    while isinstance(user_input, (list, tuple)):
        user_input = user_input[0] if user_input else None
    if user_input is not None:
        params["user_input"] = user_input
    if "user_input" in params:
        params["user_input"] = validate_pipe_prompt(params["user_input"], "user_input")
    payload = {"version": 1, "kind": "detection", "parameters": params}
    if runtime:
        payload["inputs"] = runtime
    return payload
