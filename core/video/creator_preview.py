"""A temporary review movie on the same frame clock as the edited timeline."""
from contextlib import closing
from itertools import accumulate, pairwise, repeat
import os
import tempfile

import av
import folder_paths
import numpy as np
from PIL import Image, ImageDraw

from .creator_media import audio_length, fit_audio
from .creator_planner import project
from .video_helpers import TemporaryVideo, preview_video_file
from .video_loader import _fit, _normalize_component_audio
from .video_source_guidance import H3_VIDEO
from .video_stream import video_frame_source
from .video_timing import VideoTiming, _rgb_array, check_media_interrupt, encode_timed_video
from .video_transitions import SceneRange, scene_pixels


def _slate(index, width, height):
    image = Image.new("RGB", (width, height), "#1b2029")
    ImageDraw.Draw(image).text((width / 2, height / 2), f"Shot {index}", anchor="mm", fill="white",
                               font_size=max(10, min(width, height) // 12))
    return np.asarray(image)


def _footage(source):
    for end, frame in zip(accumulate(source.timing.durations), source.frames(), strict=True):
        check_media_interrupt()
        yield end, frame


def _pixels(sources, boundaries, footage, width, height, image_fit="legacy"):
    """Read trimmed VFR footage once, including elapsed time covered by stills."""
    duration = footage.timing.duration if footage else 0
    with closing(_footage(footage)) as frames:
        until, current = 0, None
        for i, (picture, (start, end)) in enumerate(zip(sources, pairwise(boundaries), strict=True), 1):
            check_media_interrupt()
            if picture is not None:
                rgb = picture[..., :3].float()
                if picture.shape[-1] == 4:
                    rgb = rgb * picture[..., 3:4]
                mode = "crop" if image_fit == "crop" else "pad"
                yield from repeat(_fit(_rgb_array(rgb), width, height, mode), end - start)
            elif footage is None:
                yield from repeat(_slate(i, width, height), end - start)
            else:
                for index in range(start, end):
                    target = duration * index / boundaries[-1]
                    if until <= target:
                        while until <= target:
                            until, frame = next(frames)
                        current = _fit(_rgb_array(frame), width, height, "pad")
                    yield current


def review_video(state, pictures, video, audio, width, height, fps, *, footage=False, control=False):
    shots = state["shots"]
    boundaries = project(shots, fps)
    timing = VideoTiming.constant(boundaries[-1], fps)
    scale = min(1, 768 / max(width, height))
    width, height = (max(2, 2 * round(n * scale / 2)) for n in (width, height))
    sources, spans = [], []
    for shot, (start, end) in zip(shots, pairwise(boundaries), strict=True):
        sources.append(None if footage and video is not None else pictures.get(shot.get("image")))
        effect = {**state["transition"], **(shot.get("transition") or {})}
        row = {"blend_mode": effect["picture"], "blend_duration": effect["seconds"]}
        spans.append(SceneRange(start, VideoTiming(timing.durations[start:end]), row))
    media = video_frame_source(video) if video is not None and any(s is None for s in sources) else None
    settings = state.get("planning", {})
    family = settings.get("model", "")
    variable_size = family == H3_VIDEO or ("H3" in family and settings.get("guidance") == "Active reference")
    image_fit = "fit" if variable_size else state.get("image_fit", "legacy")

    def pixels():
        return _pixels(sources, boundaries, media, width, height, image_fit)

    # Keep supported rates and channel layouts. The muxer trims or pads the
    # final block and can repeat a short recording without duplicating it.
    if audio is not None and audio["sample_rate"] not in (av.Codec("aac", "w").audio_rates or ()):
        duration = min(audio_length(audio), timing.duration)
        audio = _normalize_component_audio(fit_audio(audio, duration, "trim"), duration)
    fd, path = tempfile.mkstemp(prefix="RvToolsCreatorReview_", suffix=".mp4", dir=folder_paths.get_temp_directory())
    os.close(fd)
    try:
        encode_timed_video(pixels() if control else scene_pixels(pixels, spans), timing, audio, path, width=width, height=height,
                           crf=23, preset="veryfast", repeat_audio=state["audio"]["fit"] == "repeat")
        owner, file = preview_video_file(TemporaryVideo(path))
        return owner, {"file": file, "boundaries": boundaries, "audio": audio is not None,
                       "footage": footage and media is not None}
    except BaseException:
        TemporaryVideo._remove(path)
        raise
