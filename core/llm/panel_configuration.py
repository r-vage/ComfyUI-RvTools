"""Structured controls for RvTools nodes; execution stays in the existing engines."""

import copy
import json
import math
import secrets

from comfy_api.latest import io

from . import lora
from .device import normalize_device_selection
from .settings_controls import SETTINGS_TYPES
from .settings_pipe import (
    LM_PROMPT_KEYS,
    SYSTEM_PROMPT_SPEC,
    append_user_guidance,
    unpack_settings_pipe,
    validate_pipe_prompt,
)

WIDGET_TYPE = "RVTOOLS_LM_PANEL"
SCALARS = {"INT", "FLOAT", "BOOLEAN", "STRING", "COMBO"}
OVERRIDES = {
    "loader": ("user_prompt",),
    "detection": ("user_input",),
    "bboxes": (),
    "yue2": ("song_json",),
    "music3": ("song_json",),
}
DYNAMIC = {"model", "model_name", "sam2_model", "sam3_model", "task", "task_2", "task_3", "task_4", "quantization"}
MAX_SEED = (1 << 64) - 1


def scalar(value):
    while isinstance(value, (list, tuple)):
        value = value[0] if value else None
    return value


def editor_spec(schema, kind):
    fields = {}
    for field in schema.inputs:
        if field.io_type not in SCALARS or getattr(field, "force_input", False) or field.id == "seed":
            continue
        data = {
            "type": field.io_type,
            "label": field.id.replace("_", " ").capitalize(),
            "tip": field.tooltip or "",
            "default": getattr(field, "default", None),
        }
        if getattr(field, "optional", False):
            data["optional"] = True
        if field.io_type == "COMBO":
            data["options"] = list(field.options)
            if data["default"] is None:
                data["default"] = data["options"][0] if data["options"] else ""
        elif field.io_type == "STRING" and data["default"] is None:
            data["default"] = ""
        for key in ("min", "max", "step", "multiline"):
            if (value := getattr(field, key, None)) is not None:
                data[key] = value
        if field.id in {"model", "model_name"} and str(data["default"]).startswith("__SEP__"):
            data["default"] = next((name for name in data["options"] if not name.startswith("__SEP__")), "")
        if field.id == "device":
            data.update(
                options=["default", "cpu"],
                default=normalize_device_selection(data["default"]),
                tip="Default follows ComfyUI’s configured device; CPU forces CPU processing. Backend accelerator support still applies.",
            )
        fields[field.id] = data
    if kind == "loader" and "lora_enabled" in fields:
        fields["loras"] = {"type": "LORA", "optional": True, "default": [], "label": "LoRA"}
    return {
        "kind": kind,
        "title": schema.display_name,
        "fields": fields,
        "seed": any(field.id == "seed" for field in schema.inputs),
    }


def default_configuration(spec):
    config = {
        "version": 1,
        "kind": spec["kind"],
        "parameters": {key: copy.deepcopy(field["default"]) for key, field in spec["fields"].items()},
    }
    if spec["seed"]:
        config["seed"] = {"value": "0", "policy": "random", "source": "local"}
    return config


def validate_value(value, key, field):
    if key == "device":
        value = normalize_device_selection(value)
    kind = field["type"]
    if kind == "LORA":
        return lora.validate_rows(value)
    if kind in {"INT", "FLOAT"}:
        if type(value) not in (int, float) or (isinstance(value, float) and not math.isfinite(value)):
            raise ValueError(f"{field['label']} must be a finite number.")
        if kind == "INT" and int(value) != value:
            raise ValueError(f"{field['label']} must be an integer.")
        if ("min" in field and value < field["min"]) or ("max" in field and value > field["max"]):
            raise ValueError(f"{field['label']} is outside its supported range.")
        return int(value) if kind == "INT" else value
    if kind == "BOOLEAN":
        if type(value) is not bool:
            raise ValueError(f"{field['label']} must be enabled or disabled.")
    elif not isinstance(value, str):
        raise ValueError(f"{field['label']} must be text.")
    elif kind == "COMBO" and key not in DYNAMIC and value not in field["options"]:
        raise ValueError(f"Unknown {field['label']}: {value!r}.")
    return value


def seed_number(value):
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 20:
        value = int(value)
    if type(value) is not int or not 0 <= value <= MAX_SEED:
        raise ValueError("Seed must be an unsigned 64-bit integer.")
    return value


def parse_configuration(raw, spec):
    raw = scalar(raw)
    if not isinstance(raw, str) or len(raw) > 1048576:
        raise ValueError("Configuration must be JSON text smaller than 1 MiB.")
    try:
        config = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise ValueError("Invalid configuration JSON.") from error
    keys = {"version", "kind", "parameters"} | ({"seed"} if spec["seed"] else set())
    if (
        not isinstance(config, dict)
        or set(config) != keys
        or type(config["version"]) is not int
        or config["version"] != 1
        or config["kind"] != spec["kind"]
        or not isinstance(config["parameters"], dict)
    ):
        raise ValueError(f"Expected version 1 {spec['title']} configuration.")
    fields = spec["fields"]
    provided = set(config["parameters"])
    if provided - set(fields) or any(not fields[key].get("optional") for key in set(fields) - provided):
        raise ValueError(f"Expected version 1 {spec['title']} configuration.")
    config["parameters"] = {
        key: validate_value(config["parameters"].get(key, copy.deepcopy(field["default"])), key, field)
        for key, field in spec["fields"].items()
    }
    if spec["kind"] == "detection":
        params = config["parameters"]
        if params.get("refine_edges") and params["black_point"] >= params["white_point"]:
            raise ValueError("White point must be greater than black point for edge refinement.")
    if spec["seed"]:
        seed = config["seed"]
        if (
            not isinstance(seed, dict)
            or set(seed) != {"value", "policy", "source"}
            or seed["policy"] not in {"fixed", "random", "increment", "decrement"}
            or seed["source"] not in {"local", "input"}
        ):
            raise ValueError("Invalid seed configuration.")
        seed_number(seed["value"])
    return config


def parse_settings_pipe(raw, spec):
    """Validate one settings payload without changing its producer's data."""
    params, _ = unpack_settings_pipe(raw, spec["kind"])
    return validate_settings(params, spec)


def validate_settings(params, spec):
    fields = spec["fields"]
    if spec["kind"] == "loader":
        fields = {**fields, "system_prompt": SYSTEM_PROMPT_SPEC}
        for local in ("lora_enabled", "loras", "magic_ratio"):
            fields.pop(local, None)
    elif spec["kind"] == "detection":
        from ..detection.detection_regions import DEFAULTS

        fields = {
            key: field
            for key, field in fields.items()
            if key not in DEFAULTS and not key.startswith(("sam2_", "sam3_", "sam_"))
        }
    if params.keys() - fields.keys():
        raise ValueError("pipe_opt contains unknown settings.")
    return {
        key: (
            validate_pipe_prompt(value, key)
            if spec["kind"] == "loader" and key in LM_PROMPT_KEYS
            else validate_value(value, key, fields[key])
        )
        for key, value in params.items()
    }


class LanguagePanel:
    PANEL_KIND = ""
    SETTINGS_INPUT = "pipe_opt"

    @classmethod
    def _panel_spec(cls):
        return editor_spec(cls._engine_schema(), cls.PANEL_KIND)

    @classmethod
    def define_schema(cls):
        schema = cls._engine_schema()
        spec = editor_spec(schema, cls.PANEL_KIND)
        inputs = [
            field
            for field in schema.inputs
            if field.id not in spec["fields"]
            and field.id != "seed"
            and not (cls.PANEL_KIND == "loader" and field.id in LM_PROMPT_KEYS)
        ]
        for key in OVERRIDES[cls.PANEL_KIND]:
            if cls.PANEL_KIND in SETTINGS_TYPES:
                continue  # LM/detection prompts now enter through settings pipes.
            field = spec["fields"][key]
            constructor = {"FLOAT": io.Float, "INT": io.Int}.get(field["type"], io.String)
            inputs.append(
                constructor.Input(
                    key,
                    optional=True,
                    force_input=True,
                    tooltip=field["tip"] + " Connected non-None values override the panel.",
                )
            )
        if spec["seed"] and cls.PANEL_KIND != "loader" and cls.SETTINGS_INPUT == "pipe_opt":
            inputs.append(
                io.Int.Input(
                    "seed_input",
                    optional=True,
                    force_input=True,
                    min=0,
                    max=MAX_SEED,
                    tooltip="Used when Local seed is off. Disconnecting restores the local seed.",
                )
            )
        if cls.SETTINGS_INPUT == "pipe":
            spec["pipe_only"] = True
            inputs.append(
                io.Custom(SETTINGS_TYPES[cls.PANEL_KIND]).Input(
                    "pipe",
                    tooltip="Connect Smart Detection Prompt Pipe with an image, plus optional seed, query and settings.",
                )
            )
        elif cls.PANEL_KIND in SETTINGS_TYPES:
            inputs.append(
                io.Custom(SETTINGS_TYPES[cls.PANEL_KIND]).Input(
                    "pipe_opt",
                    optional=True,
                    tooltip=(
                        "Connected settings and prompts override matching panel values. Missing values use the panel. "
                        "Merge appends the local prompt to the connected prompt. Nonblank system instructions "
                        "select Direct Chat on supported models."
                        if cls.PANEL_KIND == "loader"
                        else "Settings and prompts override matching panel values. Missing settings use the panel."
                    ),
                )
            )
        inputs.append(
            io.String.Input(
                "configuration",
                socketless=True,
                default=json.dumps(default_configuration(spec)),
                extra_dict={"widgetType": WIDGET_TYPE, "editorSpec": spec},
            )
        )
        schema.inputs = inputs
        return schema

    @classmethod
    def validate_inputs(cls, configuration):
        try:
            parse_configuration(configuration, cls._panel_spec())
        except (TypeError, ValueError) as error:
            return str(error)
        return True

    @classmethod
    def fingerprint_inputs(cls, configuration, **_inputs):
        spec = cls._panel_spec()
        config = parse_configuration(configuration, spec)
        if cls.PANEL_KIND in SETTINGS_TYPES:
            values, runtime = unpack_settings_pipe(_inputs.get(cls.SETTINGS_INPUT), spec["kind"])
            config["parameters"].update(validate_settings(values, spec))
            _inputs = {**runtime, **_inputs}
        seed = config.get("seed")
        if (
            seed
            and (seed["source"] == "local" or scalar(_inputs.get("seed_input")) is None)
            and seed["policy"] != "fixed"
        ):
            return float("nan")
        if cls.PANEL_KIND in {"loader", "detection"}:
            from .task_api import fingerprint

            task_signature = fingerprint()
            params = config["parameters"]
            if cls.PANEL_KIND == "detection" and params.get("sam2_enabled"):
                from ..detection.sam_masks import select

                backend, name = select(params["sam_family"], params["sam2_model"], params["sam3_model"])
                task_signature = (task_signature, backend.signature(name))
            if cls.PANEL_KIND == "detection" and params.get("refine_edges") and params["detail_method"] == "ViTMatte":
                from ..detection.detection_matting import vit_signature

                task_signature = (task_signature, vit_signature())
            if cls.PANEL_KIND == "loader" and params.get("lora_enabled"):
                # ComfyUI may supply an unresolved link here. Never read a missing
                # local row that the connected stack will override at execution.
                if "pipe_opt" in _inputs and scalar(_inputs["pipe_opt"]) is None:
                    return float("nan")
                from .model_registry import get_model_entry

                if lora.supported(get_model_entry(params["model"]) or {}):
                    selected = lora.select(True, params["loras"], _inputs.get("lora_stack"))
                    task_signature = (task_signature, lora.identity(selected))
            from .text_encoders import ENCODER_PREFIXES, selected_encoder_signature

            model = config["parameters"]["model" if cls.PANEL_KIND == "loader" else "model_name"]
            if model.startswith(ENCODER_PREFIXES):
                try:
                    signature = selected_encoder_signature(model)
                except (OSError, ValueError):
                    # Fingerprints receive None for unresolved links. The helper
                    # fingerprints its selected encoder; an unavailable local
                    # fallback must not invalidate an overriding pipe's model.
                    if cls.SETTINGS_INPUT in _inputs and scalar(_inputs[cls.SETTINGS_INPUT]) is None:
                        return configuration
                    raise
                return (configuration, signature, task_signature)
            from .model_acquisition import registered_selection_signature

            return (configuration, registered_selection_signature(model, params.get("quantization")), task_signature)
        return configuration

    @classmethod
    def execute(cls, configuration, **inputs):
        spec = cls._panel_spec()
        config = parse_configuration(configuration, spec)
        params = config["parameters"]
        local_prompt = params.get("user_prompt", "")
        connected_prompt = False
        if cls.PANEL_KIND in SETTINGS_TYPES:
            values, runtime = unpack_settings_pipe(inputs.pop(cls.SETTINGS_INPUT, None), spec["kind"])
            overrides = validate_settings(values, spec)
            if cls.SETTINGS_INPUT == "pipe" and "image" not in runtime:
                raise ValueError(
                    "Connect an image to Smart Detection Prompt Pipe before running Smart Detection (Pipe)."
                )
            inputs = {**runtime, **inputs}
            if overrides.get("result_format") == "Task default":
                overrides.pop("result_format")
            params.update(overrides)
            connected_prompt = "user_prompt" in overrides
            if cls.PANEL_KIND == "loader" and "task" in overrides and "task_sequence" not in overrides:
                params["task_sequence"] = ""
                params["multi_task_mode"] = overrides.get("multi_task_mode", False)
        if cls.PANEL_KIND == "detection":
            # Older API prompts can still supply these removed sockets. The
            # saved panel values now control filtering; discard obsolete kwargs.
            for key in ("confidence", "nms_iou_threshold", "detection_filter"):
                inputs.pop(key, None)
        # Retain direct Python/older linked-API call behavior while saved
        # workflows move their prompt connections to the matching Prompt Pipe.
        for key in OVERRIDES[cls.PANEL_KIND]:
            value = inputs.pop(key, None)
            if scalar(value) is None:
                continue
            if key == "user_prompt" and isinstance(value, (tuple, list)):
                params[key] = [validate_value(item, key, spec["fields"][key]) for item in value]
            else:
                params[key] = validate_value(scalar(value), key, spec["fields"][key])
            if key == "user_prompt":
                connected_prompt = True
        if cls.PANEL_KIND == "loader":
            merge_prompt = params.pop("merge_user_prompt", False)
            if merge_prompt and connected_prompt:
                # Storyboards and still-image tasks combine the connected list into
                # one brief before applying the shared guidance, once.
                if local_prompt.strip():
                    inputs["prompt_source"] = (params["user_prompt"], local_prompt)
                params["user_prompt"] = append_user_guidance(params["user_prompt"], local_prompt)
        seed = config.get("seed")
        external_seed = scalar(inputs.pop("seed_input", None))
        if seed:
            params["seed"] = (
                seed_number(external_seed)
                if seed["source"] == "input" and external_seed is not None
                else secrets.randbits(64)
                if seed["policy"] == "random"
                else seed_number(seed["value"])
            )
        if cls.PANEL_KIND == "loader":
            legacy_system = scalar(inputs.pop("system_prompt", None))
            if legacy_system is not None:
                params["system_prompt"] = validate_pipe_prompt(legacy_system, "system_prompt")
        if cls.PANEL_KIND == "loader" and params.get("system_prompt", "").strip():
            from .model_registry import get_model_entry

            entry = get_model_entry(params["model"]) or {}
            if entry.get("family") != "Florence" and entry.get("backend") != "wd14":
                params["task"] = "Direct Chat"
                params["multi_task_mode"] = False
                params["task_sequence"] = ""
        if cls.PANEL_KIND == "loader" and "result_format" in params:
            direct = {key: scalar(inputs.pop(key)) for key in ("media_mode", "result_format") if key in inputs}
            for key, value in direct.items():
                if key not in overrides:
                    params[key] = validate_value(value, key, spec["fields"][key])
        if cls._engine_schema().is_input_list:
            params = {
                key: value if key == "user_prompt" and isinstance(value, list) else [value]
                for key, value in params.items()
            }
        result = cls._execute_engine(**params, **inputs)
        if seed:
            result.ui = {**(result.ui or {}), "rvtools_seed": [str(scalar(params["seed"]))]}
        return result
