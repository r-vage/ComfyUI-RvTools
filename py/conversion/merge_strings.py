from comfy_api.latest import io

from ...core import CATEGORY
from ...core.text.regex_helper import clean_string_parts, join_string_parts


class ConversionMergeStrings(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Merge Strings [RvTools]",
            display_name="Merge Strings",
            category=CATEGORY.MAIN.value + CATEGORY.TEXT.value,
            description=(
                "Combine matching entries from each input, one prompt at a time. "
                "A single string applies to every prompt. Use Join to combine a whole list into one string."
            ),
            inputs=[
                io.Int.Input(
                    "inputcount",
                    default=2,
                    min=1,
                    max=64,
                    step=1,
                    socketless=True,
                    tooltip="Use the first inputcount string sockets, in order.",
                ),
                io.String.Input("Delimiter", default=", ", tooltip="Separator between strings. Use \\n for a newline."),
                io.Boolean.Input(
                    "return_as_list",
                    default=False,
                    tooltip="Off combines each row into one prompt. On emits its nonempty strings separately.",
                ),
                io.String.Input("string_1", force_input=True, default="", optional=True, tooltip="String input #1."),
                io.String.Input("string_2", force_input=True, default="", optional=True, tooltip="String input #2."),
            ],
            outputs=[io.String.Output("string", is_output_list=True)],
        )

    @classmethod
    def execute(cls, inputcount, Delimiter=", ", return_as_list=False, **kwargs):
        # ComfyUI maps the inputs together. Only combine fragments from this row.
        parts = clean_string_parts(kwargs.get(f"string_{i}") for i in range(1, min(inputcount, 64) + 1))
        if return_as_list:
            return io.NodeOutput(parts or [""])
        return io.NodeOutput([join_string_parts(parts, Delimiter)])
