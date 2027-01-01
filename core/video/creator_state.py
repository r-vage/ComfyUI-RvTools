"""Portable editor document. Seconds belong to the edit, frames to a model planner."""
from bisect import bisect_right
from copy import deepcopy
from fractions import Fraction
from itertools import accumulate, pairwise
import json
import math
from uuid import uuid4

from ..image.resolution_sizing import VIDEO_SIZING
from ..llm.settings_controls import LM_LIMITS
from ..scene.scene_images import IMAGE_ASSIGNMENTS, IN_ORDER, PER_SOURCE, scene_image_indices, source_spans
from . import ltx_timeline as ltx
from . import studio_clips
from .creator_preprocessing import matched_video, preprocessing_settings
from .creator_settings import H3_FAMILIES, STUDIO_H3_SECONDS, planning_settings
from .prepared_media import validate_slots
from .video_scene_transitions import transition_settings
from .video_source_guidance import GUIDED_FPS, VACE, guided_capacity
from .video_timeline import MODELS, NATIVE_MODES, timeline_fps

ROLES = ("timing_audio", "conditioning_audio", "soundtrack", "activity_audio")
VIDEO_DESCRIPTION = "builtin.scene-description-t2v"
MOTIONS = {"auto": "Continue within source", "new": "Cut", "continue": "Continue shot"}
DEFAULT_EFFECT = {"picture": "cut", "seconds": 0.5, "motion": "auto", "influence": 0}
AUTO_SHOTS = -1
DEFAULTS = {
    "version": 1, "mode": "manual", "stop": True, "media": [], "shots": [], "removed": [],
    "direction": "", "sound": "", "brief": "", "draft_task": "auto", "duration": 5, "count": 1, "automatic": True,
    "resolution": "inherit", "aspect": "inherit", "width": 832, "height": 480,
    "video": {"duration": True, "cuts": True, "describe": True, "audio": True, "motion": False},
    "detection": {"mode": "combined", "threshold": 2.5, "gradual": True, "minimum": 3,
                  "limit": -1, "samples": 8, "sample_fps": 4, "manual": ""},
    "audio": {"master": "auto", "fit": "pad", "switch": "Even spacing", "search": 1.5, **dict.fromkeys(ROLES, "inherit")},
    "transition": DEFAULT_EFFECT,
}
STUDIO_DEFAULTS = {**DEFAULTS, "transition": {**DEFAULT_EFFECT, "motion": "new"}}


def seconds(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 86400:
        raise ValueError("Timeline times must be finite seconds from zero to 24 hours.")
    # Recover exact frame periods and distributed thirds after a browser JSON round trip.
    return Fraction(str(value)).limit_denominator(10**9)


def studio_shot_seconds(model):
    return STUDIO_H3_SECONDS if model in H3_FAMILIES else DEFAULTS["duration"]


def h3_pair(state, model, guidance):
    return (model in (*NATIVE_MODES, MODELS[1]) and guidance == "First and last"
            and state.get("image_assignment") != PER_SOURCE)


def parse_state(raw, *, studio=False):
    if isinstance(raw, str):
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError("Timeline configuration exceeds 4 MiB.")
        raw = json.loads(raw)
    if not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] != 1:
        raise ValueError("Expected editable timeline version 1.")
    defaults = STUDIO_DEFAULTS if studio else DEFAULTS
    state = deepcopy({**defaults, **raw})
    if state.get("image_fit", "legacy") not in ("legacy", "crop", "fit"):
        raise ValueError("Choose a supported reference fit in Generation.")
    if type(state.get("remove_opening_flash", True)) is not bool or type(state.get("guide_opening", False)) is not bool:
        raise ValueError("Opening guidance and flash removal must be on or off.")
    if state.get("image_assignment", IN_ORDER) not in IMAGE_ASSIGNMENTS:
        raise ValueError("Choose a supported image assignment in Sources.")
    if state.get("writer_mode", "loader") not in ("creator", "loader") or type(state.get("writer_keep_loaded", True)) is not bool:
        raise ValueError("Choose where to run Smart LM in Setup.")
    if "prepared" in state:
        validate_slots(state["prepared"])
    if "preprocess" in state or state.get("prepared"):
        enabled = {"remove_background": "foreground" in state.get("prepared", {}),
                   "prepare_guide": "guide" in state.get("prepared", {})}
        options = state.get("preprocess", {})
        state["preprocess"] = preprocessing_settings({**enabled, **options} if isinstance(options, dict) else options)
    for role in ("draft", "analysis"):
        task = state.get(f"{role}_task", "auto")
        if not isinstance(task, str) or not task.strip() or len(task) > 1024:
            raise ValueError(f"Choose a Smart LM task for {role}.")
        settings = state.get(f"{role}_lm", {})
        if not isinstance(settings, dict) or settings.keys() - {"model", "quantization", *LM_LIMITS}:
            raise ValueError(f"Invalid Smart LM settings for {role}.")
        for key, value in settings.items():
            if key in LM_LIMITS:
                limits = LM_LIMITS[key]
                if type(value) is not int or not limits["min"] <= value <= limits["max"]:
                    raise ValueError(f"Invalid {key} for Smart LM {role}.")
            elif not isinstance(value, str) or not value.strip() or len(value) > 2048:
                raise ValueError(f"Invalid {key} for Smart LM {role}.")
    # Older editor documents can omit the embedded planning section.
    state["planning"] = planning_settings(state.get("planning", {}), studio=studio)
    if studio and "duration" not in raw:
        state["duration"] = studio_shot_seconds(state["planning"]["model"])
    if studio and "count" not in raw:
        state["count"] = AUTO_SHOTS
    if studio:
        state.setdefault("skip_tail_frames", 0)
    for key in ("audio", "video", "detection", "transition"):
        if not isinstance(state[key], dict):
            raise ValueError(f"Invalid {key} settings.")
        state[key] = {**defaults[key], **state[key]}
    if state["mode"] not in ("manual", "video", "audio", "story") or type(state["stop"]) is not bool:
        raise ValueError("Choose a timeline mode and review policy.")
    if not all(isinstance(state[k], str) for k in ("brief", "direction", "sound")) or not isinstance(state["removed"], list):
        raise ValueError("Invalid timeline text or source exclusions.")
    if (state["audio"]["switch"] not in ("Even spacing", "Activity resumes", "Silence starts")
            or not 0 <= state["audio"]["search"] <= 30):
        raise ValueError("Select even spacing or a quiet-gap search up to 30 seconds.")
    for key in ("resolution", "aspect"):
        if state[key] not in ("inherit", "auto", "custom", *VIDEO_SIZING[key + "s"]):
            raise ValueError(f"Invalid canvas {key}.")
    for key, limit in (("shots", 4096), ("media", 512), ("pending_images", 512)):
        rows = state.get(key, [])
        if not isinstance(rows, list) or len(rows) > limit:
            raise ValueError(f"Use at most {limit} {key}.")
        ids = set()
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not 0 < len(row["id"]) <= 128 or row["id"] in ids:
                raise ValueError(f"Every entry in {key} requires a distinct ID.")
            ids.add(row["id"])
            if key == "pending_images":
                if row.get("kind") != "image":
                    raise ValueError("Only pictures can be staged in the image row.")
            elif key == "media":
                if row.get("kind") not in ("image", "video", "audio"):
                    raise ValueError("Unknown source type.")
                for field in ("start", "end"):
                    seconds(row.get(field, 0))
            elif not seconds(row.get("duration")) or not isinstance(row.get("prompt"), str):
                raise ValueError("Each shot needs a positive duration and a text prompt.")
        if key in ("media", "pending_images"):
            parents = {m["id"] for m in rows if m["kind"] == "image" and "end_for" not in m}
            for item in rows:
                if "end_for" in item:
                    parent = item["end_for"]
                    if item["kind"] != "image" or not isinstance(parent, str) or parent not in parents:
                        raise ValueError("Each last image needs its own starting image.")
                    parents.remove(parent)
                    item["shot_only"] = True
    for key in ("width", "height"):
        if type(state[key]) is not int or not 16 <= state[key] <= 8192:
            raise ValueError(f"Invalid {key}.")
    # Studio runs also pass through the shared Creator parser when reopened.
    if type(state["count"]) is not int or not (state["count"] == AUTO_SHOTS or 1 <= state["count"] <= 4096):
        raise ValueError("Set Target shots to -1 for automatic or a whole number from 1 to 4096.")
    skip = state.get("skip_tail_frames", 0)
    if type(skip) is not int or not 0 <= skip <= 4096:
        raise ValueError("Set Skip tail frames to a whole number from 0 to 4096.")
    if "tail_trim" in state:
        trim = state["tail_trim"]
        if (not isinstance(trim, dict) or any(type(trim.get(k)) is not int for k in ("frames", "fps", "total"))
                or not 1 <= trim["frames"] <= 4096 or not 1 <= trim["fps"] <= 120
                or not trim["frames"] < trim["total"] <= 86400 * trim["fps"]):
            raise ValueError("Invalid saved timeline trim.")
    if not seconds(state["duration"]) or state["audio"]["fit"] not in ("pad", "trim", "repeat"):
        raise ValueError("Choose a shot length and an audio fit policy.")
    d = state["detection"]
    if (d["mode"] not in ("manual", "automatic", "combined") or type(d["samples"]) is not int
            or type(d["limit"]) is not int or d["limit"] < -1 or type(d["minimum"]) is not int
            or d["minimum"] < 1 or not 0 < d["threshold"] <= 86400
            or not 2 <= d["samples"] <= 64 or not 0 < d["sample_fps"] <= 120):
        raise ValueError("Invalid detection mode or frame budget.")
    return state


def shot(duration, prompt="", image=None, origin="manual"):
    return {"id": uuid4().hex, "duration": float(duration), "image": image, "origin": origin,
            "prompt": prompt, "original": prompt, "locked": False}


def edges(shots):
    return list(accumulate((seconds(s["duration"]) for s in shots), initial=Fraction()))


def end_frame(total, fps):
    # Avoid an extra frame when decimal seconds represent an exact frame boundary.
    return math.ceil(total * fps - Fraction(1, 10**8))


def tail_duration(state):
    trim = state.get("tail_trim")
    return Fraction(trim["frames"], trim["fps"]) if trim else Fraction()


def footage_duration(state, duration):
    """Keep the original sampling rate when the edit ends early."""
    trim = state.get("tail_trim")
    if not trim:
        return duration
    kept = trim["total"] - trim["frames"]
    if any(m.get("binding") == "saved-motion" for m in state["media"]):
        # Checkpoint motion already runs at the output rate and may already end here.
        return min(duration, Fraction(kept, trim["fps"]))
    return duration * Fraction(kept, trim["total"])


def _trim_end(state, total):
    """Apply the pending setting once, before splitting. Analysis and rendering use the saved range."""
    skip = state.get("skip_tail_frames", 0)
    if not skip:
        state.pop("tail_trim", None)
        return total
    fps = timeline_fps(state["planning"]["model"])
    frames = end_frame(total, fps)
    if skip >= frames:
        raise ValueError(f"Skip tail frames must leave at least one of the {frames} frames at {fps} fps.")
    state["tail_trim"] = {"frames": skip, "fps": fps, "total": frames}
    return total - Fraction(skip, fps)


def cut_list(text):
    if not text or not text.strip():
        return []
    try:
        values = [Fraction(item.strip()) for item in text.split(",")]
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError("Enter comma-separated cut times in seconds.") from exc
    if values != sorted(set(values)) or not 0 < values[0] or values[-1] >= 86400:
        raise ValueError("Cut times must increase and fall inside the edit.")
    return values


def detect(video, state, total, manual_times):
    from ..scene.scene_analysis import _sampling_plan, detect_scenes
    from .video_stream import video_frame_source

    d = state["detection"]
    manual = set(manual_times)
    if d["mode"] != "automatic":
        manual.update(t for t, s in zip(edges(state["shots"])[1:], state["shots"][1:]) if s["origin"] == "manual")
    if any(t >= total + tail_duration(state) for t in manual):
        raise ValueError("Manual cuts must fall inside the timeline.")
    manual = {t for t in manual if t < total}
    result = dict.fromkeys(manual, "manual")
    if d["mode"] == "manual":
        return result
    if state.get("run", {}).get("source_guidance", {}).get("prepared_guide"):
        # Manual edits and saved-guide playback can work without the upload.
        from .creator_media import original_uploads

        originals, video = original_uploads(state)
        state = {**state, "media": originals}
    if video is None:
        raise ValueError("Add a reference video or select manual cuts.")
    original = video
    video = matched_video(state, video)
    length = footage_duration(state, video_frame_source(video).timing.duration)
    if video is not original:
        # A partial final frame must not shift earlier cuts in a normal-speed edit.
        fps = timeline_fps(state["planning"]["model"])
        if end_frame(length, fps) == end_frame(total, fps):
            length = total
    plan = detect_scenes(video, threshold=d["threshold"], min_scene_frames=d["minimum"], detect_gradual=d["gradual"],
                         manual_cut_times=",".join(str(t * length / total) for t in sorted(manual)), include_detected_cuts=True)
    plan = _sampling_plan(plan, d["limit"], state.get("image_assignment") == PER_SOURCE)
    marked = plan.metadata["detector"].get("manual_cut_frames", ())
    for item in plan.scenes[1:]:
        when = Fraction(item["start_time"]) * total / length
        if when < total and item["start_frame"] not in marked:
            result.setdefault(when, "detected")
    return result


def distribute(count, total, audio, settings):
    """Keep automatic timing editable. Align to the activity track before planning."""
    starts = [total * i / count for i in range(count + 1)]
    if count < 2 or audio is None or settings["switch"] == "Even spacing" or not settings["search"]:
        return starts[1:-1]
    from ..audio.audio_timeline import ENCODED_ACTIVITY_FPS, align_activity_gap, waveform_audio_activity

    activity = waveform_audio_activity(audio)
    rate = int(ENCODED_ACTIVITY_FPS)
    edge = "activity_resume" if settings["switch"] == "Activity resumes" else "silence_start"
    window = settings["search"]
    for i in range(1, count):
        center = round(starts[i] * rate)
        frame, _ = align_activity_gap(
            activity, center, rate, edge, window + .5, .5, .2,
            minimum_frame=max(math.floor(starts[i - 1] * rate) + 1, math.ceil(center - window * rate)),
            maximum_frame=min(math.ceil(starts[i + 1] * rate) - 1, math.floor(center + window * rate)),
        )
        if frame is not None:
            starts[i] = Fraction(frame, rate)
    return starts[1:-1]


def assignment_images(state):
    """Keep missing slots in sequence. Only explicit removal may shift later images."""
    return [m["id"] for m in state["media"] if m["kind"] == "image" and not m.get("shot_only")]


def image_slots(state, images, video, boundaries=None):
    """Choose one picture per editorial shot, before any render-capacity splits."""
    rows = state["shots"]
    boundaries = boundaries or edges(rows)
    manual = (i > 0 and row.get("origin") == "manual" for i, row in enumerate(rows))
    starts, total = boundaries[:-1], boundaries[-1]
    mode = state.get("image_assignment", IN_ORDER)
    sources = ()
    if mode == PER_SOURCE and images:
        if video is not None:
            from .video_stream import video_frame_source

            timing = video_frame_source(video).timing
            spans = source_spans(video, timing.duration, timing=timing)
            duration = footage_duration(state, timing.duration)
            joins = [start * total / duration for _, start, _ in spans[1:]]
            sources = (bisect_right(joins, t) for t in starts)
        else:
            # With stills alone each image owns an equal span of the edit.
            sources = (t * len(images) // total for t in starts)
    indices = scene_image_indices(starts, total, len(images), mode, sources, manual)
    return [images[i] if i is not None else None for i in indices]


def apply_image_sources(state):
    """Commit a Sources edit without moving the audio and video rows relative to each other."""
    pending = state.pop("pending_images")
    retained = {row["id"] for row in pending}
    removed = set()
    for row in state["media"]:
        if row["kind"] == "image" and row["id"] not in retained:
            removed.add(row["id"])
            if row.get("binding"):
                state["removed"].append(row["binding"])
    # A closing picture can also be another shot's explicit destination.
    # Only a deliberate library removal should reset that override.
    if removed:
        for shot in state["shots"]:
            for key in ("h3_end", "ltx_end", "wan_end", "vace_end"):
                if shot.get(key) in removed:
                    del shot[key]
    replacements = iter(pending)
    media = [next(replacements, None) if row["kind"] == "image" else row for row in state["media"]]
    state["media"] = [row for row in media if row is not None] + list(replacements)


def _assign_references(state, images, video, *, replace_manual=False, boundaries=None, keep=()):
    rows = state["shots"]
    slots = image_slots(state, images, video, boundaries)
    available = {m["id"] for m in state["media"] if m["kind"] == "image"}
    for row, image in zip(rows, slots, strict=True):
        if row.get("image") is not None and row["image"] not in available:
            row["image"] = None
            row["manual_image"] = False
        if row["id"] in keep or row.get("locked") or (row.get("manual_image") and not replace_manual):
            continue
        row["manual_image"] = False
        row["image"] = image
    state.pop("parts", None)


def _update_prompt(row, prompt):
    # Analysis stores its own restore text. Only refresh untouched input text or an empty shot.
    unchanged = row["prompt"] == row.get("original") and not row.get("analysis_key")
    if not row.get("locked") and (not row["prompt"] or unchanged):
        row.update(prompt=prompt, original=prompt)


def _clip_capacity(planning):
    """Return the render clock and visible frame budget for Wan and LTX clips."""
    model = planning["model"]
    if model in studio_clips.FPS:
        fps = studio_clips.FPS[model]
        return fps, studio_clips.part_seconds(planning) * fps
    if model in GUIDED_FPS and model not in H3_FAMILIES:
        return GUIDED_FPS[model], guided_capacity(
            model, planning["motion"][model], planning["h3_capacity"], planning["wan_context"])
    # H3 keeps its own editorial duration. InfiniteTalk extends speech with overlapping windows.
    return None


def _fit_clip_frames(cuts, total, limit, fps, capacity):
    """Keep automatic cuts within both the seconds limit and the projected frame budget."""
    boundary = total
    end = end_frame(total, fps)
    for start in [*sorted(cuts, reverse=True), Fraction()]:
        frame = round(start * fps)
        if end - frame > capacity or boundary - start > limit:
            if cuts.get(start) == "distributed":
                del cuts[start]
                # The last frame rounds up. Work backwards so moving one cut cannot
                # push the preceding shot over the limit or create a tiny final part.
                start = max(boundary - limit, Fraction(end - capacity, fps))
                frame = round(start * fps)
                cuts[start] = "distributed"
            else:
                # The fixed boundary cannot move. Balance the two necessary parts.
                cuts[(start + boundary) / 2] = "distributed"
        boundary, end = start, frame


def _limit_shot_lengths(cuts, total, limit):
    """Keep the original boundaries and balance each long interval without a short tail."""
    for start, end in pairwise([Fraction(), *sorted(cuts), total]):
        count = math.ceil((end - start) / limit)
        if len(cuts) + count > 4096:
            raise ValueError("Increase the shot or part length or trim the footage to stay within 4096 shots.")
        for i in range(1, count):
            cuts[start + (end - start) * i / count] = "distributed"


def build_shots(state, pipe, previous_images, video, video_duration, audio_duration, action,
                activity_audio=None, *, updating_images=False, studio=False, warnings=None):
    old = state["shots"]
    images = assignment_images(state)
    if action == "assign_images":
        if not old or not images:
            raise ValueError("Add images and build the timeline before assigning references.")
        _assign_references(state, images, video, replace_manual=True)
        return
    if old and action not in ("build", "detect", "retime"):
        return
    # Older editors recorded manual edits at timeline level. Compare with the
    # original order before a reorder or a changed connection can mask an override.
    if (action in ("build", "detect") and previous_images and not state["automatic"]
            and any("manual_image" not in row for row in old)):
        expected = image_slots(state, previous_images, video)
        for row, image in zip(old, expected, strict=True):
            row.setdefault("manual_image", row.get("image") != image)
    prompts = pipe.get("scene_prompts") or []
    if isinstance(prompts, str):
        prompts = [prompts]
    if state["mode"] == "story" and state.get("storyboard", "").strip():
        prompts = state["storyboard"].splitlines()
        if studio:
            prompts = [line for line in prompts if line.strip()]
    supplied = pipe.get("cut_times", "")
    source_cuts = cut_list(supplied)
    stills = len(images)
    # A dedicated last image never consumes a start slot. Keep the legacy
    # sequence of N pictures and N-1 bridges for libraries without pairs.
    paired_count = stills if any(m.get("end_for") for m in state["media"]) else max(0, stills - 1)
    planning = state.get("planning", {})
    if planning.get("model") in studio_clips.FPS:
        mode = planning[studio_clips.mode_key(planning["model"])]
        if mode == ltx.PAIR:
            stills = paired_count
        elif mode == ltx.TEXT:
            stills = 0
    elif studio and h3_pair(state, planning.get("model"), planning.get("guidance")):
        # The final reference closes the last bridge, just as in native Wan and LTX.
        stills = paired_count
    elif planning.get("model") == VACE and planning["motion"][VACE]["reference_mode"].startswith("First and last"):
        stills = paired_count
    automatic_count = state["count"] == AUTO_SHOTS
    requested = 1 if automatic_count else state["count"]
    story = studio and state["mode"] == "story"
    if story and prompts:
        # Keep the user's target as a fallback for when the list is cleared.
        if requested > len(prompts) and warnings is not None and action in ("build", "detect"):
            warnings.append(f"Target shots is set to {requested}. Using {len(prompts)} from Ordered prompts.")
        requested = len(prompts)
    count = len(prompts) or max(requested, stills, len(source_cuts) + 1)
    if count > 4096 or not all(isinstance(text, str) for text in prompts):
        raise ValueError("Supply at most 4096 text prompts in shot order.")
    clock = None
    automatic_mode = state["mode"] == "manual" and not state.get("explicit_mode")
    if state["mode"] == "audio" or (not video_duration and audio_duration and automatic_mode):
        clock = audio_duration
    elif video_duration and state["video"]["duration"] and (automatic_mode or state["mode"] == "video"):
        clock = video_duration
    if pipe.get("storyboard_duration"):
        clock = seconds(pipe["storyboard_duration"])
    previous_trim = tail_duration(state)
    trimming = studio and action == "build" and (previous_trim > 0 or state.get("skip_tail_frames", 0) > 0)
    if action == "retime" and old:
        if not clock:
            raise ValueError("Choose From audio or From video with a timing track, or supply a storyboard duration.")
        state.pop("tail_trim", None)
        scale = clock / edges(old)[-1]
        if scale != 1:
            state.pop("parts", None)
        for row in old:
            row["duration"] = float(seconds(row["duration"]) * scale)
        state["detection"]["manual"] = ""
        state["automatic"] = False
        return
    from_video = video is not None and state["mode"] == "video"
    # Ordered prompts and explicit shot counts keep their intervals. Rendering still enforces part limits.
    building_video = studio and action == "build" and from_video and state["video"]["duration"] and clock and not prompts
    capacity = _clip_capacity(planning) if building_video else None
    split_footage = building_video and (capacity is not None or planning["model"] in H3_FAMILIES)
    limit = seconds(state["duration"]) if split_footage and automatic_count else None
    if limit and capacity:
        fps, frames = capacity
        limit = min(limit, Fraction(frames, fps))
    if old and action == "build":
        if story and prompts:
            # Timing edits can retain more shots than a shortened ordered list.
            # Only clear inherited text. Keep edits, locks and analysis results.
            for row in old[len(prompts):]:
                if row.get("draft") is None:
                    _update_prompt(row, "")
        # Merging everything marks the edit manual, but leaves no interior cuts to protect.
        # An explicit automatic build can split the full clip again without rerunning detection.
        if (limit and clock > limit and not state["automatic"] and len(old) == 1
                and not (updating_images or source_cuts or state.get("run") or old[0].get("locked"))
                and not state["video"]["cuts"] and not state["detection"]["manual"].strip()
                and math.isclose(old[0]["duration"] + previous_trim, clock)):
            state["automatic"] = True
        # Detect scenes owns the manual cut list once a timeline has been edited.
        keep_timing = not state["automatic"] and (updating_images or (not source_cuts and requested <= len(old)))
        clear_stills = (updating_images and requested == 1 and not (
            state["media"] or prompts or clock or source_cuts or state["detection"]["manual"].strip()))
        # A shorter list can remove its own unchanged prompts, but keep user edits and locks.
        protected = any(
            s.get("locked") or s.get("draft") is not None or s.get("transition")
            or s.get("manual_image") or s.get("analysis_key")
            or (s["prompt"] and (not prompts or s["prompt"] != s.get("original")))
            for s in (old if clear_stills else old[count:])
        )
        if (keep_timing or protected) and len(prompts) <= len(old):
            if trimming:
                # Preserve all earlier cuts and restore the previous tail before applying a new value.
                boundaries = edges(old)
                end = _trim_end(state, boundaries[-1] + previous_trim)
                fps = timeline_fps(planning["model"])
                if end_frame(end, fps) <= round(boundaries[-2] * fps):
                    raise ValueError("Skip tail frames would remove the last shot. Reduce it or merge shots first.")
                old[-1]["duration"] = float(end - boundaries[-2])
            for row, prompt in zip(old, prompts):
                _update_prompt(row, prompt)
            _assign_references(state, images, video)
            return
        if clear_stills:
            # Removing the last still from an image-only sequence leaves an empty editor.
            state["shots"] = []
            state.pop("tail_trim", None)
            state.pop("parts", None)
            return
        if not state["automatic"] and not source_cuts:
            count = max(count, len(old))
    detecting = action == "detect" or (from_video and state["video"]["cuts"] and not source_cuts and not prompts)
    use_manual = state["detection"]["mode"] != "automatic" if detecting else not source_cuts
    manual_times = cut_list(state["detection"]["manual"]) if use_manual else []
    if studio and not (clock or prompts or source_cuts):
        # Without a timing track or ordered text, build one interval per cut
        # plus the final shot. Smart LM can fill the prompts afterwards.
        count = max(count, len(manual_times) + 1)
    total = clock or seconds(state["duration"]) * count
    if old and (action == "detect" or not clock and action == "build" and not state["automatic"]):
        total = edges(old)[-1]
        if trimming:
            total += previous_trim
    if not 0 < total <= 86400:
        raise ValueError("The edit must be longer than zero and at most 24 hours.")
    if trimming:
        total = _trim_end(state, total)
    full_end = total + tail_duration(state)
    if source_cuts and source_cuts[-1] >= full_end:
        raise ValueError("The last supplied cut must precede the end of the storyboard.")
    manual = getattr(supplied, "manual", set(source_cuts))
    cuts = {t: "manual" if t in manual else "detected" for t in source_cuts if t < total}
    if detecting:
        cuts = detect(video, state, total, manual_times)
    elif manual_times:
        if manual_times[-1] >= full_end:
            raise ValueError("Manual cuts must fall inside the timeline.")
        cuts = dict.fromkeys((t for t in manual_times if t < total), "manual")
    if not cuts and not source_cuts and (not detecting or split_footage):
        if detecting:
            # With detection on, extra pictures follow scene changes instead of forcing cuts.
            count = requested
        if limit:
            count = max(count, math.ceil(total / limit))
            if count > 4096:
                raise ValueError("Increase the shot or part length or trim the footage to stay within 4096 shots.")
        # Without a timing track, earlier shots retain their specified length.
        span = total if clock else full_end
        cuts = dict.fromkeys(distribute(count, span, activity_audio, state["audio"]), "distributed")
        if span > total and cuts and max(cuts) >= total:
            raise ValueError("Skip tail frames would remove the last shot. Reduce it or merge shots first.")
    if limit:
        _limit_shot_lengths(cuts, total, limit)
        if capacity:
            _fit_clip_frames(cuts, total, limit, *capacity)
    if len(cuts) >= 4096:
        raise ValueError("Limit the detection rate or trim the source to at most 4096 shots.")
    if len(prompts) > len(cuts) + 1 or any(t >= total for t in cuts):
        raise ValueError("Supply a time interval for each ordered prompt, or clear the cuts to distribute them.")
    starts = edges(old)
    by_time = {round(float(t), 7): item for t, item in zip(starts, old)}
    result = []
    boundaries = [Fraction(), *sorted(cuts), total]
    keep = set()
    for i, (start, end) in enumerate(pairwise(boundaries)):
        previous = by_time.get(round(float(start), 7)) if action == "detect" else old[i] if i < len(old) else None
        prompt = prompts[i] if i < len(prompts) else ""
        row = dict(previous) if previous else shot(end - start, prompt)
        if previous and i < len(prompts) and (action == "build" or not row["prompt"]):
            _update_prompt(row, prompt)
        if action == "detect" and previous and (row.get("image") or not state["automatic"]):
            keep.add(row["id"])
        row.update(duration=float(end - start), origin=cuts.get(start, "start"))
        result.append(row)
    state["shots"] = result
    _assign_references(state, images, video, boundaries=boundaries, keep=keep)
    if action == "detect":
        state["automatic"] = False


def transitions(state):
    result = None
    new_shots = []
    for i, effect in enumerate([state["transition"], *(s.get("transition") for s in state["shots"][:-1])]):
        if effect is None:
            continue
        rule = {**state["transition"], **effect}
        result = transition_settings(i, MOTIONS[rule["motion"]], rule["influence"], rule["picture"], rule["seconds"], result)
        if rule["motion"] == "new":
            new_shots.append(i)
    result["new_shots"] = new_shots
    return result
