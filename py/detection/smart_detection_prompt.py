# ruff: noqa: N999
"""Collect an image batch, seed, query and settings for Smart Detection."""

from comfy_api.latest import io

from ...core import CATEGORY
from ...core.llm.settings_controls import SETTINGS_TYPES
from ...core.llm.settings_pipe import merge_detection_prompt_pipe


class PipeSmartDetectionPrompt(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Smart Detection Prompt Pipe [RvTools]",
            display_name="Smart Detection Prompt Pipe",
            category=CATEGORY.MAIN.value + CATEGORY.PIPE.value,
            description="Connect image here for Smart Detection (Pipe). Optional query, seed and image connections override values from an incoming detection pipe.",
            inputs=[
                io.String.Input(
                    "user_input",
                    optional=True,
                    force_input=True,
                    tooltip="Detection query or class-filter text. Empty text clears the incoming query. Like Smart Detection, a prompt list uses its first string.",
                ),
                io.Custom(SETTINGS_TYPES["detection"]).Input(
                    "pipe_opt",
                    optional=True,
                    tooltip="Optional native settings or another detection prompt pipe. An unconnected query preserves its values.",
                ),
                io.Image.Input(
                    "image",
                    optional=True,
                    tooltip="Source image or batch. Leave disconnected to inherit images from the previous pipe.",
                ),
                io.Int.Input(
                    "seed_input",
                    optional=True,
                    force_input=True,
                    min=0,
                    max=(1 << 64) - 1,
                    tooltip="One seed for this batch. Turn off Local seed on Smart Detection (Pipe) to use it.",
                ),
            ],
            outputs=[
                io.Custom(SETTINGS_TYPES["detection"]).Output(
                    "settings",
                    tooltip="Connect to Smart Detection (Pipe) or the original Smart Detection settings input.",
                )
            ],
            is_input_list=True,
        )

    @classmethod
    def execute(cls, user_input=None, pipe_opt=None, image=None, seed_input=None):
        return io.NodeOutput(merge_detection_prompt_pipe(pipe_opt, user_input, image, seed_input))
