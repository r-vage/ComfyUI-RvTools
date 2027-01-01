"""Studio's full-length alternatives and picture-only working copies, outside the playlist."""
from bisect import bisect_left
from contextlib import contextmanager
from contextvars import ContextVar
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import tempfile
from uuid import uuid4

import folder_paths
from comfy_api.latest import InputImpl

from .motion_timing import match_motion_rate
from .video_loader import file_version, resolve_video_file
from .video_source_guidance import GUIDED_FPS
from .video_stream import video_frame_source
from .video_timing import encode_timed_video

_project = ContextVar("rvtools_prepared_project", default=None)
# Bounded by the available clocks. Families with the same clock share RGB frames.
RATE_SLOTS = {f"{kind}_{fps}": (kind, fps) for kind in ("footage", "foreground", "reference")
              for fps in set(GUIDED_FPS.values())}


@contextmanager
def project(directory, request):
    """Keep the live Smart Folder destination out of serialized workflow state."""
    token = _project.set((directory, request))
    try:
        yield
    finally:
        _project.reset(token)


def progress(stage, value, total):
    """Report preparation separately from KSampler steps, at most once per percent."""
    project = _project.get()
    if not project or not project[1] or not total or (value and 100 * value // total == 100 * (value - 1) // total):
        return
    from server import PromptServer

    server = getattr(PromptServer, "instance", None)
    if server:
        server.send_sync("rvtools.video-studio", {
            "request": project[1], "stage": stage, "value": value, "max": total,
        }, getattr(server, "client_id", None))


def _path(slot):
    folder, _, name = slot["file"].rpartition("/")
    kind = "output" if slot.get("key") or slot.get("storage") == "output" else "input"
    return Path(resolve_video_file({"type": kind, "filename": name, "subfolder": folder}))


def validate_slots(slots):
    if not isinstance(slots, dict) or slots.keys() - {"foreground", "guide", *RATE_SLOTS}:
        raise ValueError("Invalid prepared media in Studio.")
    for role, slot in slots.items():
        if (not isinstance(slot, dict) or not isinstance(slot.get("file"), str)
                or (role in RATE_SLOTS and not slot.get("key"))
                or not all(isinstance(slot.get(k, ""), str) for k in ("key", "label", "mode", "stamp"))
                or any(p in ("", ".", "..") for p in slot["file"].split("/"))):
            raise ValueError("Select a valid prepared video in the media library.")


def _stamp(path):
    # Nanosecond timestamps need to survive a browser JSON round trip.
    return "%s:%s" % file_version(path)


def key(state, recipe):
    rows = state.get("original_media", state["media"]) if state.get("run") else state["media"]
    footage = [(m.get("file") or m.get("binding"), m.get("resolved"), float(m.get("start", 0)),
                float(m.get("end", 0))) for m in rows if m["kind"] == "video" and not m.get("missing")]
    # An uploaded foreground can itself be the only source, even with Motion source set to Original.
    subject = state.get("prepared", {}).get("foreground")
    if not footage and subject and not subject.get("key"):
        footage.append((subject["file"], subject.get("stamp"), 0., 0.))
    return hashlib.sha256(json.dumps([footage, recipe], sort_keys=True).encode()).hexdigest()


def standalone(state):
    """Only explicit uploads can supply a clock when the footage list is empty."""
    if any(row["kind"] == "video" for row in state["media"]):
        return None
    settings = state.get("preprocess", {})
    for role, active in (("foreground", settings.get("remove_background")),
                         ("guide", settings.get("prepare_guide") and state["video"]["motion"])):
        slot = state.get("prepared", {}).get(role)
        if active and slot and not slot.get("key") and _path(slot).is_file():
            return role
    return None


def describe_rate(row, timing):
    """An average of 24 fps can still need matching when frame intervals vary."""
    row["source_fps"] = round(len(timing) / float(timing.duration), 3)
    row["source_vfr"] = any(step != timing.durations[0] for step in timing.durations)


def refresh(state, warnings):
    """Keep uploaded choices explicit. Only disposable generated references may expire."""
    slots = state.setdefault("prepared", {})
    for role, slot in list(slots.items()):
        try:
            stamp = _stamp(_path(slot))
        except FileNotFoundError:
            stamp = None
        if slot.get("key") and (not stamp or stamp != slot.get("stamp")):
            del slots[role]
        elif not stamp:
            slot["missing"] = True
            if not (role == "guide" and state.get("run", {}).get("source_guidance", {}).get("prepared_guide")):
                warnings.append(f"Replace or clear the missing {role} video in Media library.")
        else:
            slot.pop("missing", None)
            if not slot.get("key") and (slot.get("stamp") != stamp or "source_fps" not in slot):
                describe_rate(slot, upload_timing(slot))
            slot["stamp"] = stamp


def upload_timing(slot):
    """Read an explicit upload's frame times without running a preprocessor."""
    path = _path(slot)
    return video_frame_source(InputImpl.VideoFromFile(str(path)), file_version=file_version(path)).timing


def read(state, role, source, signature, mode=None):
    slot = state.get("prepared", {}).get(role)
    if not slot:
        return None
    if slot.get("key") and slot["key"] != signature:
        del state["prepared"][role]
        return None
    if slot.get("missing"):
        raise ValueError(f"Replace or clear the missing {role} video in Media library.")
    if mode and slot.get("mode") and slot["mode"] != mode:
        raise ValueError(f"The supplied guide is for {slot['mode']}. Replace or clear it before using {mode}.")
    path = _path(slot)
    video = InputImpl.VideoFromFile(str(path))
    joins = state.get("motion_joins") if role == "foreground" or mode == "Reference footage" else None
    if not slot.get("key") or joins:
        timing = video_frame_source(video, file_version=file_version(path)).timing
    if joins:
        # The foreground can be an independent upload with a different frame rate.
        times = timing.timestamps
        video.rvtools_clip_starts = [bisect_left(times, Fraction(start)) for start in joins]
    if not slot.get("key"):
        if source is not None:
            duration = video_frame_source(source).timing.duration
            if abs(timing.duration - duration) > timing.durations[-1] / 2:
                raise ValueError(f"The {role} video lasts {float(timing.duration):.3f}s. "
                                 f"Supply a video matching the trimmed footage ({float(duration):.3f}s).")
        if mode:
            slot["mode"] = mode
    return video


def store(state, role, video, signature, label, mode=None):
    if "prepared" not in state:
        return
    from .video_resume import _copy_media

    root = Path(folder_paths.get_output_directory()).resolve()
    project = _project.get()
    project_dir = project[0] if project else root / "runs" / "Untitled"
    directory = project_dir / "prepared"
    if directory.resolve() != directory or not directory.is_relative_to(root):
        raise ValueError("Choose a project folder inside ComfyUI output without a linked prepared folder.")
    stem = role.replace("_", "-") + "fps" if role in RATE_SLOTS else "foreground"
    if mode:
        stem = "guide-" + mode.lower().replace(" ", "-")
    if "/" in stem or "\\" in stem:
        raise ValueError("Invalid motion guide mode.")
    path = directory / f"{stem}-{signature[:12]}.mov"
    source = video.get_stream_source()
    if path.is_symlink() or (path.exists() and not path.samefile(source)):
        # A previous workflow may still refer to the earlier copy.
        path = directory / f"{stem}-{uuid4().hex[:12]}.mov"
    _copy_media(source, path)
    slot = {"file": path.relative_to(root).as_posix(), "key": signature, "label": label}
    if mode:
        slot["mode"] = mode
    slot["stamp"] = _stamp(path)
    state["prepared"][role] = slot


def rate_copy(state, role, video, signature):
    """Stream trimmed RGB to the model clock once. Audio always comes from resolve_media."""
    kind, fps = RATE_SLOTS[role]
    source = video_frame_source(video)
    matched = match_motion_rate(source, fps)
    if matched is source:
        return video
    result = read(state, role, None, signature)
    if result is None:
        if not _project.get():
            # Standalone Creator and callers without a Studio directory match in memory.
            return video
        total = len(matched.timing)
        stage = f"Matching {kind} to {fps} fps"

        def pixels():
            progress(stage, 0, total)
            for index, frame in enumerate(matched.frames(), 1):
                yield frame
                progress(stage, index, total)

        temp = Path(folder_paths.get_temp_directory())
        temp.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="rvtools-rate-", dir=temp) as directory:
            path = Path(directory) / "matched.mov"
            encode_timed_video(pixels(), matched.timing, None, path, width=source.width, height=source.height,
                               lossless=True, preset="ultrafast")
            store(state, role, InputImpl.VideoFromFile(str(path)), signature, f"{kind.title()} · {fps} fps")
        result = read(state, role, None, signature)
    if source.timing.spans:
        times = source.timing.timestamps
        result.rvtools_clip_starts = [math.ceil(times[first] * fps) for _, first, _ in source.timing.spans if first]
    return result
