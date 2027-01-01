"""Expose, review and route a completed video timeline."""
from comfy_api.latest import io

from ...core import CATEGORY
from ...core.image.image_helpers import unwrap_value
from ...core.video.minimax_h3_clips import CLIP_PLAN_TYPE, clip_at, clip_conditioning
from ...core.video.minimax_h3_prompts import segment_prompt
from ...core.video.video_timeline import MODEL_BRANCH, TIMELINE_TYPE, model_path
from ...core.video.wan_timeline import WAN_TYPE, part_overlap, resolve_wan_part, wan_parts

_CATEGORY = CATEGORY.MAIN.value + CATEGORY.VIDEO_TIMELINE.value


class VideoTimelineOutputs(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Video Timeline Outputs [RvTools]", display_name="Video Timeline Outputs",
            category=CATEGORY.MAIN.value + CATEGORY.PIPE.value, is_input_list=True,
            description="Read the planned scenes, timing, tracks and matched Smart LM Loader inputs from one timeline.",
            inputs=[io.Custom(TIMELINE_TYPE).Input("timeline"),
                    io.Custom("RVTOOLS_APPEARANCE").Input("appearance", optional=True,
                        tooltip="Skip already described targets. Matching pictures are omitted from writer_images.")],
            outputs=[
                io.Custom(TIMELINE_TYPE).Output("timeline"),
                io.String.Output("scene_prompts", is_output_list=True,
                                 tooltip="Compiled text per scene or H3 shot group. Connect to Prompt Review."),
                io.Image.Output("scene_images", is_output_list=True, tooltip="One assigned image per original shot, paired with description_prompts."),
                io.String.Output("report"),
                io.Int.Output("total_frames"),
                io.Float.Output("fps"),
                io.Float.Output("duration"),
                io.String.Output("model_family", tooltip="Selected render family for shared model settings."),
                io.String.Output("description_prompts", is_output_list=True,
                                 tooltip="Scene-only requests for the optional prompt writer. The compiled scene prompts already include global direction."),
                io.Audio.Output("soundtrack"), io.Audio.Output("conditioning_audio"),
                io.Image.Output("writer_images", is_output_list=True),
                io.String.Output("writer_prompts", is_output_list=True),
            ],
        )

    @classmethod
    def execute(cls, timeline, appearance=None):
        timeline = unwrap_value(timeline)
        values = timeline.planner_outputs()
        writer = timeline.writer_inputs(values[2], values[8], appearance)
        return io.NodeOutput(*values, timeline.soundtrack, timeline.guide, *writer)


class VideoTimelineIO(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Video Timeline I/O [RvTools]", display_name="Video Timeline I/O",
            category=CATEGORY.MAIN.value + CATEGORY.PIPE.value, is_input_list=True,
            inputs=[io.Custom(TIMELINE_TYPE).Input("timeline"), io.String.Input("reviewed_prompts", force_input=True),
                    io.AnyType.Input("timing_review", optional=True,
                                     tooltip="Wait for the enabled transcript timing preview before starting a new run.")],
            outputs=[io.Custom(TIMELINE_TYPE).Output("timeline"), io.Audio.Output("soundtrack"),
                     io.Audio.Output("conditioning_audio")])

    @classmethod
    def execute(cls, timeline, reviewed_prompts, timing_review=None):
        reviewed = unwrap_value(timeline).reviewed(reviewed_prompts)
        return io.NodeOutput(reviewed, reviewed.soundtrack, reviewed.guide)


class VideoTimelineSelect(io.ComfyNode):
    @staticmethod
    def _branch(plan):
        key = MODEL_BRANCH[model_path(plan)]
        if key in ("ltx", "wan_native"):
            raise ValueError("Open native LTX and Wan runs in Video Timeline Studio to render or resume them.")
        return key

    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Video Timeline Select [RvTools]", display_name="Video Timeline Select",
            category=_CATEGORY, description="Request only the branch selected by the current or restored render plan.",
            inputs=[io.AnyType.Input("plan", tooltip="Resolved render plan or model_family from Video Timeline Outputs or Load Video Run."), *[io.AnyType.Input(k, optional=True, lazy=True)
                                               for k in ("native", "segmented", "wan", "guided")]],
            outputs=[io.AnyType.Output("value")], hidden=[io.Hidden.dynprompt, io.Hidden.unique_id])

    @classmethod
    def check_lazy_status(cls, plan, **values):
        key = cls._branch(plan)
        connected = cls.hidden.dynprompt.get_node(cls.hidden.unique_id)["inputs"]
        if key not in connected:
            raise ValueError(f"Connect or enable the {model_path(plan)} input of Video Timeline Select.")
        return [key] if values.get(key) is None else []

    @classmethod
    def execute(cls, plan, native=None, segmented=None, wan=None, guided=None):
        branches = {"native": native, "segmented": segmented, "wan": wan, "guided": guided}
        return io.NodeOutput(branches[cls._branch(plan)])


class VideoTimelineNativeConditioning(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Video Timeline Native Conditioning [RvTools]",
            display_name="Video Timeline Native Conditioning", category=CATEGORY.MAIN.value + CATEGORY.MINIMAX.value,
            inputs=[io.Custom(CLIP_PLAN_TYPE).Input("plan"), io.Int.Input("index", force_input=True),
                    io.Clip.Input("clip"), io.Vae.Input("vae"), io.Int.Input("width", force_input=True),
                    io.Int.Input("height", force_input=True), io.Image.Input("images", optional=True),
                    io.Video.Input("previous", optional=True, tooltip="The retained parts supply motion and generated sound for a continued shot."),
                    io.Vae.Input("audio_vae", optional=True, tooltip="Encodes the conditioning track for Native H3 with source audio. Also carries generated sound across a motion-guided join when no soundtrack or guide is selected."),
                    io.AnyType.Input("reference_mode", optional=True)],
            outputs=[io.Conditioning.Output("positive"), io.Latent.Output("latent"),
                     io.Int.Output("keep_frames"), io.Int.Output("crop_start")])

    @classmethod
    def execute(cls, plan, index, clip, vae, width, height, images=None, previous=None,
                audio_vae=None, reference_mode="first_and_last"):
        positive, latent, keep, _ = clip_conditioning(plan, index, clip, vae, width, height, 0,
                                                     reference_mode, images, audio_vae, previous)
        return io.NodeOutput(positive, latent, keep, clip_at(plan, index).crop_start)


class VideoTimelineWanStep(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(node_id="Video Timeline WAN Step [RvTools]", display_name="Video Timeline WAN Step",
            category=CATEGORY.MAIN.value + CATEGORY.VIDEO_WAN.value,
            inputs=[io.Custom(WAN_TYPE).Input("plan"), io.Int.Input("index", force_input=True),
                    io.Image.Input("images"), io.AnyType.Input("previous", optional=True),
                    io.Combo.Input("blend_mode", options=["linear", "pyramid"])],
            outputs=[io.Image.Output("start_image"), io.Image.Output("motion_tail"), io.Int.Output("keep_frames"),
                     io.Int.Output("crop_start"), io.Int.Output("audio_start"), io.Int.Output("context_length"),
                     io.Int.Output("motion_frame_count"), io.String.Output("prompt")])

    @classmethod
    def execute(cls, plan, index, images, previous=None, blend_mode="linear"):
        step = resolve_wan_part(plan, index, images, previous, blend_mode)
        part = wan_parts(plan)[index]
        motion_frames = part_overlap(part, plan["overlap_frames"])
        return io.NodeOutput(*step, plan["context_length"], motion_frames,
                             segment_prompt("", part["image_index"], plan=plan, task=part))
