"""Expose the installed video guide processors as a standalone node."""

from comfy_api.latest import io

from ...core import CATEGORY
from ...core.storage.cache_artifacts import artifact_fingerprint
from ...core.video.guide_processors import process_video, processor_catalog, processor_widgets


class VideoGuidancePreprocessor(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        choices = [io.DynamicCombo.Option("none", [])]
        for name, node in processor_catalog().items():
            widgets = processor_widgets(node)
            if widgets is not None:
                choices.append(io.DynamicCombo.Option(name, widgets))
        return io.Schema(
            node_id="Video AIO Preprocessor [RvTools]",
            display_name="Video AIO Preprocessor",
            category=CATEGORY.MAIN.value + CATEGORY.VIDEO_GUIDANCE.value,
            inputs=[
                io.Video.Input("video"),
                io.DynamicCombo.Input(
                    "processor",
                    options=choices,
                    tooltip="Choose an installed AIO Aux image preprocessor or ComfyUI Canny. Its controls appear below.",
                ),
                io.Int.Input(
                    "frames_per_batch",
                    default=8,
                    min=1,
                    max=64,
                    tooltip="Maximum frames sent to the image preprocessor at once. Lower this to use less memory.",
                ),
            ],
            outputs=[io.Video.Output("prepared_video", tooltip="Processed frames with the source timing and audio.")],
        )

    @classmethod
    def fingerprint_inputs(cls, **_inputs):
        return artifact_fingerprint()

    @classmethod
    def execute(cls, video, processor, frames_per_batch=8):
        return io.NodeOutput(process_video(video, processor, frames_per_batch))
