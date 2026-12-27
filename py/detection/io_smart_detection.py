# ruff: noqa: N999
"""Expose Smart Detection results while retaining one list entry per image."""

from comfy_api.latest import io

from ...core import CATEGORY


class PipeIoSmartDetection(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="IO Smart Detection [RvTools]",
            display_name="IO Smart Detection",
            category=CATEGORY.MAIN.value + CATEGORY.PIPE.value,
            description="Read the detections and unmarked source images from Smart Detection (Pipe).",
            inputs=[io.Custom("PIPE").Input("pipe")],
            outputs=[
                io.Custom("SEGS").Output("segs", is_output_list=True, tooltip="One group of regions per source image."),
                io.Custom("JSON").Output(
                    "data", is_output_list=True, tooltip="Original detection coordinates and labels."
                ),
                io.Image.Output("image", is_output_list=True, tooltip="Original images without preview boxes."),
                io.Mask.Output("mask", is_output_list=True, tooltip="Combined mask for each image."),
                io.Image.Output(
                    "preview",
                    is_output_list=True,
                    tooltip="Detection preview with boxes when Preview boxes is enabled.",
                ),
            ],
        )

    @classmethod
    def execute(cls, pipe):
        fields = ("segs", "data", "image", "mask")
        if not isinstance(pipe, dict) or not all(isinstance(pipe.get(key), list) for key in fields):
            raise TypeError("Connect the result pipe from Smart Detection (Pipe).")
        preview = pipe.get("preview", pipe["image"])
        outputs = (*(pipe[key] for key in fields), preview)
        if not isinstance(preview, list) or len({len(items) for items in outputs}) != 1:
            raise ValueError("Smart Detection requires one preview, mask, SEGS group and data record per source image.")
        return io.NodeOutput(*outputs)
