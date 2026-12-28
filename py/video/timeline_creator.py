"""V3 boundaries for model-independent timeline editing."""
import json

from comfy_api.latest import io
from comfy_execution.graph_utils import ExecutionBlocker

from ...core import CATEGORY
from ...core.image.image_blending import BLEND_MODES
from ...core.image.image_helpers import flatten_images, unwrap_value
from ...core.image.resolution_sizing import VIDEO_SIZING
from ...core.llm.settings_controls import LM_LIMITS, SETTINGS_TYPES
from ...core.scene.scene_images import IMAGE_ASSIGNMENTS, IN_ORDER
from ...core.video.creator import prepare
from ...core.video.creator_media import connected_sources
from ...core.video.creator_preprocessing import PREVIEWS, preprocessing_spec
from ...core.video.creator_settings import planning_spec
from ...core.video.creator_state import DEFAULTS, ROLES, parse_state
from ...core.video.creator_writer import WRITER_DEFAULTS, WRITING, matching_task
from ...core.video.video_run import STORAGE_TYPE
from ...core.video.video_source_guidance import GUIDANCE_TYPE
from ...core.video.video_timeline import TIMELINE_TYPE
from ...core.video.video_timeline_settings import SETTINGS_TYPE

_CATEGORY = CATEGORY.MAIN.value + CATEGORY.VIDEO_TIMELINE.value
_PIPE = io.Custom("PIPE")


class VideoTimelineCreatorInputs(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Video Timeline Creator Inputs [RvTools]", display_name="Video Timeline Creator Inputs",
            category=CATEGORY.MAIN.value + CATEGORY.PIPE.value, is_input_list=True,
            description="Collect ordered prompts, connected media and saved runs. Unconnected fields inherit from PIPE.",
            inputs=[_PIPE.Input("pipe", optional=True, lazy=True), io.Image.Input("images", optional=True, lazy=True),
                    io.Video.Input("reference_video", optional=True, lazy=True), io.Audio.Input("audio", optional=True, lazy=True),
                    *[io.Audio.Input(name, optional=True, lazy=True) for name in ROLES],
                    *[io.String.Input(name, force_input=True, optional=True, lazy=True) for name in
                      ("scene_prompts", "global_prompt", "sound_description", "cut_times")],
                    io.Float.Input("storyboard_duration", optional=True, force_input=True, lazy=True),
                    io.Int.Input("width", optional=True, force_input=True, lazy=True),
                    io.Int.Input("height", optional=True, force_input=True, lazy=True),
                    io.Custom(SETTINGS_TYPE).Input("settings", optional=True, lazy=True,
                        tooltip="Legacy input. Choose the render family and planning options in Creator under Generation."),
                    io.Custom(GUIDANCE_TYPE).Input("source_guidance", optional=True, lazy=True,
                        tooltip="Legacy input. Set up a video guide in Creator under Source motion."),
                    io.Custom(STORAGE_TYPE).Input("storage", optional=True),
                    io.String.Input("run_path", optional=True, force_input=True, lazy=True,
                                    tooltip="Load Video Run → run_path. With Storage, New run ignores this link.")],
            outputs=[_PIPE.Output("pipe")])

    @classmethod
    def check_lazy_status(cls, storage=None, **fields):
        mode = getattr(unwrap_value(storage), "run_mode", None)
        if mode in ("Load saved run", "Update selected run"):
            return []
        # A pending link is (None,) on a list-aware V3 node. Skip disconnected
        # and already-resolved inputs, including a real empty list.
        return [key for key, value in fields.items() if isinstance(value, tuple) and value == (None,)
                and not (key == "run_path" and mode == "New run")]

    @classmethod
    def execute(cls, pipe=None, images=None, scene_prompts=None, **fields):
        if getattr(unwrap_value(fields.get("storage")), "run_mode", None) in ("Load saved run", "Update selected run"):
            return io.NodeOutput(ExecutionBlocker(None))
        result = dict(unwrap_value(pipe, {}))
        supplied = {}
        for key, value in fields.items():
            if isinstance(value, tuple) and value == (None,):
                continue
            if unwrap_value(value) is not None:
                result[key] = unwrap_value(value)
                supplied[key] = result[key]
        if images is not None:
            result["images"] = flatten_images(images)
            supplied["images"] = result["images"]
        if scene_prompts is not None:
            result["scene_prompts"] = [scene_prompts] if isinstance(scene_prompts, str) else list(scene_prompts)
        if getattr(result.get("storage"), "run_mode", None) == "New run":
            result.pop("run_path", None)
        if "creator_bindings" in result:
            bindings = dict(result["creator_bindings"])
            if images is not None:
                bindings = {k: v for k, v in bindings.items() if not k.startswith("image:")}
            result["creator_bindings"] = {**bindings, **connected_sources(supplied)}
        return io.NodeOutput(result)


class VideoTimelineCreator(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        planning = planning_spec()
        spec = {"blends": ["cut", *BLEND_MODES], "planning": planning, "lmLimits": LM_LIMITS,
                "writerDefaults": WRITER_DEFAULTS, "sizing": VIDEO_SIZING,
                "referenceFit": {"crop": "Crop to fill", "fit": "Fit with padding", "legacy": "Original scaling"},
                "vocalGuide": True,
                "imageAssignments": [IN_ORDER, *(mode for mode in IMAGE_ASSIGNMENTS if mode != IN_ORDER)],
                "preprocessing": preprocessing_spec(),
                "draftTasks": {model: matching_task(model) for model in planning["fps"]}}
        return io.Schema(
            node_id="Video Timeline Creator (Pipe) [RvTools]", display_name="Video Timeline Creator (Pipe)",
            category=_CATEGORY, is_output_node=True, hidden=[io.Hidden.unique_id],
            description="Drop sources or connect a PIPE. Review cuts, reference pictures, recordings and prompts before rendering.",
            inputs=[_PIPE.Input("pipe", optional=True),
                    io.String.Input("configuration", default=json.dumps({**DEFAULTS, "planning": planning["defaults"],
                                                                          "image_fit": "crop"}), socketless=True,
                                    extra_dict={"widgetType": "RVTOOLS_TIMELINE_CREATOR", "editorSpec": spec})],
            outputs=[_PIPE.Output("pipe")])

    @classmethod
    def validate_inputs(cls, configuration):
        try:
            parse_state(configuration)
        except (ValueError, KeyError, TypeError) as error:
            return str(error)
        return True

    @classmethod
    def fingerprint_inputs(cls, configuration, **_):
        # Refresh connected previews, uploaded files and saved-run revisions on each explicit capture.
        return float("nan")

    @classmethod
    def execute(cls, configuration, pipe=None):
        storage = (pipe or {}).get("storage")
        if getattr(storage, "run_mode", None) in ("Load saved run", "Update selected run"):
            return io.NodeOutput(ExecutionBlocker(None))
        output, ui = prepare(configuration, pipe)
        embedded = ui["action"] in WRITING and ui["state"].get("writer_mode") == "creator"
        if embedded and output["creator_writer"]:
            writer = output["creator_writer"]
            skipped = writer.write_drafts(cls.hidden)
            if skipped:
                ui["targets"] = [s for index, s in zip(writer.selected, writer.ids, strict=True) if index not in skipped]
                ui["warnings"].append("No usable draft for shots " + ", ".join(str(i + 1) for i in skipped))
            ui["drafts_ready"] = True
        if embedded or ui["action"] in ("capture", "assign_images") or ui["action"] in PREVIEWS or (
                ui["state"]["stop"] and ui["action"] not in ("continue", "parts") and not output["creator_writer"]):
            blocked = ExecutionBlocker(None)
            blocked.previews = output["creator_previews"]
            return io.NodeOutput(blocked, ui={"creator": [ui]})
        return io.NodeOutput(output, ui={"creator": [ui]})


class VideoTimelineCreatorOutputs(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Video Timeline Creator Outputs [RvTools]", display_name="Video Timeline Creator Outputs",
            category=CATEGORY.MAIN.value + CATEGORY.PIPE.value,
            description="Connect timeline to Video Loop Start or to Video Timeline Outputs for prompt review.",
            inputs=[_PIPE.Input("pipe")],
            outputs=[_PIPE.Output("pipe"),
                     io.Custom("RVTOOLS_VIDEO_TIMELINE_INPUTS").Output("planner",
                         tooltip="Reserved for older workflows. Use timeline for review and rendering."),
                     io.Image.Output("images", is_output_list=True), io.Video.Output("reference_video"),
                     *[io.Audio.Output(name) for name in ROLES],
                     io.String.Output("scene_prompts", is_output_list=True), io.String.Output("global_prompt"),
                     io.String.Output("sound_description"), io.String.Output("cut_times"), io.Float.Output("duration"),
                     io.Int.Output("width"), io.Int.Output("height"),
                     io.Custom(SETTINGS_TYPES["loader"]).Output("writer", tooltip="Smart LM Loader → Smart LM Output → Prompt Review."),
                     io.Custom(TIMELINE_TYPE).Output("timeline", tooltip="Finished plan for Video Loop Start → plan and creator_plan."),
                     io.Boolean.Output("prepare_guides", tooltip="Run optional motion preprocessing only on new guided renders."),
                     io.String.Output("report", tooltip="Timing, grouping and render details from Creator.")])

    @classmethod
    def execute(cls, pipe):
        result = dict(pipe)
        if not result.get("timeline_state"):
            result, _ = prepare({"version": 1, "stop": False}, result)
        # Keep the original planner slot so saved links to timeline (16) and later outputs retain their indices.
        planner = ExecutionBlocker(None) if result.get("creator_writer") else {"creator": result}
        timeline = result.get("creator_timeline")
        return io.NodeOutput(result, planner, flatten_images(result.get("images")), result.get("reference_video"),
                             *(result.get(name) for name in ROLES), result.get("scene_prompts", []),
                             result.get("global_prompt", ""), result.get("sound_description", ""), result.get("cut_times", ""),
                             result.get("duration", 0.), result.get("width", 0), result.get("height", 0),
                             result.get("creator_writer") or ExecutionBlocker(None),
                             timeline or ExecutionBlocker(None), bool(timeline and result.get("prepare_guides")),
                             timeline.report if timeline else ExecutionBlocker(None))
