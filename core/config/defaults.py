"""Install bundled files atomically. Track installed revisions outside the distribution."""

import hashlib
import os
import tempfile
from pathlib import Path

from ..runtime.logger import log
from ..storage.json_store import JsonStoreError, locked_path, read_json_object, update_json_object


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _install(root, key, expected, installed):
    relative = Path(key)
    if relative.is_absolute() or ".." in relative.parts or not relative.name:
        raise ValueError("Invalid default path")
    target = root / relative
    source = root / ".defaults" / (key + ".example")
    if target.is_symlink() or source.is_symlink() or not source.resolve().is_relative_to(root / ".defaults"):
        raise ValueError("Linked resource")
    if not target.resolve().is_relative_to(root):
        raise ValueError("Default would leave the installation")
    previous = installed.get(key)
    if previous == expected:
        return
    data = source.read_bytes()
    if _digest(data) != expected:
        raise ValueError("Bundled checksum mismatch")
    target.parent.mkdir(parents=True, exist_ok=True)
    with locked_path(target):
        if target.exists():
            if key in ("config.json", "docker_config.json") or not previous or _digest(target.read_bytes()) != previous:
                return
        elif previous:
            return  # Respect a deliberate deletion.
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as handle:
            temp = Path(handle.name)
            try:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
                handle.close()
                os.replace(temp, target)
            finally:
                temp.unlink(missing_ok=True)
        installed[key] = expected


def install_defaults(root: Path):
    root = root.resolve()
    manifest = read_json_object(root / ".defaults" / ".manifest.json")
    record = root / ".installed.json"
    if record.is_symlink():
        raise ValueError("Refusing to replace linked install record")

    def install(installed):
        for key, expected in manifest.items():
            try:
                _install(root, key, expected, installed)
            except (OSError, ValueError, JsonStoreError) as error:
                log.warning("Defaults", f"Could not install {key}: {error}")

    update_json_object(record, install, default={}, private=True)
