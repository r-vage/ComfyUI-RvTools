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
from .creator_preprocessing import preprocessing_settings
from .creator_settings import planning_settings
from .video_scene_transitions import transition_settings

ROLES = ("timing_audio", "conditioning_audio", "soundtrack", "activity_audio")
VIDEO_DESCRIPTION = "builtin.scene-description-t2v"
MOTIONS = {"auto": "Continue within source", "new": "Cut", "continue": "Continue shot"}
DEFAULT_EFFECT = {"picture": "cut", "seconds": 0.5, "motion": "auto", "influence": 0}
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


def seconds(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 86400:
        raise ValueError("Timeline times must be finite seconds from zero to 24 hours.")
    # Recover exact frame periods and distributed thirds after a browser JSON round trip.
    return Fraction(str(value)).limit_denominator(10**9)


def parse_state(raw):
    if isinstance(raw, str):
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError("Timeline configuration exceeds 4 MiB.")
        raw = json.loads(raw)
    if not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] != 1:
        raise ValueError("Expected editable timeline version 1.")
    state = deepcopy({**DEFAULTS, **raw})
    if state.get("image_fit", "legacy") not in ("legacy", "crop", "fit"):
        raise ValueError("Choose a supported reference fit in Generation.")
    if type(state.get("remove_opening_flash", True)) is not bool or type(state.get("guide_opening", False)) is not bool:
        raise ValueError("Opening guidance and flash removal must be on or off.")
    if state.get("image_assignment", IN_ORDER) not in IMAGE_ASSIGNMENTS:
        raise ValueError("Choose a supported image assignment in Sources.")
    if state.get("writer_mode", "loader") not in ("creator", "loader") or type(state.get("writer_keep_loaded", True)) is not bool:
        raise ValueError("Choose where to run Smart LM in Setup.")
    if "preprocess" in state:
        state["preprocess"] = preprocessing_settings(state["preprocess"])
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
    state["planning"] = planning_settings(state.get("planning", {}))
    for key in ("audio", "video", "detection", "transition"):
        if not isinstance(state[key], dict):
            raise ValueError(f"Invalid {key} settings.")
        state[key] = {**DEFAULTS[key], **state[key]}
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
    for key, low, high in (("width", 16, 8192), ("height", 16, 8192), ("count", 1, 4096)):
        if type(state[key]) is not int or not low <= state[key] <= high:
            raise ValueError(f"Invalid {key}.")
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


def detect(video, state, total):
    from ..scene.scene_analysis import _sampling_plan, detect_scenes
    from .video_stream import video_frame_source

    d = state["detection"]
    manual = set()
    if d["mode"] != "automatic":
        manual.update(cut_list(d["manual"]))
        manual.update(t for t, s in zip(edges(state["shots"])[1:], state["shots"][1:]) if s["origin"] == "manual")
    if any(t >= total for t in manual):
        raise ValueError("Manual cuts must fall inside the timeline.")
    result = dict.fromkeys(manual, "manual")
    if d["mode"] == "manual":
        return result
    if state.get("run", {}).get("source_guidance", {}).get("prepared_guide"):
        # Manual edits and saved-guide playback can work without the upload.
        from .creator_media import original_uploads

        _, video = original_uploads(state)
    if video is None:
        raise ValueError("Add a reference video or select manual cuts.")
    length = video_frame_source(video).timing.duration
    plan = detect_scenes(video, threshold=d["threshold"], min_scene_frames=d["minimum"], detect_gradual=d["gradual"],
                         manual_cut_times=",".join(str(t * length / total) for t in sorted(manual)), include_detected_cuts=True)
    plan = _sampling_plan(plan, d["limit"], state.get("image_assignment") == PER_SOURCE)
    marked = plan.metadata["detector"].get("manual_cut_frames", ())
    for item in plan.scenes[1:]:
        when = Fraction(item["start_time"]) * total / length
        if item["start_frame"] not in marked:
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
            joins = [start * total / timing.duration for _, start, _ in spans[1:]]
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
    for row in state["media"]:
        if row["kind"] == "image" and row["id"] not in retained and row.get("binding"):
            state["removed"].append(row["binding"])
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


def build_shots(state, pipe, previous_images, video, video_duration, audio_duration, action,
                activity_audio=None, *, updating_images=False):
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
    supplied = pipe.get("cut_times", "")
    source_cuts = cut_list(supplied)
    count = len(prompts) or max(state["count"], len(images), len(source_cuts) + 1)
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
    if action == "retime" and old:
        if not clock:
            raise ValueError("Choose From audio or From video with a timing track, or supply a storyboard duration.")
        scale = clock / edges(old)[-1]
        for row in old:
            row["duration"] = float(seconds(row["duration"]) * scale)
        state["detection"]["manual"] = ""
        state["automatic"] = False
        return
    if old and action == "build":
        # Detect scenes owns the manual cut list once a timeline has been edited.
        keep_timing = not state["automatic"] and (updating_images or (not source_cuts and state["count"] <= len(old)))
        clear_stills = (updating_images and state["count"] == 1 and not (
            state["media"] or prompts or clock or source_cuts or state["detection"]["manual"].strip()))
        # A shorter list can remove its own unchanged prompts, but keep user edits and locks.
        protected = any(
            s.get("locked") or s.get("draft") is not None or s.get("transition")
            or s.get("manual_image") or s.get("analysis_key")
            or (s["prompt"] and (not prompts or s["prompt"] != s.get("original")))
            for s in (old if clear_stills else old[count:])
        )
        if (keep_timing or protected) and len(prompts) <= len(old):
            for row, prompt in zip(old, prompts):
                _update_prompt(row, prompt)
            _assign_references(state, images, video)
            return
        if clear_stills:
            # Removing the last still from an image-only sequence leaves an empty editor.
            state["shots"] = []
            state.pop("parts", None)
            return
        if not state["automatic"] and not source_cuts:
            count = max(count, len(old))
    total = clock or seconds(state["duration"]) * count
    if old and (action == "detect" or not clock and action == "build" and not state["automatic"]):
        total = edges(old)[-1]
    if not 0 < total <= 86400:
        raise ValueError("The edit must be longer than zero and at most 24 hours.")
    if source_cuts and source_cuts[-1] >= total:
        raise ValueError("The last supplied cut must precede the end of the storyboard.")
    manual = getattr(supplied, "manual", set(source_cuts))
    cuts = {t: "manual" if t in manual else "detected" for t in source_cuts}
    if action == "detect" or (video is not None and state["mode"] == "video" and state["video"]["cuts"]
                              and not source_cuts and not prompts):
        cuts = detect(video, state, total)
    elif not cuts and state["detection"]["manual"].strip():
        cuts = dict.fromkeys(cut_list(state["detection"]["manual"]), "manual")
    if not cuts and action != "detect" and not (state["mode"] == "video" and video is not None and state["video"]["cuts"] and not prompts):
        cuts = dict.fromkeys(distribute(count, total, activity_audio, state["audio"]), "distributed")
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
