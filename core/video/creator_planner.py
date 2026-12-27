"""Adapter from an edited clock to the existing model-specific planning engines."""
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from itertools import pairwise
import math

from ..scene.scene_images import IN_ORDER
from .creator_media import fit_audio
from .creator_settings import CONTROLS
from .creator_state import edges, transitions
from .minimax_h3_clips import H3ClipPlan
from .video_resume import plan_ranges
from .video_source_guidance import GUIDED_MODELS, H3_VIDEO, MOTION_OUTLINES, NO_CUTS, is_guided
from .video_stream import video_frame_source
from .video_timeline import DURATIONS, MODELS, Scene, plan_timeline, timeline_fps


def project(shots, fps):
    times = edges(shots)
    frames = [round(t * fps) for t in times]
    # Avoid an extra frame when decimal seconds represent an exact frame boundary.
    frames[-1] = math.ceil(times[-1] * fps - Fraction(1, 10**8))
    if any(a >= b for a, b in pairwise(frames)):
        raise ValueError(f"Every shot must cover at least one frame at {fps} FPS. Move or merge the adjacent cuts.")
    return frames


def creator_clock(editable, fps, video):
    state, indices = editable
    shots = state["shots"]
    frames = project(shots, fps)
    scenes = []
    for row, (start, end) in zip(shots, pairwise(frames), strict=True):
        text = "\n\n".join(s for s in (state["direction"], row["prompt"]) if s.strip())
        scenes.append(Scene(0, indices.get(row.get("image")), start, end, text, row["prompt"], row["origin"] == "manual"))
    length = video_frame_source(video).timing.duration if video is not None else edges(shots)[-1]
    sources = [{"id": "creator", "start": 0, "end": frames[-1], "source_start": "0", "source_end": str(length),
                "joined_start": "0", "source_seconds_per_frame": str(length / frames[-1])}]
    return tuple(scenes), sources


def part_map(shots, plan):
    _, fps, ranges = plan_ranges(plan)
    frames = project(shots, fps)
    return [{"start": start, "count": length, "shots": [
        row["id"] for row, (a, b) in zip(shots, pairwise(frames), strict=True) if a < start + length and b > start
    ]} for start, length in ranges]


def needs_motion_video(timeline):
    return (is_guided(getattr(timeline, "plan", None))
            and bool(timeline.plan.get("source_metadata", {}).get("creator"))
            and not timeline.plan["settings"].get("prepared_guide"))


def attach_motion_video(timeline, video, *, creator_label=None):
    """Bind optional downstream preprocessing without feeding the editor back into itself."""
    if video is None or not needs_motion_video(timeline):
        return timeline
    label = creator_label or getattr(video, "rvtools_preprocessor", None) or "External video"
    settings = {**timeline.plan["settings"], "prepared_guide": label}
    if creator_label and settings["guide"] == MOTION_OUTLINES:
        settings["creator_outlines"] = True
    report = timeline.report + f"\nPrepared guide · {label}"
    plan = {**timeline.plan, "settings": settings, "report": report}
    result = replace(timeline, plan=plan, report=report, source_video=video)
    if plan["family"] == H3_VIDEO:
        # Ref2VA uses different instructions for built-in outlines and a prepared guide.
        sound = plan["source_metadata"]["creator"]["sound"]
        result = result.reviewed(result.generation_prompts(sound_description=sound))
    return result


def integrated_plan(pipe):
    """Project the edited shots onto the chosen model clock, preserving saved-run controls."""
    state = pipe["timeline_state"]
    planning = state["planning"]
    options = {key: planning[key] for key in CONTROLS}
    # Saved runs keep their original generation family and technical settings.
    # Changing the model or the canvas requires a new run.
    if run := state.get("run"):
        options.update(run["controls"])
        options["model"] = run["family"]
    model = options.setdefault("model", MODELS[0])
    options["skip_tail_frames"] = 0
    settings = {k: v for k, v in options.items() if k in (
        "guidance", "shot_mode", "max_group_seconds", "h3_capacity", "wan_context", "wan_overlap",
        "opening_warmup", "warmup", "writer_mode"
    )}
    fps = timeline_fps(model)
    shots = state["shots"]
    count = project(shots, fps)[-1]
    indices = {key: i for i, key in enumerate(pipe["picture_ids"])}
    if any(s.get("image") and s["image"] not in indices for s in shots):
        raise ValueError("Replace or unassign missing reference images before rendering.")
    if (model not in GUIDED_MODELS and options.get("guidance") == "First and last"
            and any(s.get("image") for s in shots) and not all(s.get("image") for s in shots)):
        raise ValueError("Assign a reference to every shot for First and last guidance.")
    if model in GUIDED_MODELS and not state["video"]["motion"]:
        raise ValueError("Enable Motion on the reference video before planning video-to-video.")
    saved_guide = (run or {}).get("source_guidance", {})
    guidance = {**(saved_guide or planning["motion"].get(model, {})), "cut_mode": NO_CUTS}
    if saved_guide.get("prepared_guide"):
        # The checkpoint's motion.mp4 already contains the processed pixels.
        guidance["prepared_video"] = pipe.get("reference_video")
    policy = state["audio"]["fit"]
    # A trimmed recording can end inside the last output frame. Only pad the
    # fraction required by that model clock, after validating the edit length.
    clock_policy = "pad" if policy == "trim" else policy
    tracks = {name: fit_audio(pipe.get(name), Fraction(count, fps), clock_policy)
              for name in ("conditioning_audio", "soundtrack")}
    options.update(duration_source=DURATIONS[3], seconds=count / fps, image_assignment=state.get("image_assignment", IN_ORDER),
                   global_prompt=state["direction"], scene_prompts=pipe["scene_prompts"],
                   cut_times=pipe["cut_times"], images=pipe["images"] if any(s.get("image") for s in shots) else [],
                   reference_video=pipe.get("reference_video") if model in GUIDED_MODELS else None,
                   source_guidance=guidance, transitions=transitions(state), editable=(state, indices), **tracks)
    timeline = plan_timeline(**options)
    if saved_guide and is_guided(timeline.plan):
        restored = dict(timeline.plan["settings"])
        for key in ("prepared_guide", "prompt_template", "creator_outlines"):
            if key in saved_guide:
                restored[key] = saved_guide[key]
        timeline = replace(timeline, plan={**timeline.plan, "settings": restored})
    timeline = timeline.reviewed(timeline.generation_prompts(sound_description=state["sound"]))
    plan = timeline.plan
    metadata = plan.source_metadata if isinstance(plan, H3ClipPlan) else plan["source_metadata"]
    snapshot = deepcopy(state)
    if run := snapshot.pop("run", None):
        snapshot["parent_revision"] = run["revision"]
        snapshot["restart"] = run["restart"]
    snapshot["canvas"] = [pipe["width"], pipe["height"]]
    snapshot["controls"] = settings
    snapshot["parts"] = part_map(shots, plan)
    snapshot["fps"] = fps
    snapshot["picture_ids"] = (list(indices) if model not in MODELS[1:3] else
                               [pipe["picture_ids"][scene.image] for scene in timeline.scenes])
    metadata = {**metadata, "creator": snapshot}
    plan = replace(plan, source_metadata=metadata) if isinstance(plan, H3ClipPlan) else {**plan, "source_metadata": metadata}
    return replace(timeline, plan=plan)
