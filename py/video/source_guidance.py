"""Source-guided timeline conditioning, model choices and decoding."""
from comfy_api.latest import io

from ...core import CATEGORY
from ...core.video.video_guided_conditioning import guided_conditioning, guided_decode
from ...core.video.video_source_guidance import GUIDE_AUDIO, H3_VIDEO, LTX_VIDEO

_CATEGORY = CATEGORY.MAIN.value + CATEGORY.VIDEO_GUIDANCE.value
_DECODE = "RVTOOLS_GUIDED_VIDEO_DECODE"


class VideoGuidedConditioning(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Video Guided Conditioning [RvTools]", display_name="Video Guided Conditioning", category=_CATEGORY,
            inputs=[io.AnyType.Input("plan"), io.Int.Input("index", force_input=True), io.Model.Input("model"),
                    io.Clip.Input("clip"), io.Vae.Input("vae"), io.Int.Input("width", force_input=True),
                    io.Int.Input("height", force_input=True), io.Image.Input("images", optional=True),
                    io.Vae.Input("audio_vae", optional=True, lazy=True), io.Video.Input("previous", optional=True)],
            outputs=[io.Custom("PIPE").Output("pipe"), io.Custom(_DECODE).Output("decoding")])

    @classmethod
    def check_lazy_status(cls, plan, audio_vae=None, **kwargs):
        needs_audio = plan["family"] == LTX_VIDEO or plan["settings"].get("audio_mode") == GUIDE_AUDIO
        return ["audio_vae"] if needs_audio and audio_vae is None else []

    @classmethod
    def execute(cls, **inputs):
        positive, latent, crop, keep, model, negative, decoding = guided_conditioning(**inputs)
        pipe = dict(zip(("any1", "any2", "any3", "any4", "any5", "any6"),
                        (positive, latent, crop, keep, model, negative), strict=True))
        return io.NodeOutput(pipe, decoding)


class VideoGuidedDecode(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Video Guided Decode [RvTools]", display_name="Video Guided Decode", category=_CATEGORY,
            inputs=[io.Latent.Input("samples"), io.Vae.Input("vae"), io.Custom(_DECODE).Input("decoding"),
                    io.Vae.Input("audio_vae", optional=True, lazy=True)],
            outputs=[io.Image.Output("images"), io.Audio.Output("audio")])

    @classmethod
    def check_lazy_status(cls, decoding, audio_vae=None, **kwargs):
        return ["audio_vae"] if decoding["family"] in (H3_VIDEO, LTX_VIDEO) and audio_vae is None else []

    @classmethod
    def execute(cls, **inputs):
        return io.NodeOutput(*guided_decode(**inputs))
