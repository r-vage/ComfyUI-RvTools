"""Immutable media shared by revisioned Character Studio checkpoints."""
import hashlib
from itertools import count
import json
import os
from pathlib import Path
import re

import folder_paths
import numpy as np
from PIL import Image, ImageOps
import torch

from ..image.image_helpers import pil2tensor
from ..storage.json_store import read_json_object, update_json_object, write_json_object
from ..video.video_run import MANIFEST
from .studio_config import local_size, validate
from .studio_library import (
    earlier_states, face_history, inside as _inside, label, library, media_path, organize_takes, publish, publish_library,
)
from .studio_takes import recover

FORMAT = "rvtools_character_run"
LEGACY_DIRECTORY = "character_runs"
LEGACY = re.compile(r"\d{8}_\d{6}_[a-z0-9_]+")
# Keep the previous timestamped names readable alongside plain and numbered names.
NAMED = re.compile(r"[\w-][\w .-]{0,47}(?:_\d+|__" + LEGACY.pattern + r")?")
PREVIEW = "rvtools-studio/"
HEAD_PREVIEW = PREVIEW + "head/"


def _root():
    return Path(folder_paths.get_output_directory()).resolve()


def project(name):
    relative = Path(name)
    flat = relative.parent.name == LEGACY_DIRECTORY and LEGACY.fullmatch(relative.name)
    named = relative.name == "project" and NAMED.fullmatch(relative.parent.name)
    if relative.is_absolute() or not (flat or named):
        raise ValueError("Choose a Character Studio run in the output directory.")
    path = _inside(_root(), name)
    if not path.is_dir():
        raise ValueError("Studio run is missing. Load a saved run or start a new one.")
    return path


def create(folder, name="Character"):
    configured = Path(folder_paths.get_output_directory())
    output = configured.resolve()
    path = Path(folder.get("path") or ".")
    # Smart Folder retains ComfyUI's configured output alias. Resolve only
    # that trusted prefix so _inside can still reject links below it.
    if path.is_relative_to(configured):
        path = path.relative_to(configured)
    root = _inside(output, path)
    root.mkdir(parents=True, exist_ok=True)
    base = label(name)
    for number in count():
        destination = root / (base if not number else f"{base}_{number}")
        try:
            # Reserve the whole project, including its sibling export folders.
            destination.mkdir(mode=0o700)
        except FileExistsError:
            continue
        break
    directory = _inside(destination, "project")
    directory.mkdir(mode=0o700)
    return directory.relative_to(output).as_posix()


def output_paths(root, name):
    """Keep the original project destination and ComfyUI's configured output alias."""
    directory = library(root, name)
    refined = _inside(directory, "refined")
    output = _root()
    configured = Path(folder_paths.get_output_directory()).absolute()
    return tuple(str(configured / path.relative_to(output)) for path in (directory, refined))


def _check(manifest):
    if manifest.get("format") != FORMAT or manifest.get("version") != 1:
        raise ValueError("Expected a Character Studio run.")
    return manifest["revision"]


def runs():
    result = []
    output = _root()
    for path, folders, _ in os.walk(output, followlinks=False):
        folders[:] = [f for f in folders if not f.startswith(".")]
        directory = Path(path)
        if NAMED.fullmatch(directory.name) and "project" in folders:
            directory /= "project"
        elif directory.parent.name != LEGACY_DIRECTORY or not LEGACY.fullmatch(directory.name):
            continue
        name = directory.relative_to(output).as_posix()
        try:
            file = _inside(project(name), MANIFEST)
            info = file.stat()
            if info.st_size > 16 * 1024**2:
                continue
            manifest = json.loads(file.read_text("utf-8"))
            revision = _check(manifest)
            row = {"run": name, "name": manifest["state"]["name"], "revision": revision}
            result.append((info.st_mtime_ns, row))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
        # Skip the full media tree once a valid project has been identified.
        folders.clear()

    return [row for _, row in sorted(result, key=lambda item: item[0], reverse=True)]


def restore(name, revision=0):
    root = project(name)
    current = read_json_object(_inside(root, MANIFEST))
    head = _check(current)
    if type(revision) is not int or not 0 <= revision <= head:
        raise ValueError("Unknown character revision.")
    history = face_history(root, current)
    if revision and revision != head:
        current = read_json_object(_inside(root, f"revision-{revision}.json"))
        if _check(current) != revision:
            raise ValueError("The saved revision is inconsistent.")
    # Editing a historical checkpoint appends to the current head.
    state = dict(current["state"], run=name, revision=head, face_history=history)
    validate(state)
    if "take_number" not in state:
        recover(state, earlier_states(root, current))
        validate(state)
    local_size(state)
    return state


def persistent(state):
    """Keep transient portrait files out of manifests and output metadata."""
    saved = dict(state, sources=dict(state["sources"]), candidates=dict(state["candidates"]))
    for group in ("sources", "candidates"):
        if saved[group].get("face", "").startswith(PREVIEW):
            del saved[group]["face"]
    if "face" not in saved["candidates"]:
        fallback = state["approved"].get("face") or saved["sources"].get("face")
        if fallback:
            saved["candidates"]["face"] = fallback
    return saved


def checkpoint(editor, *, refresh=False):
    state = persistent(editor)
    validate(state)
    if len(json.dumps(state, ensure_ascii=False, allow_nan=False).encode()) > 8 * 1024**2:
        raise ValueError("Studio project exceeds 8 MiB. Shorten the shot list or begin a new run.")
    root = project(state["run"])
    expected = state["revision"]

    def commit(record):
        if record:
            head = _check(record)
            if head != expected:
                raise ValueError(f"Studio revision changed to {head}. Reload this run before saving.")
            if refresh:
                organize_takes(root, state)
            if record["state"] == state:
                if refresh:
                    publish_library(root, state)
                return
            write_json_object(_inside(root, f"revision-{head}.json"), record, private=True)
        elif expected:
            raise ValueError("Missing Studio revision.")
        publish_library(root, state, None if refresh else record.get("state"))
        revision = expected + 1
        record.update(format=FORMAT, version=1, revision=revision, state=dict(state, revision=revision))

    saved = update_json_object(_inside(root, MANIFEST), commit, default={}, private=True)
    editor["revision"] = saved["revision"]


def _preview_root(root, prefix):
    name = hashlib.sha256(str(root).encode()).hexdigest()[:24]
    return _inside(Path(folder_paths.get_temp_directory()).resolve(), prefix + name)


def preview(root, tensor, *, isolated=False):
    prefix = HEAD_PREVIEW if isolated else PREVIEW
    directory = _preview_root(root, prefix)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    return prefix + directory.name + "/" + store(directory, tensor)


def store(root, tensor):
    """Keep the original floating samples when a PNG alone cannot represent them."""
    if tensor.ndim not in (3, 4) or tensor.shape[0] != 1:
        raise ValueError("Choose a single reference or mask per role.")
    array = tensor[0].detach().cpu().float().contiguous().numpy()
    digest = hashlib.sha256(str(array.shape).encode())
    digest.update(array.tobytes())
    path = media_path(root, digest.hexdigest() + ".png")
    pixels = np.rint(np.clip(array, 0, 1) * 255).astype(np.uint8)
    if not np.array_equal(array, pixels.astype(np.float32) / 255):
        publish(_inside(root, path.stem + ".npy"), lambda stream: np.save(stream, array, allow_pickle=False))
    publish(path, lambda stream: Image.fromarray(pixels).save(stream, "PNG"))
    return path.name


def read(root, key):
    if isinstance(key, str) and key.startswith(PREVIEW):
        prefix = HEAD_PREVIEW if key.startswith(HEAD_PREVIEW) else PREVIEW
        root = _preview_root(root, prefix)
        key = key.removeprefix(prefix + root.name + "/")
        if not media_path(root, key).is_file():
            raise ValueError("The face preview expired. Preview the face again before approving it.")
    path = media_path(root, key)
    data = _inside(root, path.stem + ".npy")
    if data.is_file():
        return torch.from_numpy(np.load(data, allow_pickle=False))[None]
    with Image.open(path) as image:
        return pil2tensor(image)


def upload(name, role):
    if not isinstance(name, str) or Path(name).is_absolute():
        raise ValueError("Choose an image from ComfyUI input.")
    source = _inside(Path(folder_paths.get_input_directory()).resolve(), name)
    with Image.open(source) as image:
        image = ImageOps.exif_transpose(image)
        if role == "mask":
            return pil2tensor(image.convert("L"))
        return pil2tensor(image.convert("RGBA" if "A" in image.getbands() else "RGB"))
