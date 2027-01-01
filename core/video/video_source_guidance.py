"""Timeline settings, part lengths and a seekable visual source for video-to-video renders."""
import math
import tempfile
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
import torch

from .minimax_h3_segment_plan import aligned_h3_length, audio_shape, history_length

GUIDED_KIND = "RVTOOLS_GUIDED_VIDEO"
H3_VIDEO, LTX_VIDEO, VACE, SCAIL, WAN_DEPTH = GUIDED_MODELS = (
    "H3 video to video", "LTX Union Control", "WAN VACE", "WAN SCAIL Preview", "Wan 2.2 5B Depth")
MOTION_OUTLINES = "Motion outlines"
H3_REFERENCES = ("Reference footage", MOTION_OUTLINES)
GUIDE_TYPES = ("Automatic", "Reference footage", "Depth", "Pose", "Canny edges", "Prepared control video", MOTION_OUTLINES)
NO_CUTS, AUTO_CUTS, RATE_CUTS, EQUAL_CLIP_CUTS, EQUAL_OVERALL_CUTS = CUT_MODES = (
    "None", "Auto Detection", "Cuts per second", "Equal cuts per clip", "Equal cuts per overall length")
FINAL_SOUNDTRACK, GUIDE_AUDIO, MODEL_AUDIO = AUDIO_MODES = (
    "Final soundtrack", "Guide with conditioning track", "Generate model audio")
AUDIO_MODELS = (H3_VIDEO, LTX_VIDEO)
AUTO_FILE = "(automatic)"
LOADED_LORA = "(already in shared model)"
GUIDED_FPS = {H3_VIDEO: 24, LTX_VIDEO: 25, VACE: 16, SCAIL: 24, WAN_DEPTH: 24}
VACE_REFERENCES = ("Reference only", "First frame", "First frame + reference", "First and last", "First and last + reference")
SCAIL_POSES = ("NLF only", "NLF + face and hands", "Align to reference")
WAN_GUIDES = {
    VACE: {"reference_mode": VACE_REFERENCES[0]},
    SCAIL: {"pose_start": 0., "pose_end": 1., "scail_vision": "Disabled", "scail_pose": SCAIL_POSES[0]},
    WAN_DEPTH: {"depth_model": AUTO_FILE, "depth_stride": 3},
}
GUIDANCE_TYPE = "RVTOOLS_SOURCE_GUIDANCE"


def is_guided(plan):
    return isinstance(plan, dict) and plan.get("kind") == GUIDED_KIND


def wan_guide_options(model, settings):
    values = {k: settings.get(k, v) for k, v in WAN_GUIDES.get(model, {}).items()}
    if model == VACE and values["reference_mode"] not in VACE_REFERENCES:
        raise ValueError("Choose a VACE image reference mode.")
    if model == SCAIL:
        start, end = values["pose_start"], values["pose_end"]
        if type(start) not in (int, float) or type(end) not in (int, float) or not 0 <= start < end <= 1:
            raise ValueError("SCAIL pose start must precede pose end within the range 0–1.")
        if values["scail_pose"] not in SCAIL_POSES:
            raise ValueError("Choose an NLF pose mode for SCAIL.")
        name = values["scail_vision"]
        if name != "Disabled" and (not isinstance(name, str) or not name.endswith(".safetensors")):
            raise ValueError("Choose a CLIP Vision encoder for SCAIL.")
    if model == WAN_DEPTH:
        name = values["depth_model"]
        if name != AUTO_FILE and (not isinstance(name, str) or not name.endswith(".safetensors")):
            raise ValueError("Select the Wan 2.2 5B depth ControlNet.")
        if type(values["depth_stride"]) is not int or not 1 <= values["depth_stride"] <= 8:
            raise ValueError("Use a depth block interval from 1 to 8.")
    return values


def guide_settings(model, settings=None, *, has_target=False):
    settings = settings or {}
    mode = settings.get("guide", GUIDE_TYPES[0])
    if mode == "Automatic":
        mode = {H3_VIDEO: MOTION_OUTLINES if has_target else "Reference footage",
                SCAIL: "Pose", WAN_DEPTH: "Depth"}.get(model, "Canny edges")
    if (mode not in GUIDE_TYPES or (mode in H3_REFERENCES and model != H3_VIDEO)
            or (model == SCAIL and mode not in ("Pose", "Prepared control video"))
            or (model == WAN_DEPTH and mode not in ("Depth", "Prepared control video"))):
        raise ValueError(f"{model} cannot use {mode}. Select Automatic or a compatible source guide.")
    strength = float(settings.get("strength", 1.0))
    seconds = float(settings.get("part_seconds", 5.0))
    if not 0 < strength <= 10 or not 0 < seconds <= 60 or not math.isfinite(seconds):
        raise ValueError("Source guidance needs a strength above zero through 10 and a part duration above zero through 60 seconds.")
    if model == WAN_DEPTH and seconds > 15:
        raise ValueError("Choose at most 15 seconds per Wan 2.2 5B Depth part.")
    # Older saved guidance and API prompts stored detection and its rate in one integer.
    cut_mode = settings.get("cut_mode", NO_CUTS)
    rate = settings.get("number_of_cuts", 1)
    if "cut_mode" not in settings and "cuts_per_second" in settings:
        rate = settings["cuts_per_second"]
        cut_mode = RATE_CUTS if rate else NO_CUTS
    if cut_mode not in CUT_MODES:
        raise ValueError("Choose a supported cut mode for the source video.")
    if type(rate) is int and rate == -1 and cut_mode == RATE_CUTS:
        cut_mode, rate = AUTO_CUTS, 1
    if type(rate) is not int or rate < 0:
        raise ValueError("Number of cuts must be a nonnegative whole number.")
    audio_mode = settings.get("audio_mode", FINAL_SOUNDTRACK)
    if audio_mode not in AUDIO_MODES:
        raise ValueError("Choose an audio mode under Source motion in Creator.")
    if model not in AUDIO_MODELS and audio_mode != FINAL_SOUNDTRACK:
        raise ValueError(f"{model} supports Final soundtrack only. Use H3 video to video or LTX Union Control for audio guidance or generation.")
    return {**wan_guide_options(model, settings),
            **{k: settings[k] for k in ("match_fps", "source_warmup") if k in settings},
            "guide": mode, "strength": strength, "part_seconds": seconds, "cut_mode": cut_mode,
            "number_of_cuts": rate,
            "h3_patch": settings.get("h3_patch", AUTO_FILE), "ltx_lora": settings.get("ltx_lora", AUTO_FILE),
            "audio_mode": audio_mode}


def guided_capacity(model, settings, h3_capacity, wan_context):
    frames = max(1, math.floor(Fraction(str(settings["part_seconds"])) * GUIDED_FPS[model]))
    if model == H3_VIDEO:
        if not 124 <= h3_capacity <= 362 or h3_capacity % 17 != 5:
            raise ValueError("H3 capacity must be 124–362 frames on the 17k+5 grid.")
        return min(frames, h3_capacity)
    if model in (VACE, SCAIL):
        if wan_context < 5 or wan_context % 4 != 1:
            raise ValueError("WAN context must be at least five frames on the 4k+1 grid.")
        return min(frames, wan_context)
    return frames


def guided_render_length(model, keep):
    if model == H3_VIDEO:
        return aligned_h3_length(keep)
    stride = 8 if model == LTX_VIDEO else 4
    return 1 + stride * ((keep + stride - 2) // stride)


def balanced_part_count(length, first_limit, later_limit):
    """Find the fewest evenly spaced parts that fit the opening and subsequent renders."""
    if length <= first_limit:
        return 1
    if first_limit == later_limit:
        return (length + first_limit - 1) // first_limit

    def fits(count):
        first = round(Fraction(length, count))
        # All balanced lengths differ by at most one. After the opening, the
        # longest part therefore equals the ceiling of the remaining average.
        return first <= first_limit and length - first <= (count - 1) * later_limit

    counts = range(2, length + 1)
    return counts[bisect_left(counts, True, key=fits)]


def resets_source_motion(left, right, *, reference_changed):
    """Only automatic splits can continue motion. A local cut overrides that continuity."""
    return (reference_changed or right.get("origin") != "distributed"
            or (left.get("transition") or {}).get("motion") == "new")


def guided_parts(model, scenes, limits, warmups, reset_frames, *, source_warmup=True):
    parts = []
    for index, scene in enumerate(scenes):
        start = scene.start
        while start < scene.end:
            later = bool(parts)
            crop = warmups[later]
            keep = min(limits[later], scene.end - start)
            part = {"start": start, "keep": keep, "render": guided_render_length(model, crop + keep),
                    "part": index, "prompt": scene.prompt, "image_index": scene.image, "opening": start == scene.start}
            if crop:
                # Never borrow footage or audio from before the last real cut.
                reset = reset_frames[bisect_right(reset_frames, start) - 1]
                part.update(crop_start=crop, source_preroll=min(crop, start - reset) if source_warmup else 0)
            parts.append(part)
            start += keep
    return parts


def continuation_frames(part):
    """Fit H3's visual guide inside the warmup since the last motion reset."""
    available = min(part.get("source_preroll", 0), part.get("crop_start", 0))
    return history_length(available) if available > 0 else 0


def source_window(plan, index):
    """Include continuing source motion in H3's hidden alignment frames."""
    parts = plan["clips"]
    part = parts[index]
    if plan["family"] != H3_VIDEO or not plan["settings"].get("source_warmup") or index + 1 == len(parts):
        return part
    following = parts[index + 1]
    # The planner gives the next part source preroll only across a continuous
    # boundary. Use that decision for saved takes as well as fresh renders.
    end = part["start"] + part["keep"]
    padding = part["render"] - part.get("crop_start", 0) - part["keep"]
    if (padding <= 0 or not following.get("source_preroll") or following["start"] != end
            or following["image_index"] != part["image_index"]):
        return part

    # A playlist join or a grouped shot can fall inside the following part.
    stop = end + min(padding, following["keep"])
    metadata = plan.get("source_metadata", {})
    boundaries = metadata.get("scene_boundaries", ())
    pos = bisect_right(boundaries, end)
    if pos < len(boundaries):
        stop = min(stop, boundaries[pos])
    for source in metadata.get("sources", ()):
        for boundary in source.get("clip_starts", ()):
            if end <= boundary < stop:
                stop = boundary
    # Only the conditioning window grows. The stored plan and output crop
    # stay unchanged, so both sides of a retake keep their original timestamps.
    return {**part, "keep": stop - part["start"]}


def part_audio(audio, part, fps):
    """Align the retained recording to the crop, with silence outside the shot and output."""
    wave, rate = audio_shape(audio)
    start, crop = part["start"], part.get("crop_start", 0)

    def sample(frame):
        return round(Fraction(frame * rate, fps))

    origin = sample(start) - sample(crop)
    first = max(origin, sample(start - part.get("source_preroll", 0)))
    end = sample(start + part["keep"])
    excerpt = wave[..., first:end]
    if excerpt.shape[1] == 1:
        excerpt = excerpt.expand(-1, 2, -1)
    left = first - origin
    length = max(1, sample(start - crop + part["render"]) - origin)
    right = length - left - excerpt.shape[-1]
    if left or right:
        excerpt = torch.nn.functional.pad(excerpt, (left, right))
    return {"waveform": excerpt, "sample_rate": rate}


@dataclass(frozen=True)
class GuideMedia:
    path: Path
    owner: object = None


def _source_frames(source, spans, total, width, height):
    from .video_loader import _fit
    from .video_timing import _rgb_array, check_media_interrupt

    times = source.timing.timestamps
    current = -1
    iterator = iter(source.frames())
    pixels = None
    try:
        for span in spans:
            start, end = span["start"], span["end"]
            first, last = Fraction(span["source_start"]), Fraction(span["source_end"])
            joined_start = Fraction(span["joined_start"])
            step = Fraction(span["source_seconds_per_frame"])
            final_index = max(0, bisect_left(times, last) - 1)
            for frame in range(start, min(end, total)):
                moment = first + max(0, frame * step - joined_start)
                index = min(final_index, max(0, bisect_right(times, moment) - 1))
                if index != current:
                    if index < current:
                        raise ValueError("Source video ranges must be in display order.")
                    while current < index:
                        check_media_interrupt()
                        raw = next(iterator, None)
                        if raw is None:
                            raise ValueError("Source video ended before its recorded timestamps.")
                        current += 1
                    pixels = _fit(_rgb_array(raw), width, height, "pad")
                yield pixels
    finally:
        if close := getattr(iterator, "close", None):
            close()


def capture_guide(video, plan, width, height):
    import folder_paths

    from .motion_timing import match_guide_rate
    from .video_stream import video_frame_source
    from .video_timing import VideoTiming, encode_timed_video

    if video is None:
        raise ValueError("Connect the motion source to Reference video.")
    multiple = {H3_VIDEO: 32, LTX_VIDEO: 64, VACE: 16, SCAIL: 32, WAN_DEPTH: 32}[plan["family"]]
    if width % multiple or height % multiple:
        raise ValueError(f"{plan['family']} source guidance needs width and height divisible by {multiple}.")
    if isinstance(video, GuideMedia):
        return video
    source = video_frame_source(video)
    settings = plan["settings"]
    metadata = plan["source_metadata"]
    spans = metadata["sources"]
    if settings.get("prepared_guide"):
        required_end = max(Fraction(span["source_end"]) for span in spans)
        if required_end > source.timing.duration + source.timing.durations[-1] / 2:
            raise ValueError(f"Prepared video covers {float(source.timing.duration):.3f} s. "
                             f"The selected reference footage needs {float(required_end):.3f} s.")
    if settings.get("match_fps") and "creator" in metadata:
        source = match_guide_rate(source, plan["fps"], settings["guide"], prepared=settings.get("prepared_guide"))
    temporary = Path(folder_paths.get_temp_directory())
    temporary.mkdir(parents=True, exist_ok=True)
    owner = tempfile.TemporaryDirectory(prefix="rvtools-guide-", dir=temporary)
    path = Path(owner.name) / "motion.mp4"
    try:
        timing = VideoTiming.constant(plan["total_frames"], plan["fps"])
        frames = _source_frames(source, spans, len(timing), width, height)
        encode_timed_video(frames, timing, None, path, width=width, height=height, lossless=True, preset="ultrafast")
    except BaseException:
        owner.cleanup()
        raise
    return GuideMedia(path, owner)


def part_frames(media, part, fps):
    from .video_timing import check_media_interrupt

    crop, preroll = part.get("crop_start", 0), part.get("source_preroll", 0)
    start = part["start"] - preroll
    count, render = preroll + part["keep"], part["render"]
    left = crop - preroll
    with av.open(str(media.path)) as container:
        stream = container.streams.video[0]
        container.seek(int(Fraction(start, fps) / stream.time_base), stream=stream)
        result = None
        read = 0
        for frame in container.decode(stream):
            number = round(frame.pts * stream.time_base * fps)
            if number < start:
                continue
            check_media_interrupt()
            if number != start + read:
                raise ValueError("The saved motion source has a gap in its frame clock.")
            if result is None:
                result = torch.empty((render, frame.height, frame.width, 3), dtype=torch.float32)
            result[left + read].copy_(torch.from_numpy(np.ascontiguousarray(frame.to_ndarray(format="rgb24")))).div_(255)
            read += 1
            if read == count:
                break
    if read != count:
        raise ValueError("The saved motion source ended before this render part.")
    if left:
        result[:left] = result[left]
    if left + count < render:
        result[left + count:] = result[left + count - 1]
    return result
