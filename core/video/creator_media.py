"""Resolve connected and uploaded sources without putting tensors or previews in a workflow."""
from fractions import Fraction
import hashlib
from pathlib import Path
import tempfile

import folder_paths
from comfy_api.latest import InputImpl
from PIL import Image, ImageOps
import torch

from ..audio.audio import load_audio_file, save_audio_preview
from ..image.image_helpers import flatten_images, picture_key, pil2tensor, tensor2pil
from ..image.image_loading import MissingSourceImageError
from ..image.image_timeline_loader import image_path
from ..image.resolution_sizing import VIDEO_SIZING, preset_dimensions
from . import prepared_media
from .creator_state import ROLES, seconds
from .media_upload import media_subfolder
from .video_helpers import preview_video_file
from .video_loader import _fit, _join_audio, file_version, resolve_video_file
from .video_stream import encode_processed_video, video_frame_source
from .video_timing import _rgb_array, check_media_interrupt


def local_path(item):
    filename = item["file"]
    if not isinstance(filename, str) or not filename or "\\" in filename or any(
        p in ("", ".", "..") for p in filename.split("/")
    ):
        raise ValueError("Select a file inside ComfyUI input.")
    area = "output" if item.get("storage") == "output" else "input"
    if item["kind"] == "image":
        return image_path({"source": area, "filename": filename})
    if item["kind"] == "video":
        folder, _, name = filename.rpartition("/")
        return Path(resolve_video_file({"type": area, "filename": name, "subfolder": folder}))
    root = Path(folder_paths.get_output_directory() if area == "output" else folder_paths.get_input_directory()).resolve()
    path = (root / filename).resolve()
    if not path.is_relative_to(root) or not path.is_file() or not media_subfolder(filename):
        raise ValueError(f"Recording is missing or outside ComfyUI {area}.")
    return path


def local_media(item):
    path = local_path(item)
    if item["kind"] == "image":
        with Image.open(path) as raw:
            picture = ImageOps.exif_transpose(raw)
            return pil2tensor(picture.convert("RGBA" if "A" in picture.getbands() else "RGB"))
    if item["kind"] == "video":
        return InputImpl.VideoFromFile(str(path))
    wave, rate = load_audio_file(str(path))
    return {"waveform": wave.unsqueeze(0), "sample_rate": rate}


def audio_length(audio):
    if audio is None:
        return None
    wave, rate = audio["waveform"], audio["sample_rate"]
    if wave.ndim != 3 or wave.shape[0] != 1 or not wave.shape[-1] or type(rate) is not int or rate < 1:
        raise ValueError("Use one nonempty recording for each audio slot.")
    return Fraction(wave.shape[-1], rate)


def trim(item, length):
    item["duration"] = float(length)
    start, end = seconds(item.get("start", 0)), seconds(item.get("end", 0)) or length
    if start >= min(end, length):
        raise ValueError("Trim start must precede the end of the source.")
    return start, min(end, length)


def fit_audio(audio, duration, policy):
    if audio is None:
        return None
    wave = audio["waveform"]
    count = round(duration * audio["sample_rate"])
    if count <= 0:
        raise ValueError("The selection is shorter than one audio sample.")
    if count > wave.shape[-1]:
        if policy == "trim":
            raise ValueError("Recording is shorter than the timeline. Select silence padding, repeat or audio timing.")
        if policy == "repeat":
            wave = wave.repeat(1, 1, (count + wave.shape[-1] - 1) // wave.shape[-1])
        else:
            wave = torch.nn.functional.pad(wave, (0, count - wave.shape[-1]))
    return {**audio, "waveform": wave[..., :count]}


def fit_frame_clock(audio, frames, fps):
    """Only silence can extend an already fitted edit to the end of its final frame."""
    return fit_audio(audio, Fraction(frames, fps), "pad")


def image_preview(image):
    small = tensor2pil(image)
    small.thumbnail((640, 480))
    with tempfile.NamedTemporaryFile(prefix="rvtools_ref_", suffix=".png", dir=folder_paths.get_temp_directory(),
                                     delete=False) as handle:
        small.save(handle, format="PNG")
    return {"type": "temp", "filename": Path(handle.name).name, "subfolder": ""}


def audio_key(audio):
    if audio is None:
        return None
    digest = hashlib.sha256(str(audio["sample_rate"]).encode())
    digest.update(audio["waveform"].detach().float().cpu().contiguous().numpy().data)
    return digest.hexdigest()


def connected_sources(pipe):
    if "creator_bindings" in pipe:
        return dict(pipe["creator_bindings"])
    result = {f"image:{i}": ("image", value) for i, value in enumerate(flatten_images(pipe.get("images")))}
    video = pipe.get("reference_video", pipe.get("video"))
    if video is not None:
        result["video:0"] = ("video", video)
    for name in ("audio", *ROLES):
        if pipe.get(name) is not None:
            result[name] = ("audio", pipe[name])
    return result


def join_clips(videos):
    if len(videos) < 2:
        return next(iter(videos), None)
    width, height = videos[0].get_dimensions()
    result = []
    for video in videos:
        # Native VideoFromList remuxes components via a millisecond MKV clock.
        # Keep their exact frame durations and any nested playlist's own soundtrack.
        if not isinstance(video, InputImpl.VideoFromFile) or tuple(video.get_dimensions()) != (width, height):
            source = video_frame_source(video)

            def fitted(source=source):
                for frame in source.frames():
                    check_media_interrupt()
                    pixels = _fit(_rgb_array(frame), width, height, "pad")
                    yield torch.from_numpy(pixels.copy()).float().div_(255)

            video = encode_processed_video(video, source, fitted(), "RvToolsCreator_")
        result.append(video)
    joined = InputImpl.VideoFromList(result)
    source = video_frame_source(joined)
    if source.has_audio:
        joined.complete_audio = source.audio()
    return joined


def trimmed_video(video, row, duration, *, source=None):
    playlist = row.get("playlist")
    starts = getattr(video, "rvtools_clip_starts", ())
    has_audio = getattr(video, "rvtools_source_has_audio", None)
    if isinstance(playlist, dict) and row.get("file") and playlist.get("file") == row["file"]:
        starts = playlist.get("starts", ())
        has_audio = playlist.get("has_audio")
    start, end = trim(row, duration)
    if start or end < duration:
        # Native as_trimmed returns a new file without Load Video metadata.
        if getattr(video, "rvtools_source_clips", None):
            source = source or video_frame_source(video)
            starts = [source.trim_frame + first for _, first, _ in source.timing.spans if first]
        video = video.as_trimmed(float(start), float(end - start), strict_duration=False)
        if video is None:
            raise ValueError("Video trim is empty.")
    if starts:
        video.rvtools_clip_starts = starts
    if isinstance(has_audio, bool):
        video.rvtools_source_has_audio = has_audio
    return video


def original_video_path(row):
    path = local_path(row)
    if list(file_version(path)) != row.get("resolved"):
        raise ValueError("The original video changed. Open the new footage in a new project.")
    return path


def _original_clips(state):
    """Reopen only matching original uploads. A checkpoint's motion.mp4 may contain control maps."""
    rows = [dict(m) for m in state.get("original_media", ()) if m["kind"] == "video"]
    if not rows or any(not row.get("file") for row in rows):
        raise ValueError("This checkpoint only has the motion guide. Use the original video in a new project "
                         "or turn off video descriptions to analyze the pictures.")
    clips = []
    for row in rows:
        try:
            path = original_video_path(row)
        except FileNotFoundError as error:
            raise ValueError("Restore the original uploaded video to review or analyze this footage.") from error
        clip = InputImpl.VideoFromFile(str(path))
        source = video_frame_source(clip, file_version=tuple(row["resolved"]))
        clips.append(trimmed_video(clip, row, source.timing.duration))
    return rows, clips


def original_uploads(state):
    rows, clips = _original_clips(state)
    return rows, join_clips(clips)


def _original_audio(state):
    """The checkpoint motion file has no sound. Keep the original trims and silent playlist spans."""
    try:
        rows, clips = _original_clips(state)
    except (OSError, ValueError):
        # A run can still be used with just its saved pictures, guide and tracks.
        return None
    sources = [video_frame_source(clip, file_version=tuple(row["resolved"])) for row, clip in zip(rows, clips)]
    if not any(s.has_audio and getattr(clip, "rvtools_source_has_audio", True) for s, clip in zip(sources, clips)):
        return None
    if len(sources) == 1:
        return sources[0].audio()
    return _join_audio((s.audio() for s in sources), [s.timing.duration for s in sources])


_SAVED_TRACKS = ("saved-soundtrack", "saved-conditioning_audio")


def _restore_recording_routes(state, choices):
    """Unlock original routes only after resolving the actual recordings and video audio."""
    original = state.pop("original_audio")
    audio = state["audio"]
    # Vocal isolation depends on the restored mix, so resolve playback first.
    for role in ("soundtrack", "conditioning_audio"):
        key = audio[role]
        if key != f"saved-{role}" or role not in original:
            continue
        saved = next((m for m in state["media"] if m["id"] == key), {})
        if saved.get("file") or saved.get("start") or saved.get("end"):
            continue
        route = original[role]
        if route == "isolate_vocals":
            mix = audio["soundtrack"]
            if mix in _SAVED_TRACKS:
                continue
            source = audio["master"] if mix == "inherit" else mix
        else:
            source = audio["master"] if route == "inherit" else route
        if choices.get(source) is not None:
            audio[role] = route


def resolve_media(state, pipe, bindings, previews):
    present = {row.get("binding") for row in state["media"]}
    for key, (kind, _) in bindings.items():
        # Open run supplies the saved recording rows. Keep both bindings for
        # old drafts with independent trims, without discovering a second copy.
        if key in _SAVED_TRACKS:
            continue
        if key not in present and key not in state["removed"]:
            row = {"id": key, "kind": kind, "binding": key}
            state["media"].append(row)
            # A capture can discover new connections while the image row is being edited.
            if kind == "image" and "pending_images" in state:
                state["pending_images"].append(row)
    if len(state["media"]) > 512 or len({m["id"] for m in state["media"]}) != len(state["media"]):
        raise ValueError("Use up to 512 distinct media slots, including connected sources.")
    pictures, recordings, videos, files, owners = {}, {}, [], {}, []
    has_source_audio = False
    for row in state["media"]:
        check_media_interrupt()
        key, kind = row["id"], row["kind"]
        binding = bindings.get(row.get("binding"))
        if row.get("file"):
            try:
                value = local_media(row)
            except (FileNotFoundError, MissingSourceImageError):
                row["missing"] = True
                continue
        elif binding and binding[0] == kind:
            value = binding[1]
        else:
            row["missing"] = True
            continue
        row.pop("missing", None)
        if kind == "image":
            pictures[key] = value
            row.update(width=value.shape[2], height=value.shape[1], resolved=picture_key(value))
            if previews and not row.get("file"):
                files[key] = image_preview(value)
        elif kind == "video":
            source = video_frame_source(value)
            row.update(width=source.width, height=source.height)
            planning = state.get("planning", {})
            if any("match_fps" in motion for motion in planning.get("motion", {}).values()):
                prepared_media.describe_rate(row, source.timing)
            if row.get("file"):
                row["resolved"] = list(file_version(local_path(row)))
            if previews and not row.get("file"):
                owner, files[key] = preview_video_file(value)
                owners.append(owner)
                with open(owner.get_stream_source(), "rb") as stream:
                    row["resolved"] = hashlib.file_digest(stream, "sha256").hexdigest()
            videos.append(trimmed_video(value, row, source.timing.duration, source=source))
            has_source_audio |= source.has_audio and getattr(videos[-1], "rvtools_source_has_audio", True)
        else:
            start, end = trim(row, audio_length(value))
            rate = value["sample_rate"]
            if previews and not row.get("file"):
                files[key] = save_audio_preview(value["waveform"], rate)
            recordings[key] = {**value, "waveform": value["waveform"][..., round(start * rate):round(end * rate)]}
            audio_length(recordings[key])
    video = join_clips(videos)
    if len(videos) > 1:
        video.rvtools_source_has_audio = has_source_audio
    if video is None and (role := prepared_media.standalone(state)):
        slot = state["prepared"][role]
        video = local_media({**slot, "kind": "video"})
        slot["duration"] = float(video_frame_source(video).timing.duration)
        slot["width"], slot["height"] = video.get_dimensions()
    source = video_frame_source(video) if video is not None else None
    if not state.get("run"):
        # Connected playlists can have byte-identical previews and different
        # cuts. Use the joined, trimmed clock, before any motion-rate matching.
        state.pop("motion_joins", None)
        if source and len(source.timing.spans) > 1:
            times = source.timing.timestamps
            state["motion_joins"] = [str(times[first]) for _, first, _ in source.timing.spans if first]
    audio = state["audio"]
    embedded = None
    if source and source.has_audio and state["video"]["audio"] and getattr(video, "rvtools_source_has_audio", True):
        embedded = source.audio()
    elif source and state["video"]["audio"] and "saved-motion" in bindings and video is bindings["saved-motion"][1]:
        routes = {audio["master"] if audio[role] == "inherit" else audio[role] for role in ROLES}
        if "embedded" in routes or ("auto" in routes and not any(k not in ROLES for k in recordings)):
            embedded = _original_audio(state)
    choices = {"mute": None, "embedded": embedded, **recordings}
    # Checkpoint tracks cover only the rendered edit. Prefer full recordings
    # and embedded audio when extending a branch beyond the old cut.
    originals = recordings if state.get("run") else {k: v for k, v in recordings.items() if k not in _SAVED_TRACKS}
    default = next((v for k, v in originals.items() if k not in ROLES), embedded)
    choices["auto"] = default if default is not None else next(iter(originals.values()), None)
    if "original_audio" in state and not state.get("run"):
        _restore_recording_routes(state, choices)
    if choices["auto"] is None:
        choices["auto"] = next(iter(recordings.values()), None)
    master = choices.get(audio["master"])
    tracks = {}
    for name in ROLES:
        selected = audio[name]
        if name == "conditioning_audio" and selected == "isolate_vocals":
            continue
        if selected == "inherit":
            tracks[name] = recordings.get(name, master) if audio["master"] == "auto" else master
        else:
            if selected not in choices:
                raise ValueError(f"Reselect the missing {name} recording.")
            tracks[name] = choices[selected]
    if audio["master"] not in choices:
        raise ValueError("Reselect the missing master recording.")
    if audio["conditioning_audio"] == "isolate_vocals":
        tracks["conditioning_audio"] = tracks["soundtrack"]
    return pictures, video, source.timing.duration if source else None, tracks, files, owners


def dimensions(state, pipe, baseline=None):
    if "run" in state and state["resolution"] == "inherit" and state["aspect"] == "inherit":
        return state["run"]["width"], state["run"]["height"]
    if state["resolution"] == "custom" and state["aspect"] == "inherit":
        return state["width"], state["height"]
    visual = next((m for m in state["media"] if m.get("width") and m.get("height") and not m.get("missing")), None)
    if not visual and (role := prepared_media.standalone(state)):
        visual = state["prepared"][role]
    preset = VIDEO_SIZING["resolutions"].get(state["resolution"])
    if preset:
        aspect = state["aspect"]
        if aspect in ("inherit", "auto"):
            # A resumed run may no longer have its original input pipe or footage.
            if baseline and all(state[k] == baseline[k] for k in ("resolution", "aspect")):
                return baseline["run"]["width"], baseline["run"]["height"]
            ratio = (visual["width"], visual["height"]) if visual else (4, 3)
            if aspect == "inherit" and pipe.get("width") and pipe.get("height"):
                ratio = (pipe["width"], pipe["height"])
        elif aspect == "custom":
            ratio = (state["width"], state["height"])
        else:
            ratio = VIDEO_SIZING["aspects"][aspect]
        return preset_dimensions(preset, ratio, 32, 8192)
    # Original version-one documents use height-based aspect overrides.
    visual = visual or state
    width, height = visual["width"], visual["height"]
    if state["resolution"] == "inherit":
        width, height = pipe.get("width") or width, pipe.get("height") or height
    elif state["resolution"] == "custom":
        width, height = state["width"], state["height"]
    elif state["resolution"] == "auto":
        scale = 480 / min(width, height)
        width, height = width * scale, height * scale
    if state["aspect"] == "auto":
        width = height * visual["width"] / visual["height"]
    elif state["aspect"] == "custom":
        width = height * state["width"] / state["height"]
    elif state["aspect"] != "inherit":
        w, h = map(int, state["aspect"].split(":"))
        width = height * w / h
    if state["resolution"] == state["aspect"] == "inherit":
        return int(width), int(height)
    return tuple(min(8192, max(32, round(n / 32) * 32)) for n in (width, height))
