"""Local language adapter selection. Only relative names cross the panel boundary."""

import hashlib
import math
import os
from dataclasses import dataclass
from pathlib import Path

from .text_encoders import file_signature

WEIGHTS = "adapter_model.safetensors"
CONFIG = "adapter_config.json"


def supported(entry):
    return entry.get("backend") in ("comfyui", "transformers") and entry.get("family") != "Florence"


def _roots():
    import folder_paths

    from .config_templates import get_llm_models_path

    return {
        "loras": [Path(root).resolve() for root in folder_paths.get_folder_paths("loras")],
        "LLM": [get_llm_models_path().resolve()],
    }


def _relative(name):
    if not isinstance(name, str) or len(name) > 4096 or ":" in name or "\x00" in name:
        raise ValueError("Choose a relative LoRA filename.")
    name = name.replace("\\", "/")
    if any(item in {"", ".", ".."} for item in name.split("/")):
        raise ValueError("Choose a relative LoRA filename.")
    return name


def discover():
    """Scan on demand, without opening checkpoints or following nested symlinks."""
    names = set()
    for role, roots in _roots().items():
        for root in roots:
            for directory, children, files in os.walk(root, followlinks=False):
                children[:] = [name for name in children if not name.startswith(".")]
                folder = Path(directory)
                peft = CONFIG in files and WEIGHTS in files
                if peft and folder != root and not any((folder / f).is_symlink() for f in (CONFIG, WEIGHTS)):
                    names.add(f"{role}/{folder.relative_to(root).as_posix()}/")
                if role == "loras":
                    for file in files:
                        if (
                            file.lower().endswith(".safetensors")
                            and not (folder / file).is_symlink()
                            and (file != WEIGHTS or CONFIG not in files)
                        ):
                            names.add(f"loras/{(folder / file).relative_to(root).as_posix()}")
    return sorted(names, key=str.casefold)


def _strength(value):
    if type(value) not in (int, float) or not -100 <= value <= 100 or not math.isfinite(value):
        raise ValueError("CLIP strength must be a finite number from -100 to 100.")
    return float(value)


def validate_rows(rows):
    if not isinstance(rows, list):
        raise TypeError("Expected an ordered list of LoRA rows.")
    for row in rows:
        if (
            not isinstance(row, dict)
            or set(row) != {"enabled", "name", "strength"}
            or type(row["enabled"]) is not bool
            or not isinstance(row["name"], str)
        ):
            raise ValueError("Invalid LoRA row.")
        if row["name"]:
            _relative(row["name"].removesuffix("/"))
        _strength(row["strength"])
    return rows


@dataclass(frozen=True)
class Adapter:
    weights: Path
    config: Path | None
    strength: float
    signature: tuple

    def check(self):
        if self.signature != _signature(self.weights, self.config):
            raise ValueError("A LoRA file changed during loading. Run the node again.")


def _signature(weights, config):
    return (file_signature(weights), file_signature(config) if config else None)


def _resolve(roots, name, strength):
    directory = name.endswith("/")
    role, _, relative = _relative(name.removesuffix("/")).partition("/")
    if (
        role not in roots
        or not relative
        or not directory
        and (role != "loras" or not relative.lower().endswith(".safetensors"))
    ):
        raise ValueError("Select a local safetensors file or PEFT directory.")
    for root in roots[role]:
        target = root / relative
        weights = target / WEIGHTS if directory else target
        config = target / CONFIG if directory else None
        if not weights.is_file():
            continue
        if not directory and weights.name == WEIGHTS and (weights.parent / CONFIG).is_file():
            config = weights.parent / CONFIG
        for path in (weights, config):
            if path is not None and (not path.is_file() or path.resolve() != path or not path.is_relative_to(root)):
                raise ValueError("LoRA resources must be regular files under a configured model folder.")
        return Adapter(weights, config, _strength(strength), _signature(weights, config))
    raise ValueError(f"Local LoRA is missing. Refresh the list and select {name} again.")


def _external(roots, stack):
    """Resolve the same typed LoRA stack used by the diffusion loader."""
    from ..models.diffusion import integrity
    from ..models.diffusion.lora_configuration import LoraConfigurationRequest, LoraStackEntry

    if not isinstance(stack, (list, tuple)):
        raise TypeError("Connect an RvTools LoRA Stack.")
    for entry in stack:
        if type(entry) is not LoraStackEntry:
            raise ValueError("Expected an RvTools LoRA Stack entry.")
        if entry.mode != "clip" or not entry.row.get("enabled") or not _strength(entry.row["clipStrength"]):
            continue
        request = LoraConfigurationRequest.parse(
            {
                "version": 1,
                "mode": entry.mode,
                "entries": [entry.row],
                "integrity": entry.integrity,
            }
        )
        key = entry.row["id"]
        selected = request.files[key]
        adapter = _resolve(roots, "loras/" + selected.relative_path, entry.row["clipStrength"])
        if selected.path.resolve() != adapter.weights:
            raise ValueError("The external LoRA resolved to a different file.")
        if entry.integrity != "off":
            metadata = {
                "reference_type": selected.reference_type,
                "folder_role": selected.role,
                "relative_path": selected.relative_path,
            }
            if entry.integrity == "sidecar":
                if integrity.sha256_for(selected.path, **metadata) is None:
                    raise ValueError("Cannot record the external LoRA digest.")
            else:
                expected = request.resources[key].get("sha256") or (integrity.read_expected(selected.path) or {}).get(
                    "sha256"
                )
                if (
                    not expected
                    or integrity.verify(selected.path, expected, on_mismatch="error", **metadata)["status"] != "ok"
                ):
                    raise ValueError("External LoRA verification failed.")
            adapter.check()
        yield adapter


def select(enabled, rows, stack=None):
    if not enabled:
        return ()
    roots = _roots()
    if stack is not None:
        return tuple(_external(roots, stack))
    return tuple(
        _resolve(roots, row["name"], row["strength"])
        for row in validate_rows(rows)
        if row["enabled"] and row["name"] and row["strength"]
    )


def identity(adapters):
    return (
        hashlib.sha256(repr([(item.signature, item.strength) for item in adapters]).encode()).hexdigest()
        if adapters
        else ""
    )
