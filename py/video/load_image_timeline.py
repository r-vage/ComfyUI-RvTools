# Manual image slots feeding the image timeline renderer through a PIPE.
import json

from comfy_api.latest import io

from ...core import CATEGORY
from ...core.image.image_blending import BLEND_MODES, BLEND_TOOLTIPS
from ...core.image.image_timeline_loader import (
    WIDGET_TYPE,
    default_configuration,
    fingerprint,
    load_images,
    timeline_report,
    validate_configuration,
)


class LoadImageTimelinePipe(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Load Image Timeline (Pipe) [RvTools]",
            display_name="Load Image Timeline (Pipe)",
            category=CATEGORY.MAIN.value + CATEGORY.VIDEO_TIMELINE.value,
            is_output_node=True,
            description="Arrange stills, choose framing and blend into the next included image. One image can supply "
                        "sampler, prompts and seed metadata. Resolve inputs reads connected dimensions. "
                        "Load Image Timeline Outputs provides a fitted batch and a pipe with originals for Image Timeline Video.",
            inputs=[
                io.Custom("PIPE").Input("pipe", optional=True),
                io.String.Input(
                    "configuration",
                    socketless=True,
                    default=json.dumps(default_configuration()),
                    extra_dict={
                        "widgetType": WIDGET_TYPE,
                        "editorSpec": {
                            "blend_modes": ["inherit", "cut", *BLEND_MODES],
                            "blend_tooltips": BLEND_TOOLTIPS,
                        },
                    },
                ),
            ],
            outputs=[io.Custom("PIPE").Output("pipe")],
        )

    @classmethod
    def validate_inputs(cls, configuration):
        try:
            config = validate_configuration(configuration)
            if not any(row["enabled"] and row["file"] is not None for row in config["images"]):
                return "Add and enable at least one image slot."
        except (ValueError, TypeError) as error:
            return str(error)
        return True

    @classmethod
    def fingerprint_inputs(cls, configuration, **_inputs):
        return fingerprint(configuration)

    @classmethod
    def execute(cls, configuration, pipe=None):
        pipe = dict(pipe or {})
        width, height = pipe.get("width"), pipe.get("height")
        output = load_images(configuration, width, height)
        report = timeline_report(output)
        ui = {"rvtools_image_timeline": [{
            "width": output["width"], "height": output["height"],
            "input_dimensions": {"width": width, "height": height}, "report": report,
        }]}
        pipe.pop("image_timeline_batch", None)
        pipe.update(output, image_timeline_report=report)
        return io.NodeOutput(pipe, ui=ui)
