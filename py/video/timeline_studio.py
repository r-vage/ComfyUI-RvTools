"""Lazy V3 graph boundaries for Video Timeline Studio."""
import hashlib
import json

from comfy_api.latest import io
from comfy_execution.graph_utils import ExecutionBlocker, GraphBuilder, is_link

from ...core import CATEGORY
from ...core.image.image_helpers import flatten_images, unwrap_value
from ...core.sampling.advanced_sampler import second_stage_schedule
from ...core.sampling.sampler_configuration import sampler_fields
from ...core.video import timeline_studio as studio
from ...core.video import wan_native
from ...core.video.creator_spec import editor_spec
from ...core.video.creator_state import AUTO_SHOTS, ROLES, STUDIO_DEFAULTS, studio_shot_seconds
from ...core.video.video_source_guidance import AUDIO_MODELS
from ...core.video.video_timeline import MODEL_BRANCH

_ID = "Video Timeline Studio (Pipe) [RvTools]"
_INPUTS = io.Custom("RVTOOLS_VIDEO_STUDIO_INPUTS")
_OUTPUTS = io.Custom("RVTOOLS_VIDEO_STUDIO_OUTPUTS")
_PIPE = io.Custom("PIPE")
_CATEGORY = CATEGORY.MAIN.value + CATEGORY.PIPE.value
_MODELS = {
    "model_pipe": (_PIPE, "Primary Smart Model Loader with model, CLIP and VAEs. Use HIGH for Wan 2.2 14B."),
    "patched_model": (io.Model, "Optional model 1 after LoRAs and patches. Replaces only the model in model_pipe."),
    "model_2_pipe": (_PIPE, "Second loader for Wan 2.2 14B LOW or two-stage sampling. CLIP and VAEs stay on model 1."),
    "patched_model_2": (io.Model, "Optional model 2 after its own LoRAs and patches. Takes priority over the second pipe."),
    "audio_vae": (io.Vae, "Override the loader audio VAE for H3 or LTX."),
    "infinitetalk_patch": (io.ModelPatch, "Single-speaker speech patch applied to the selected model only for WAN InfiniteTalk."),
    "audio_encoder": (io.AudioEncoder, "Speech encoder for WAN InfiniteTalk. Encodes the conditioning recording once per queue."),
}
_WAN_PAIRS = {"wan_model": ("model_pipe", "patched_model"), "wan_low": ("model_2_pipe", "patched_model_2")}
_SOURCES = {
    "folder_pipe": (_PIPE, "Smart Folder supplies the destination for new runs and the optional canvas size."),
    "images": (io.Image, "One batch or ordered list of pictures. Build timeline applies changes to the image order."),
    "reference_video": (io.Video, "Use footage for cuts, embedded audio, scene descriptions or a motion guide."),
    "audio": (io.Audio, "Default recording. Choose independent timing, conditioning and delivery tracks inside Studio."),
    **{key: (io.Audio, "Optional independent " + key.replace("_", " ") + " track.") for key in ROLES},
    "scene_prompts": (io.String, "Ordered shot prompts. Build the timeline before asking Smart LM to rewrite them."),
    "global_prompt": (io.String, "Shared visual direction until edited in Studio."),
    "sound_description": (io.String, "Sound direction for generation. A connected recording stays separate."),
    "cut_times": (io.String, "Comma-separated edit boundaries in seconds."),
    "storyboard_duration": (io.Float, "Optional total story duration in seconds."),
    "width": (io.Int, "Override Smart Folder width when Studio uses input dimensions."),
    "height": (io.Int, "Override Smart Folder height when Studio uses input dimensions."),
    "caption_audio": (io.Audio, "Full recording for caption timing, independent of the playback mix."),
    "caption_start": (io.Float, "Start of the selected excerpt within caption audio, in seconds."),
    "caption_review": (io.String, "Reviewed captions to retain with the run."),
}


class VideoTimelineStudioInputs(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        fields = []
        for key, (kind, tip) in {**_MODELS, **_SOURCES}.items():
            options = {"force_input": True} if kind in (io.Int, io.Float, io.String) else {}
            fields.append(kind.Input(key, optional=True, lazy=True, raw_link=True, tooltip=tip, **options))
        return io.Schema(
            node_id="Video Timeline Studio Inputs [RvTools]", display_name="Video Timeline Studio Inputs",
            category=_CATEGORY, description="Connect available sources and models. Studio requests only the active path.",
            inputs=fields, outputs=[_INPUTS.Output("pipe")])

    @classmethod
    def execute(cls, **fields):
        return io.NodeOutput(fields)


def _render_inputs(family, two_stage):
    branch = MODEL_BRANCH[family]
    needed = {"model_pipe", "patched_model"}
    if branch in ("native", "segmented", "ltx") or family in AUDIO_MODELS:
        needed.add("audio_vae")
    if branch == "wan":
        needed.update(("infinitetalk_patch", "audio_encoder"))
    if family == wan_native.DUAL or (branch not in ("ltx", "wan_native") and two_stage):
        needed.update(("model_2_pipe", "patched_model_2"))
    return needed


def _images_archived(state, action):
    # Mirror studio-queue.js. Source discovery can add new batch slots. Other
    # actions can use the project files unless a live or reset slot needs pixels.
    if action in ("build", "capture", "assign_images", "detect"):
        return False
    connected = [
        row for key in ("media", "pending_images") for row in state.get(key, [])
        if row["kind"] == "image" and row.get("binding")
    ]
    return bool(connected) and all(row.get("file") and row.get("storage") == "output" for row in connected)


def _needed(state, project, action, options=None):
    unlock = action == "clear_takes" or (
        action == "remove_take" and options and options.get("part") == 1 and not options.get("replacement"))
    if unlock and state.get("run", {}).get("source_guidance") and any(
        m.get("binding") == "video:0" and not m.get("file") for m in state.get("original_media", ())
    ):
        return {"reference_video"}
    if action in ("list", "load_project", "open", "pick", "restore", "watch", "refresh", "output", *studio.REMOVALS):
        return set()
    if action == "project_folder":
        return {"folder_pipe"} if not project["path"] else set()
    needed = set(_SOURCES) if not project["path"] else set()
    if "images" in needed and _images_archived(state, action):
        needed.remove("images")
    if action in studio.RENDERS:
        family = state.get("run", {}).get("family", state["planning"]["model"])
        sampler = project["sampler"]
        second = sampler["two_stage"] and second_stage_schedule(sampler)[1] > 0
        needed.update(_render_inputs(family, second))
        if family in wan_native.FPS:
            for key, sockets in _WAN_PAIRS.items():
                if project["sampler"][key] != wan_native.CONNECTED:
                    needed.difference_update(sockets)
    else:
        needed.difference_update(("caption_review", "caption_audio", "caption_start"))
    return needed


def _wan_loaders(graph, files):
    """Keep internal models on ComfyUI's normal cached loader nodes, even on a saved run without a pipe."""
    links = {}
    for role, name in files.items():
        folder = {"clip": "text_encoders", "vae": "vae"}.get(role, "diffusion_models")
        selected = wan_native.resolve_file(folder, name, role)
        name = selected.relative_path
        if role == "clip":
            node = graph.node("CLIPLoader", clip_name=name, type="wan")
        elif role == "vae":
            node = graph.node("VAELoader", vae_name=name)
        else:
            node = graph.node("UNETLoader", unet_name=name, weight_dtype="default")
        # ComfyUI keys each expanded child by all inputs, but forwards only
        # declared parameters to these loaders. Keep local paths out of the graph.
        node.set_input("rvtools_file_revision", hashlib.sha256(repr(selected.fingerprint()).encode()).hexdigest())
        links["wan_" + role] = node.out(0)
    return links


class VideoTimelineStudio(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        spec = editor_spec(studio=True)
        spec["sampler"] = sampler_fields(settings=False)
        # ComfyUI validates upstream inputs before the lazy execution check.
        spec["renderInputs"] = {family: {"single": sorted(_render_inputs(family, False)),
                                         "two_stage": sorted(_render_inputs(family, True))}
                                for family in MODEL_BRANCH}
        for family in wan_native.FPS:
            spec["renderInputs"][family].update(selectors=_WAN_PAIRS, connected=wan_native.CONNECTED)
        spec["shotSeconds"] = {family: studio_shot_seconds(family) for family in spec["planning"]["fps"]}
        planning = spec["planning"]["defaults"]
        defaults = {**STUDIO_DEFAULTS, "planning": planning, "duration": studio_shot_seconds(planning["model"]),
                    "count": AUTO_SHOTS, "image_fit": "crop", "writer_mode": "creator", "studio": studio.DEFAULTS,
                    "skip_tail_frames": 0}
        return io.Schema(
            node_id=_ID, display_name="Video Timeline Studio (Pipe)",
            category=CATEGORY.MAIN.value + CATEGORY.VIDEO_TIMELINE.value,
            description="Build and render a timeline in parts. Review alternate takes before sending the selected cut to finishing.",
            inputs=[_INPUTS.Input("pipe", optional=True, lazy=True),
                    io.String.Input("configuration", default=json.dumps(defaults), socketless=True,
                                    extra_dict={"widgetType": "RVTOOLS_VIDEO_STUDIO", "editorSpec": spec})],
            outputs=[_OUTPUTS.Output("pipe")], is_output_node=True, is_input_list=True, enable_expand=True,
            accept_all_inputs=True, hidden=[io.Hidden.unique_id])

    @classmethod
    def validate_inputs(cls, configuration):
        try:
            studio.parse(unwrap_value(configuration))
        except (ValueError, KeyError, TypeError, RecursionError, AttributeError) as error:
            return str(error)
        return True

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        return float("nan")

    @classmethod
    def check_lazy_status(cls, configuration, pipe=None, **kwargs):
        state, project, action, options = studio.parse(unwrap_value(configuration))
        return ["pipe"] if isinstance(pipe, tuple) and pipe == (None,) and _needed(state, project, action, options) else []

    @classmethod
    def execute(cls, configuration, pipe=None, **resolved):
        raw = unwrap_value(configuration)
        state, project, action, options = studio.parse(raw)
        if action == "output":
            return io.NodeOutput(studio.output(state, project) or ExecutionBlocker(None))
        needed = _needed(state, project, action, options)
        bindings = unwrap_value(pipe) if needed else None
        inputs = {k: v for k, v in (bindings or {}).items() if k in needed}
        links = {k: v for k, v in inputs.items() if is_link(v)}
        files = {}
        if action in studio.RENDERS:
            family = state.get("run", {}).get("family", state["planning"]["model"])
            files = wan_native.internal_files(family, project["sampler"])
        if links or (files and not resolved):
            graph = GraphBuilder()
            links.update(_wan_loaders(graph, files))
            worker = graph.node(_ID, configuration=raw, **links)
            worker.set_override_display_id(str(cls.hidden.unique_id))
            return io.NodeOutput(worker.out(0), expand=graph.finalize())
        for key, value in resolved.items():
            if key in needed:
                inputs[key] = value if key in ("images", "scene_prompts") else unwrap_value(value)
        if "model" in files:
            inputs["model_pipe"] = {"model": unwrap_value(resolved["wan_model"]), "model_name": files["model"],
                                    "clip": unwrap_value(resolved["wan_clip"]),
                                    "vae": unwrap_value(resolved["wan_vae"]), "vae_name": files["vae"]}
        if "low" in files:
            inputs["model_2_pipe"] = {"model": unwrap_value(resolved["wan_low"]), "model_name": files["low"]}
        if "images" in inputs:
            inputs["images"] = flatten_images(inputs["images"])
        ui, owners = studio.operate(state, project, action, options, inputs, cls.hidden)
        blocked = ExecutionBlocker(None)
        blocked.previews = owners
        return io.NodeOutput(blocked, ui={"creator": [ui]})


class VideoTimelineStudioOutputs(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Video Timeline Studio Outputs [RvTools]", display_name="Video Timeline Studio Outputs",
            category=_CATEGORY, description="Deliver the picked cut with transitions applied once. Studio preview actions stop upstream.",
            inputs=[_OUTPUTS.Input("pipe")], outputs=[
                io.AnyType.Output("source", tooltip="Original retained frames or VIDEO for adjustments, upscale or Save Video Data."),
                io.Audio.Output("audio", tooltip="Final soundtrack. Generated clip audio stays embedded when this is empty."),
                io.Float.Output("fps"), io.Int.Output("width"), io.Int.Output("height"), io.Int.Output("frames"),
                io.Float.Output("duration", tooltip="Duration of the selected cut in seconds, excluding warmup."),
                _PIPE.Output("caption_context"), io.String.Output("run_path"),
                _PIPE.Output("generation", tooltip="Delivery settings including video_parts for a mixed cut."),
                io.String.Output("parts_json", tooltip="Picked prompts, exact seeds, sampler settings and model per part."),
                io.String.Output("report")])

    @classmethod
    def execute(cls, pipe):
        return io.NodeOutput(*pipe)
