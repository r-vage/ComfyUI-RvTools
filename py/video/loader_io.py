"""Optional input pipes and typed outputs for the two media editors."""
from comfy_api.latest import io

from ...core import CATEGORY
from ...core.image.image_timeline_loader import fitted_batch
from ...core.video.video_reference_range import RANGE_TYPE

PIPE = io.Custom("PIPE")
_CATEGORY = CATEGORY.MAIN.value + CATEGORY.PIPE.value


def _dimensions(maximum):
    return [
        io.Int.Input(name, optional=True, force_input=True, min=0, max=maximum,
                     tooltip=f"Override local {name}. Zero derives it from the first included source.")
        for name in ("width", "height")
    ]


class _Inputs:
    @classmethod
    def execute(cls, pipe=None, **values):
        return io.NodeOutput({**(pipe or {}), **{k: v for k, v in values.items() if v is not None}})


class LoadVideoInputs(_Inputs, io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Load Video Inputs [RvTools]", display_name="Load Video Inputs", category=_CATEGORY,
            description="Pass size, fixed FPS and a reference range to Load Video (Pipe). Connected values override the incoming pipe.",
            inputs=[
                PIPE.Input("pipe", optional=True),
                *_dimensions(16384),
                io.Float.Input("fps", optional=True, force_input=True, min=1.0, max=240.0,
                               tooltip="Override the local FPS in Fixed FPS mode."),
                io.Custom(RANGE_TYPE).Input("reference_range", optional=True),
            ],
            outputs=[PIPE.Output("pipe")],
        )


class LoadVideoOutputs(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Load Video Outputs [RvTools]", display_name="Load Video Outputs", category=_CATEGORY,
            description="Read the joined video, selected generation data, exact duration in seconds and report.",
            inputs=[PIPE.Input("pipe")],
            outputs=[io.Video.Output("video"), PIPE.Output("generation_data"), io.Float.Output("duration"),
                     io.String.Output("report")],
        )

    @classmethod
    def execute(cls, pipe):
        if not isinstance(pipe, dict) or not {"video", "generation_data", "duration", "report"} <= pipe.keys():
            raise ValueError("Connect Load Video (Pipe) to Load Video Outputs.")
        return io.NodeOutput(pipe["video"], pipe["generation_data"], pipe["duration"], pipe["report"])


class LoadImageTimelineInputs(_Inputs, io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Load Image Timeline Inputs [RvTools]", display_name="Load Image Timeline Inputs",
            category=_CATEGORY, description="Set the image canvas. Preserve inherited timeline fields, including audio.",
            inputs=[PIPE.Input("pipe", optional=True), *_dimensions(8192)], outputs=[PIPE.Output("pipe")],
        )


class LoadImageTimelineOutputs(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Load Image Timeline Outputs [RvTools]", display_name="Load Image Timeline Outputs",
            category=_CATEGORY, description="Keep original images and per-image options in the timeline pipe. Output a fitted IMAGE batch separately.",
            inputs=[PIPE.Input("pipe")], accept_all_inputs=True,
            outputs=[
                PIPE.Output("pipe", tooltip="Original images and slot settings for Image Timeline Video."),
                io.Image.Output("images", is_output_list=True, tooltip="One fitted batch without blending."),
                io.String.Output("report"),
            ],
        )

    @classmethod
    def execute(cls, pipe, _skip_images=False):
        if not isinstance(pipe, dict) or not {"images", "image_timeline_report"} <= pipe.keys():
            raise ValueError("Connect Load Image Timeline (Pipe) to Load Image Timeline Outputs.")
        result = dict(pipe)
        images = [] if _skip_images else fitted_batch(result)
        result.pop("image_timeline_batch", None)
        result.pop("image_timeline_metadata_fields", None)
        report = result.pop("image_timeline_report")
        return io.NodeOutput(result, images, report)
