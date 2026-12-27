"""Readable Studio exports, separate from the immutable project and downstream saves."""
import filecmp
import json
import os
from pathlib import Path
import re
import shutil
import tempfile


def inside(root, name):
    path = root / name
    if not path.is_relative_to(root) or ".." in path.parts or path.resolve() != path or path.is_symlink():
        raise ValueError("Invalid Studio path or symbolic link.")
    return path


def media_path(root, key):
    if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}\.png", key):
        raise ValueError("Invalid character media reference.")
    return inside(root, key)


def label(name):
    return re.sub(r"[^\w .-]+", "-", name)[:48].strip(" .-") or "Character"


def library(root, name):
    if root.name == "project":
        return root.parent
    # Keep old run IDs, media and revision paths intact.
    return inside(root.parent, label(name) + "__" + root.name)


def earlier_states(root, manifest):
    """Read prior snapshots in order without writing to the project."""
    revisions = []
    for path in root.glob("revision-*.json"):
        match = re.fullmatch(r"revision-([0-9]+)\.json", path.name)
        if match and int(match[1]) < manifest["revision"]:
            revisions.append((int(match[1]), path))
    for number, path in sorted(revisions):
        try:
            file = inside(root, path.name)
            if file.stat().st_size > 16 * 1024**2:
                continue
            record = json.loads(file.read_text("utf-8"))
            if record["format"] != manifest["format"] or record["revision"] != number:
                continue
            yield record["state"]
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue


def face_history(root, manifest):
    """Old runs only recorded the active approval in each checkpoint."""
    state = manifest["state"]
    if "face_history" in state:
        return list(state["face_history"])
    result = []
    for saved in earlier_states(root, manifest):
        try:
            face = saved["approved"].get("face")
            if face and face not in result and media_path(root, face).is_file():
                result.append(face)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
    active = state["approved"].get("face")
    if active and active not in result:
        result.append(active)
    return result


def publish(path, write):
    if path.exists():
        return
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".studio-")
    try:
        with os.fdopen(fd, "wb") as stream:
            write(stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def _takes(state):
    for slot, row in enumerate(state["shots"], 1):
        for number, take in enumerate(row["takes"], 1):
            yield take.get("slot", slot), take.get("number", number), take
    for history in state.get("extra_takes", []):
        for take in history:
            yield take["slot"], take["number"], take


def _pictures(state):
    for role in ("face", "outfit", "front", "rear", "scene", "mask"):
        if key := state["sources"].get(role):
            yield "sources", role, key
    poses = state["sources"].get("poses", [])
    for index, key in enumerate(poses, 1):
        yield "sources/poses", f"pose-{index:03}", key
    for role in ("outfit", "front", "rear"):
        if key := state["approved"].get(role):
            yield "approved", role, key
    for index, key in enumerate(state["face_history"], 1):
        yield "approved/faces", f"face-{index:02}", key
    for shot, row in enumerate(state["shots"], 1):
        if row["reference"] and row["reference"] not in poses:
            yield "sources/poses", f"shot-{shot:03}", row["reference"]
    for slot, number, item in _takes(state):
        yield f"takes/take-{number:02}", f"shot-{slot:03}", item["image"]


def organize_takes(root, state):
    """On explicit Save only, move misplaced, unedited exports without overwriting files."""
    misplaced = [(slot, number, t) for slot, number, t in _takes(state) if "old_number" in t]
    if not misplaced:
        return
    destination = library(root, state["name"])
    wanted = set(_pictures(state))
    for slot, number, take in misplaced:
        key = take["image"]
        title = f"shot-{slot:03}"
        old = f"takes/take-{take.pop('old_number'):02}"
        if (old, title, key) in wanted:
            continue
        source = media_path(root, key)
        name = f"{title}-{key[:12]}.png"
        previous = inside(destination, f"{old}/{name}")
        target = inside(destination, f"takes/take-{number:02}/{name}")
        if previous.is_file() and not target.exists() and filecmp.cmp(previous, source, shallow=False):
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            previous.rename(target)


def publish_library(root, state, previous=None):
    """Copy PNGs so edits to a readable image never alter a saved revision."""
    destination = library(root, state["name"])
    # Leave misplaced exports alone until the user explicitly refreshes the library.
    existing = {(f"takes/take-{n:02}", f"shot-{slot:03}", t["image"])
                for slot, n, t in _takes(state) if "old_number" in t}
    if previous and "face_history" in previous and previous["name"] == state["name"]:
        existing.update(_pictures(previous))
    for folder, title, key in _pictures(state):
        if (folder, title, key) in existing:
            continue
        source = media_path(root, key)
        directory = inside(destination, folder)
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = inside(directory, f"{title}-{key[:12]}.png")
        if not path.exists():
            with source.open("rb") as stream:
                publish(path, lambda output: shutil.copyfileobj(stream, output))
    return destination
