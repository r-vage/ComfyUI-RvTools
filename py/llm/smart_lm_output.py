# ruff: noqa: N999
"""Expose each field of one Smart LM result, retaining Comfy list semantics."""

from comfy_api.latest import io

from ...core import CATEGORY
from ...core.llm.lm_io import RESULT_TYPE, LMResult


class PipeSmartLmOutput(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Smart LM Output [RvTools]",
            display_name="Smart LM Output",
            category=CATEGORY.MAIN.value + CATEGORY.PIPE.value,
            description="Read the original result, reference traits and timeline fields from Smart LM Loader.",
            inputs=[io.Custom(RESULT_TYPE).Input("pipe")],
            outputs=[
                io.Image.Output(
                    "image",
                    is_output_list=True,
                    tooltip="Input image passthrough. Disk frames and video stay at their source.",
                ),
                io.String.Output(
                    "text",
                    is_output_list=True,
                    tooltip="Original generated text, including complete storyboard replies.",
                ),
                io.Custom("RVTOOLS_APPEARANCE").Output(
                    "appearance", tooltip="Transferable traits keyed by reference image content."
                ),
                io.String.Output(
                    "result_format", tooltip="Effective format of the final task after connected overrides."
                ),
                io.String.Output(
                    "scene_prompts",
                    is_output_list=True,
                    tooltip="One H3 prompt per storyboard shot. Other tasks keep their original text list.",
                ),
                io.String.Output("cut_times", tooltip="Storyboard edit times or connected manual cuts, in seconds."),
                io.String.Output("global_direction", tooltip="Storyboard direction. Empty for other tasks."),
            ],
        )

    @classmethod
    def execute(cls, pipe):
        if not isinstance(pipe, LMResult):
            raise TypeError("Connect the result pipe from Smart LM Loader.")
        return io.NodeOutput(*pipe.fields())
