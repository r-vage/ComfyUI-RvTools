# ruff: noqa: N999
"""Native main-setting widgets that can be promoted onto ComfyUI subgraphs."""

from comfy_api.latest import io

from ...core import CATEGORY
from ...core.llm.panel_configuration import editor_spec, parse_settings_pipe
from ...core.llm.settings_controls import SETTINGS_TYPES, settings_fields
from ...core.llm.text_encoders import ENCODER_PREFIXES, selected_encoder_signature


class _NativeSettings(io.ComfyNode):
    KIND = ""
    TITLE = ""

    @classmethod
    def define_schema(cls):
        fields = settings_fields(cls.KIND)
        model_key = "model" if cls.KIND == "loader" else "model_name"
        fields[model_key].options = [name for name in fields[model_key].options if not name.startswith("__SEP__")]
        if fields[model_key].default not in fields[model_key].options:
            fields[model_key].default = next(iter(fields[model_key].options), "")
        return io.Schema(
            node_id=f"{cls.TITLE} [RvTools]",
            display_name=cls.TITLE,
            category=CATEGORY.MAIN.value + CATEGORY.SETTINGS.value,
            description="Native controls for subgraphs. Connect settings to the matching panel's pipe_opt; promote these widgets to edit them on the subgraph.",
            inputs=list(fields.values()),
            outputs=[io.Custom(SETTINGS_TYPES[cls.KIND]).Output("settings")],
        )

    @classmethod
    def validate_inputs(cls, quantization, task=None):
        # Catalog IDs and saved name aliases can outlive the current combo list.
        # The consuming loader/detector validates task existence and compatibility.
        if task is not None and (not isinstance(task, str) or not task):
            return "Task must be text."
        # Registry-specific GGUF choices extend the initial placeholder list.
        return (
            True
            if quantization is None or isinstance(quantization, str) and quantization
            else "Quantization must be text."
        )

    @classmethod
    def fingerprint_inputs(cls, model=None, model_name=None, **_inputs):
        selected = model if cls.KIND == "loader" else model_name
        if selected is None:
            # A linked model has no constant value during fingerprinting.
            return float("nan")
        if selected.startswith(ENCODER_PREFIXES):
            return selected_encoder_signature(selected)
        from ...core.llm.model_acquisition import registered_selection_signature

        return registered_selection_signature(selected, _inputs.get("quantization"))

    @classmethod
    def execute(cls, **values):
        spec = editor_spec(cls.define_schema(), cls.KIND)
        payload = {"version": 1, "kind": cls.KIND, "parameters": values}
        payload["parameters"] = parse_settings_pipe(payload, spec)
        return io.NodeOutput(payload)


class ConfigSmartLmSettings(_NativeSettings):
    KIND = "loader"
    TITLE = "Smart LM Settings"


class ConfigSmartDetectionSettings(_NativeSettings):
    KIND = "detection"
    TITLE = "Smart Detection Settings"
