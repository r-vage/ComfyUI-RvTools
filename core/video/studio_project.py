"""Editable Video Timeline Studio projects. Render checkpoints keep their own history."""
import json
import os
from pathlib import Path
import re
import tempfile
from uuid import uuid4

import folder_paths
from comfy_api.latest import InputImpl

from ..image.image_helpers import tensor2pil
from ..image.image_loading import IMAGE_EXTENSIONS
from ..storage.json_store import read_json_object, update_json_object
from . import prepared_media
from .creator_media import connected_sources, local_path, original_video_path
from .creator_preprocessing import prepared_key
from .media_upload import VIDEO_EXTENSIONS, media_subfolder, save_input_media, valid_upload_name
from .video_loader import file_version
from .video_stream import video_frame_source
from .video_timing import check_media_interrupt, encode_timed_video

FORMAT = "rvtools_video_studio"
DOCUMENT = "project.json"


def root():
    return Path(folder_paths.get_output_directory()).resolve()


def checked(relative):
    if (not isinstance(relative, str) or not relative or "\\" in relative or ":" in relative
            or any(not part or part.startswith(".") for part in relative.split("/"))):
        raise ValueError("Select a Studio project folder inside ComfyUI output.")
    path = root() / relative
    if path.resolve() != path or not path.is_relative_to(root()) or (path / DOCUMENT).is_symlink():
        raise ValueError("Choose a Studio project without symbolic links.")
    return path


def destination(inputs, studio, run=None, *, reserve=False):
    """Pin the first destination across Smart Folder date changes. Never reuse another draft's folder."""
    if run:
        return run.parent.parent
    slug = re.sub(r"[^\w -]+", "_", studio["name"]).strip() or "Untitled"
    if studio.get("directory"):
        current = checked(studio["directory"])
        if not current.is_dir():
            raise ValueError("The Studio project folder is missing. Restore it or open a saved project.")
        if current.name == slug or not reserve:
            return current
        parent = current.parent
    else:
        folder = (inputs.get("folder_pipe") or {}).get("path") or "runs"
        parent = (root() / folder).resolve()
    if not parent.is_relative_to(root()):
        raise ValueError("Choose a Smart Folder inside the ComfyUI output directory.")
    index = 1
    while True:
        suffix = "" if index == 1 else f"_{index}"
        path = checked((parent / (slug[:80 - len(suffix)] + suffix)).relative_to(root()).as_posix())
        # A first render interrupted before the first checkpoint leaves an empty folder.
        if path.is_dir() and not any(path.iterdir()):
            break
        if not path.exists():
            if not reserve:
                return path
            try:
                path.mkdir(parents=True)
                break
            except FileExistsError:
                pass
        index += 1
    if not reserve:
        return path
    studio.pop("project_revision", None)
    studio.update(directory=path.relative_to(root()).as_posix(), name=path.name)
    return path


def _media_dir(directory, group):
    target = directory / group
    if target.resolve() != target or not target.is_relative_to(root()) or directory == root():
        raise ValueError("Invalid Studio media folder.")
    target.mkdir(exist_ok=True)
    return target


def upload_destination(inputs, studio, run):
    directory = destination(inputs, studio, run, reserve=True)
    _media_dir(directory, "sources")
    return directory


def upload(relative, kind, filename, stream):
    directory = checked(relative)
    suffix = Path(filename).suffix.lower()
    if not directory.is_dir() or not valid_upload_name(filename) or not (
        (kind == "image" and suffix in IMAGE_EXTENSIONS) or (kind == "video" and suffix in VIDEO_EXTENSIONS)
        or (kind == "audio" and media_subfolder(filename))
    ):
        raise ValueError("Select a supported Studio source file and a project folder.")
    sources = _media_dir(directory, "sources")
    name, _ = save_input_media(sources, filename, stream)
    return (sources / name).relative_to(root()).as_posix()


def _connected_file(directory, binding, kind, value):
    """Freeze a connected value once. A trimmed VIDEO must not import frames outside its view."""
    name = re.sub(r"[^\w-]", "-", binding)
    starts = []
    if kind == "video" and isinstance(value, InputImpl.VideoFromFile):
        source = value.get_stream_source()
        if (isinstance(source, (str, Path)) and Path(source).suffix.lower() in VIDEO_EXTENSIONS
                and not any(value.get_active_trim_window()) and not getattr(value, "_VideoFromFile__crop", None)):
            # A previously flattened playlist can be copied without re-encoding.
            if getattr(value, "rvtools_source_clips", None):
                starts = [first for _, first, _ in video_frame_source(value).timing.spans if first]
            else:
                starts = list(getattr(value, "rvtools_clip_starts", ()))
            with open(source, "rb") as stream:
                return upload(directory, kind, name + Path(source).suffix, stream), starts
    suffix = {"image": ".png", "audio": ".wav", "video": ".mov"}[kind]
    with tempfile.TemporaryDirectory(dir=folder_paths.get_temp_directory()) as temp:
        path = Path(temp) / (name + suffix)
        if kind == "image":
            tensor2pil(value).save(path)
        elif kind == "audio":
            from scipy.io import wavfile

            wavfile.write(path, value["sample_rate"], value["waveform"][0].detach().cpu().float().T.numpy())
        else:
            source = video_frame_source(value, preserve_audio_format=True)
            starts = [first for _, first, _ in source.timing.spans if first]
            encode_timed_video(source.frames(), source.timing, source.audio(), path,
                               width=source.width, height=source.height, lossless=True, preset="veryfast")
        with path.open("rb") as stream:
            return upload(directory, kind, path.name, stream), starts


def archive(state, directory, pipe, *, connected_only=False):
    """Import old input files, staged pictures, and prepared clips without altering their originals."""
    bindings = {} if state.get("run") else connected_sources(pipe)
    relative = directory.relative_to(root()).as_posix()
    copied = {}

    def archive_file(row, kind, generated=False):
        check_media_interrupt()
        if row.get("file"):
            path = local_path({"file": row["file"], "kind": kind,
                               "storage": "output" if generated else row.get("storage")})
            if not path.is_file():
                raise ValueError(f"Replace the missing source before saving: {path.name}")
            if path.is_relative_to(directory):
                return path
            if path not in copied:
                with path.open("rb") as stream:
                    if generated:
                        target = _media_dir(directory, "prepared")
                        name, _ = save_input_media(target, path.name, stream, organize=False)
                        copied[path] = (target / name).relative_to(root()).as_posix()
                    else:
                        copied[path] = upload(relative, kind, path.name, stream)
            playlist = row.get("playlist")
            if isinstance(playlist, dict) and playlist.get("file") == row["file"]:
                playlist["file"] = copied[path]
            row["file"] = copied[path]
        elif (key := row.get("binding")) in bindings:
            if key not in copied:
                copied[key] = _connected_file(relative, key, kind, bindings[key][1])
            row["file"], starts = copied[key]
            has_audio = getattr(bindings[key][1], "rvtools_source_has_audio", None)
            if starts or has_audio is not None:
                row["playlist"] = {"file": row["file"], "starts": starts}
                if has_audio is not None:
                    row["playlist"]["has_audio"] = has_audio
            else:
                row.pop("playlist", None)
        else:
            return None
        if not generated:
            row["storage"] = "output"
        return root() / row["file"]

    for field in ("media", "pending_images", "original_media"):
        for row in state.get(field, []):
            if connected_only and (row.get("file") or row.get("binding") not in bindings):
                continue
            if field == "original_media" and row.get("file") and row["kind"] == "video":
                # Never substitute a later upload for the original footage of a saved run.
                try:
                    original_video_path(row)
                except (FileNotFoundError, ValueError):
                    continue
            path = archive_file(row, row["kind"])
            if path and row["kind"] == "video":
                row["resolved"] = list(file_version(path))
                if field == "original_media":
                    row["stamp"] = prepared_media._stamp(path)
    if not connected_only:
        for slot in state.get("prepared", {}).values():
            path = archive_file(slot, "video", bool(slot.get("key")))
            slot["stamp"] = prepared_media._stamp(path)
    # Only already validated generated clips follow the identical, relocated source.
    for role, slot in state.get("prepared", {}).items():
        if slot.get("key"):
            slot["key"] = prepared_key(state, role, slot)


def save(state, directory):
    studio = state["studio"]
    relative = directory.relative_to(root()).as_posix()
    document = checked(relative) / DOCUMENT
    previous = studio.get("project_revision")
    studio.update(directory=relative, project_revision=uuid4().hex)
    if len(json.dumps(state, ensure_ascii=False)) > 4 * 1024 * 1024:
        raise ValueError("Timeline configuration exceeds 4 MiB.")

    def replace(existing):
        if document.exists() or previous:
            if (not previous or existing.get("format") != FORMAT or existing.get("version") != 1
                    or existing.get("state", {}).get("studio", {}).get("project_revision") != previous):
                raise ValueError("This project changed. Open the saved project or choose a new project name.")
        existing.clear()
        existing.update(format=FORMAT, version=1, state=state)

    update_json_object(document, replace, private=True)


def load(relative):
    document = checked(relative) / DOCUMENT
    if not document.is_file() or document.stat().st_size > 16 * 1024 * 1024:
        raise ValueError("Select an available Studio project.")
    data = read_json_object(document)
    if data.get("format") != FORMAT or data.get("version") != 1 or not isinstance(data.get("state"), dict):
        raise ValueError("Select a Video Timeline Studio project.")
    state = data["state"]
    if state.get("studio", {}).get("directory") != relative:
        raise ValueError("Restore the project's original output folder before opening it.")
    return state


def available():
    output = root()
    projects = []
    for folder, subdirs, files in os.walk(output, followlinks=False):
        subdirs[:] = [name for name in subdirs if not name.startswith(".")]
        if DOCUMENT in files:
            path = Path(folder) / DOCUMENT
            if path.is_symlink() or path.parent == output:
                continue
            try:
                with path.open("rb") as stream:
                    if FORMAT.encode() in stream.read(128):
                        projects.append(path.parent.relative_to(output).as_posix())
            except OSError:
                continue
    return sorted(projects, reverse=True)
