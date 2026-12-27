# Immutable saved versions behind one atomically published run manifest.
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from ..storage.json_store import (
    JsonStoreError,
    _fsync_directory,
    locked_path,
    read_json_object,
    write_json_object,
)
from .video_run import _contained_file, load_video_run, manifest_path, media_root, run_revision

CURRENT_VERSION = "Current run"
_BACKUPS = ".backups"
_VERSIONS = ".versions"
_BACKUP_ID = re.compile(r"\d{8}_\d{6}_[a-f0-9]{12}")


def _managed_folder(root, name):
    path = root / name
    if path.is_symlink():
        raise ValueError(f"Saved run {name} must be a real folder, not a symlink.")
    path.mkdir(exist_ok=True)
    return path


def selected_run_path(saved_run, backup=CURRENT_VERSION):
    import folder_paths

    if not isinstance(saved_run, str) or not saved_run or len(saved_run) > 4096:
        raise ValueError("Select a saved run first.")
    output = Path(folder_paths.get_output_directory()).resolve()
    path = (output / saved_run).resolve()
    if not path.is_relative_to(output) or path.name != "run.json" or not path.is_file():
        raise ValueError("Select a run.json inside ComfyUI output.")
    if backup is None or backup == CURRENT_VERSION:
        return path
    return _read_backup(path.parent, backup)[0]


def _read_backup(root, backup):
    if not isinstance(backup, str) or not _BACKUP_ID.fullmatch(backup):
        raise ValueError("Select a backup from this run's backup list.")
    folder = root / _BACKUPS / backup
    if (root / _BACKUPS).is_symlink() or folder.is_symlink():
        raise ValueError("Backup folders may not be symlinks.")
    manifest = _contained_file(root, f"{_BACKUPS}/{backup}/run.json")
    info_path = _contained_file(root, f"{_BACKUPS}/{backup}/backup.json")
    if manifest != folder / "run.json" or info_path != folder / "backup.json":
        raise ValueError("Backup metadata must belong to its own folder.")
    info = read_json_object(info_path)
    if info.get("format") != "eclipse_run_backup" or info.get("version") not in (1, 2):
        raise ValueError("Unsupported saved run backup.")
    value = read_json_object(manifest)
    if value.get("shared_media", False) is not (info["version"] == 2):
        raise ValueError("Invalid saved run backup manifest.")
    return manifest, value, info


def backup_catalog(saved_run):
    path = selected_run_path(saved_run)
    root = path.parent
    backups = []
    directory = root / _BACKUPS
    if directory.is_dir() and not directory.is_symlink():
        for folder in sorted(directory.iterdir(), reverse=True):
            if not _BACKUP_ID.fullmatch(folder.name):
                continue
            try:
                _, manifest, info = _read_backup(root, folder.name)
                backups.append({"id": folder.name, "parts": len(manifest["chunks"]),
                                "frames": manifest["frame_count"], **info})
            except (OSError, ValueError, KeyError, TypeError, JsonStoreError):
                continue
    backups.sort(key=lambda item: (item.get("created_at", ""), item["id"]), reverse=True)
    return {"run": str(root), "revision": run_revision(path), "backups": backups}


def _validate_saved(path):
    source = load_video_run(str(path))[0]
    if read_json_object(Path(path) / "run.json").get("checkpoint"):
        from .video_checkpoint import load_checkpoint
        from .video_resume import plan_ranges

        data = load_checkpoint(str(path))
        counts = ([chunk.count for chunk in source.chunks] if hasattr(source, "chunks")
                  else [entry["count"] for entry in source._rvtools_run_entries])
        if counts != [count for _, count in plan_ranges(data.plan)[2]][:len(counts)]:
            raise ValueError("Saved backup media does not match its planned part boundaries.")


def _sync_saved_files(root):
    # Flush media and directory entries before the manifest can expose them.
    for directory, _, files in os.walk(root, topdown=False, followlinks=False):
        for name in files:
            path = Path(directory) / name
            if path.is_symlink():
                raise ValueError("Saved history files may not be symlinks.")
            with path.open("rb") as stream:
                os.fsync(stream.fileno())
        _fsync_directory(Path(directory))
    _fsync_directory(root.parent)


def _snapshot(root, current, action, revision):
    # The only mutable document in a finished run is run.json. Preserve its
    # selection of immutable files, even when it spans several older takes.
    for entry in current["chunks"]:
        _contained_file(root, entry["file"])
    if current.get("audio"):
        _contained_file(root, current["audio"]["file"])
    for key in ("workflow", "prompt"):
        if current.get(key):
            _contained_file(root, current[key])
    if current.get("checkpoint"):
        inputs = read_json_object(_contained_file(root, current["checkpoint"]))
        for name in inputs["images"]:
            _contained_file(root, name)
        if inputs.get("motion_source"):
            _contained_file(root, inputs["motion_source"])
        for key in ("audio", "conditioning_audio", "caption_audio"):
            if inputs.get(key):
                _contained_file(root, inputs[key]["file"])
    backup_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_") + uuid4().hex[:12]
    backups = _managed_folder(root, _BACKUPS)
    temporary = backups / f".pending-{backup_id}"
    temporary.mkdir()
    try:
        write_json_object(temporary / "run.json", {**current, "shared_media": True})
        write_json_object(temporary / "backup.json", {
            "format": "eclipse_run_backup", "version": 2, "revision": revision, **action})
        _sync_saved_files(temporary)
        os.replace(temporary, backups / backup_id)
        _fsync_directory(backups)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return backup_id


def _legacy_restore(root, folder, manifest):
    # Version 1 backups own local media. Rebase their paths without changing
    # the backup or materializing another set of files.
    def relative(name):
        return _contained_file(folder, name).relative_to(root).as_posix()

    for entry in manifest["chunks"]:
        entry["file"] = relative(entry["file"])
    if manifest.get("audio"):
        manifest["audio"]["file"] = relative(manifest["audio"]["file"])
    for key in ("workflow", "prompt"):
        if manifest.get(key):
            manifest[key] = relative(manifest[key])
    if manifest.get("checkpoint"):
        from .video_part_prompts import source_key

        value = read_json_object(_contained_file(folder, manifest["checkpoint"]))
        value["prompt_source_id"] = source_key(value)
        value["images"] = [relative(name) for name in value["images"]]
        if value.get("motion_source"):
            value["motion_source"] = relative(value["motion_source"])
        for name in ("audio", "conditioning_audio", "caption_audio"):
            if value.get(name):
                value[name]["file"] = relative(value[name]["file"])
        versions = _managed_folder(root, _VERSIONS)
        staged = Path(tempfile.mkdtemp(prefix="restore_", dir=versions))
        write_json_object(staged / "checkpoint.json", value)
        _sync_saved_files(staged)
        manifest["checkpoint"] = (staged / "checkpoint.json").relative_to(root).as_posix()


def _editable_root(run_path):
    root = manifest_path(str(run_path)).parent.resolve()
    if any(name in (_BACKUPS, _VERSIONS) for name in root.parts):
        raise ValueError("Backups are read-only. Restore the selected backup before updating this run.")
    return root


def commit_update(run_path, staged, expected_revision, *, part=None, restored_from=None):
    root = _editable_root(run_path)
    staged = Path(staged)
    if staged.is_symlink() or staged.parent.is_symlink() or staged != staged.resolve():
        raise ValueError("The replacement must be staged inside the selected run.")
    if restored_from:
        if not _BACKUP_ID.fullmatch(restored_from) or staged != root / _BACKUPS / restored_from:
            raise ValueError("Restore a backup from the selected run.")
    elif staged.parent != root / _VERSIONS:
        raise ValueError("The replacement must be staged inside the selected run.")
    _validate_saved(staged)
    manifest = read_json_object(staged / "run.json")
    shared = media_root(staged, manifest) == root
    manifest.pop("shared_media", None)
    if restored_from and shared:
        info = read_json_object(staged / "backup.json")
        if run_revision(root, manifest) != info.get("revision"):
            raise ValueError("The selected backup changed since it was saved.")
    if not restored_from:
        if not shared or type(part) is not int or not 1 <= part <= len(manifest["chunks"]):
            raise ValueError("Select one valid saved part to replace.")
        file = _contained_file(root, manifest["chunks"][part - 1]["file"])
        if not file.is_relative_to(staged):
            raise ValueError("The replacement media must belong to this take.")
        _sync_saved_files(staged)
    action = {"operation": "restore" if restored_from else "replace", "part": part,
              "restored_from": restored_from, "created_at": datetime.now(timezone.utc).isoformat()}
    with locked_path(root / ".history-transaction"):
        current = read_json_object(root / "run.json")
        if run_revision(root, current) != expected_revision:
            raise ValueError("The selected run changed while this operation was pending. Its current version is unchanged; reload it before retrying.")
        if not restored_from:
            if (len(current["chunks"]) != len(manifest["chunks"])
                    or current["frame_count"] != manifest["frame_count"]):
                raise ValueError("The replacement must preserve all other saved parts.")
            # Preserve the exact original entries, including legacy metadata.
            chunks = list(current["chunks"])
            chunks[part - 1] = manifest["chunks"][part - 1]
            manifest["chunks"] = chunks
        elif not shared:
            _legacy_restore(root, staged, manifest)
        backup_id = _snapshot(root, current, action, expected_revision)
        manifest["history"] = {"id": uuid4().hex, "backup": backup_id, **action}
        # Publish last. Readers holding the previous manifest still have all
        # of its immutable media and checkpoint files.
        write_json_object(root / "run.json", manifest)
    return manifest, backup_id


def update_directory(run_path):
    return _managed_folder(_editable_root(run_path), _VERSIONS)


def restore_backup(saved_run, backup, expected_revision):
    if backup is None or backup == CURRENT_VERSION:
        raise ValueError("Select a backup to restore first.")
    if not isinstance(expected_revision, str) or len(expected_revision) != 64:
        raise ValueError("Refresh the backup list before restoring.")
    active = selected_run_path(saved_run)
    source = selected_run_path(saved_run, backup)
    _, saved_backup = commit_update(active, source.parent, expected_revision, restored_from=backup)
    return {"run": str(active.parent), "restored": backup, "backup": saved_backup,
            "revision": run_revision(active)}
