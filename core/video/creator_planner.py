"""Adapter from an edited clock to the existing model-specific planning engines."""
from bisect import bisect_left
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from itertools import pairwise
import math

from ..scene.scene_images import IN_ORDER, source_spans
from . import ltx_timeline as ltx
from . import studio_clips, wan_native as wan
from .creator_media import fit_frame_clock
from .creator_preprocessing import motion_upload
from .creator_settings import CONTROLS
from .creator_state import edges, end_frame, footage_duration, h3_pair, transitions
from .minimax_h3_clips import H3ClipPlan
from .motion_timing import matches_rgb
from .video_resume import plan_ranges
from .video_source_guidance import GUIDED_MODELS, H3_VIDEO, MOTION_OUTLINES, NO_CUTS, SCAIL, VACE, is_guided
from .video_stream import video_frame_source
from .video_timeline import DURATIONS, MODELS, NATIVE_MODES, SHOT_MODES, Scene, plan_timeline, timeline_fps


def project(shots, fps):
    times = edges(shots)
    frames = [round(t * fps) for t in times]
    frames[-1] = end_frame(times[-1], fps)
    if any(a >= b for a, b in pairwise(frames)):
        raise ValueError(f"Every shot must cover at least one frame at {fps} FPS. Move or merge the adjacent cuts.")
    return frames


def playback_duration(state, duration, count, fps):
    """Keep normal-speed timestamps through the final partial output frame."""
    length = footage_duration(state, duration)
    planning = state.get("planning", {})
    motion = planning.get("motion", {}).get(planning.get("model"), {})
    if "match_fps" in motion and end_frame(length, fps) == count:
        return Fraction(count, fps)
    return length


def _motion_clock(state, motion, video, timing, count, fps):
    """Project joins through the same sampling stages as the motion guide."""
    starts = [start for _, start, _ in source_spans(video, timing.duration, timing=timing)[1:]]
    upload, supplied = motion_upload(state, motion["guide"])
    if upload is not None:
        timing = upload
        if starts:
            times = timing.timestamps
            starts = [times[i] for start in starts if (i := bisect_left(times, start)) < len(times)]
    duration = timing.duration
    if motion.get("match_fps") and matches_rgb(motion["guide"], prepared=supplied):
        # RGB is sampled onto the model clock before retiming or extracting
        # controls. The first incoming frame can be just after the source cut.
        duration = Fraction(math.ceil(duration * fps), fps)
        starts = [Fraction(math.ceil(start * fps), fps) for start in starts]
    # Trim on the sampled clock, but never require footage beyond the
    # original partial interval when validating the prepared video.
    length = min(timing.duration, footage_duration(state, duration))
    step = playback_duration(state, duration, count, fps) / count
    cuts = sorted({math.ceil(start / step) for start in starts if start < length})
    return length, step, [cut for cut in cuts if cut < count]


def creator_clock(editable, fps, video, *, guidance=None):
    state, indices = editable
    shots = state["shots"]
    frames = project(shots, fps)
    scenes = []
    for row, (start, end) in zip(shots, pairwise(frames), strict=True):
        text = "\n\n".join(s for s in (state["direction"], row["prompt"]) if s.strip())
        scenes.append(Scene(0, indices.get(row.get("image")), start, end, text, row["prompt"], row["origin"] == "manual"))
    timing = video_frame_source(video).timing if video is not None else None
    cuts = []
    planning = state.get("planning", {})
    family = planning.get("model")
    motion = guidance or planning.get("motion", {}).get(family, {})
    if timing and (family == H3_VIDEO or "match_fps" in motion):
        length, step, cuts = _motion_clock(state, motion, video, timing, frames[-1], fps)
    else:
        length = footage_duration(state, timing.duration) if timing else edges(shots)[-1]
        step = length / frames[-1]
    source = {"id": "creator", "start": 0, "end": frames[-1], "source_start": "0", "source_end": str(length),
              "joined_start": "0", "source_seconds_per_frame": str(step)}
    if cuts:
        source["clip_starts"] = cuts
    return tuple(scenes), [source]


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


def integrated_plan(pipe, *, studio=False):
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
    if studio and model in (*NATIVE_MODES, MODELS[1]) and options["guidance"] != "First and last":
        options["h3_anti_drift"] = (run["controls"] if run else planning).get("h3_anti_drift", False)
    if model == MODELS[2]:
        options["wan_overlap_in_warmup"] = run.get("wan_overlap_in_warmup", False) if run else studio
    # Studio trims the edit at build time. Never discard an additional technical continuation.
    options["skip_tail_frames"] = 0
    settings = {k: v for k, v in options.items() if k in (
        "guidance", "shot_mode", "max_group_seconds", "h3_capacity", "wan_context", "wan_overlap",
        "opening_warmup", "warmup", "writer_mode", "h3_anti_drift"
    )}
    fps = timeline_fps(model)
    shots = state["shots"]
    count = project(shots, fps)[-1]
    indices = {key: i for i, key in enumerate(pipe["picture_ids"])}
    text_only = model in studio_clips.FPS and planning[studio_clips.mode_key(model)] == ltx.TEXT
    if not text_only and any(s.get("image") and s["image"] not in indices for s in shots):
        raise ValueError("Replace or unassign missing reference images before rendering.")
    if (model not in studio_clips.FPS and model not in GUIDED_MODELS and options.get("guidance") == "First and last"
            and any(s.get("image") for s in shots) and not all(s.get("image") for s in shots)):
        raise ValueError("Assign a reference to every shot for First and last guidance.")
    if studio and shots[-1].get("image") and h3_pair(state, model, options.get("guidance")):
        ends = list(studio_clips.last_references(shots, model, indices, state["media"]))
        if any(key not in indices for key in ends):
            raise ValueError("Replace the missing H3 last frame or choose Next reference.")
        options["final_reference"] = indices[ends[-1]]
        if any(row.get("h3_end") for row in shots[:-1]) or any(m.get("end_for") for m in state["media"]):
            options["shot_mode"] = SHOT_MODES[0]
            options["bridge_references"] = [indices[key] for key in ends[:-1]]
    if model in GUIDED_MODELS and not state["video"]["motion"]:
        raise ValueError("Enable Motion on the reference video before planning video-to-video.")
    saved_guide = (run or {}).get("source_guidance", {})
    guidance = {**(saved_guide or planning["motion"].get(model, {})), "cut_mode": NO_CUTS}
    if saved_guide.get("prepared_guide"):
        # The checkpoint's motion.mp4 already contains the processed pixels.
        guidance["prepared_video"] = pipe.get("reference_video")
    tracks = {name: fit_frame_clock(pipe.get(name), count, fps)
              for name in ("conditioning_audio", "soundtrack")}
    options.update(duration_source=DURATIONS[3], seconds=count / fps, image_assignment=state.get("image_assignment", IN_ORDER),
                   global_prompt=state["direction"], scene_prompts=pipe["scene_prompts"],
                   cut_times=pipe["cut_times"], images=pipe["images"] if any(s.get("image") for s in shots) else [],
                   reference_video=pipe.get("reference_video") if model in GUIDED_MODELS else None,
                   source_guidance=guidance, transitions=transitions(state), editable=(state, indices), **tracks)
    if model in studio_clips.FPS:
        settings.update(wan.controls(planning) if model in wan.FPS else ltx.controls(planning))
        scenes, sources = creator_clock((state, indices), fps, None)
        timeline = studio_clips.timeline(state, scenes, sources, indices, pipe["images"], tracks["soundtrack"],
                                         options["transitions"])
    else:
        timeline = plan_timeline(**options)
    if model in (VACE, SCAIL):
        mode = timeline.plan["settings"].get("reference_mode")
        if mode != "Reference only" and any(s.get("image") not in indices for s in shots):
            raise ValueError(f"Assign a starting image to every shot for {model}.")
        if model == VACE and mode.startswith("First and last"):
            ends = list(studio_clips.last_references(shots, model, indices, state["media"]))
            if len(indices) < 2 or any(key not in indices for key in ends):
                raise ValueError("Add a last picture for VACE or use First frame.")
            if any(s.end - s.start < 2 for s in timeline.scenes):
                raise ValueError("VACE needs at least two visible frames to guide both ends of a shot.")
            slots = [indices[key] for key in ends]
            timeline.plan["source_metadata"]["scene_end_images"] = slots
            for part in timeline.plan["clips"]:
                part["end_index"] = slots[part["part"]]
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
    if "final_reference" in options:
        snapshot["shots"][-1].setdefault("h3_end", "")
        if model == MODELS[1] and plan.get("closing_image_index") == len(timeline.scenes):
            snapshot["picture_ids"].append(pipe["picture_ids"][options["final_reference"]])
        if model == MODELS[1]:
            for slot, picture in zip(plan.get("bridge_images", ()), options.get("bridge_references", ())):
                if slot == len(snapshot["picture_ids"]):
                    snapshot["picture_ids"].append(pipe["picture_ids"][picture])
    metadata = {**metadata, "creator": snapshot}
    if model == MODELS[1] and state.get("guide_opening") and settings["guidance"] == "First frame":
        # Older checkpoints computed a gentle cue on part one only. Keep their
        # prompt history exact when they are reopened or resumed.
        metadata["picture_warmup_cuts"] = True
    plan = replace(plan, source_metadata=metadata) if isinstance(plan, H3ClipPlan) else {**plan, "source_metadata": metadata}
    return replace(timeline, plan=plan)
