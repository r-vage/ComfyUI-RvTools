# Trust-boundary, request parsing, and transactional maintenance helpers.

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path, PurePosixPath
from typing import Any

import folder_paths  # type: ignore

from ...runtime.logger import log
from .acquisition import _fsync_directory
from .integrity import invalidate_cache_entry, model_sidecars, verify
from .model_files import _identity, _legacy_sidecar_has_sibling_owner, replace_model_files
from .lifecycle import maintenance_if_idle
from .templates import TEMPLATE_DIR, load_template
from .validation import (
    ResolvedModelFile,
    ModelFileNotFoundError,
    resolve_model_file,
)

_LOG_PREFIX = "ModelLoaderEndpoints"

_ROLE_ALIASES = {
    "unet": "diffusion_models",
    "checkpoints": "checkpoints",
    "diffusion_models": "diffusion_models",
    "diffusion_models_gguf": "diffusion_models_gguf",
    "vae": "vae",
    "text_encoders": "text_encoders",
    "clip": "clip",
    "loras": "loras",
    "embeddings": "embeddings",
    "clip_vision": "clip_vision",
}
_MODEL_FIELDS = {
    "Standard Checkpoint": ("checkpoints", "ckpt_name", "model"),
    "UNet Model": ("diffusion_models", "unet_name", "model"),
    "Nunchaku Flux": ("diffusion_models", "nunchaku_name", "model"),
    "Nunchaku Qwen": ("diffusion_models", "qwen_name", "model"),
    "Nunchaku ZImage": ("diffusion_models", "zimage_name", "model"),
    "GGUF Model": ("diffusion_models_gguf", "gguf_name", "model_gguf"),
}


def require_json_boolean(
    payload: dict[str, Any],
    key: str,
    *,
    default: bool = False,
) -> bool:
    value = payload.get(key, default)
    if not isinstance(value, bool):
        raise TypeError(f"{key} must be true or false")
    return value


def resolve_role_target(role: str, filename: str) -> tuple[Path, Path, str]:
    folder_role = _ROLE_ALIASES.get(role, role)
    if folder_role not in folder_paths.folder_names_and_paths:
        raise ValueError("Unknown model folder role")
    if not isinstance(filename, str) or not filename or "\0" in filename or Path(filename).is_absolute():
        raise ValueError("Invalid model filename")
    normalized = filename.replace("\\", "/")
    if any(part in {"", ".", ".."} for part in Path(normalized).parts):
        raise ValueError("Unsafe model filename")
    full_path = folder_paths.get_full_path(folder_role, normalized)
    if not full_path:
        raise FileNotFoundError("Model file was not found")
    lexical = Path(full_path).absolute()
    for configured_root in folder_paths.get_folder_paths(folder_role):
        root_lexical = Path(configured_root).expanduser().absolute()
        try:
            relative = lexical.relative_to(root_lexical)
        except ValueError:
            continue
        current = root_lexical
        for part in relative.parts:
            current /= part
            if current.is_symlink():
                raise ValueError("Symlinked model targets are forbidden")
        root = root_lexical.resolve(strict=True)
        target = lexical.resolve(strict=True)
        try:
            relative_path = target.relative_to(root).as_posix()
        except ValueError as error:
            raise ValueError("Model target escapes its folder role") from error
        if not target.is_file():
            raise FileNotFoundError("Model target is not a regular file")
        return root, target, relative_path
    raise ValueError("Model target escapes its folder role")


def prepare_download_destination(
    root_dir: str | os.PathLike[str],
    *,
    requested_filename: str | None,
    resolved_filename: str,
    create_parents: bool = False,
) -> tuple[Path, Path, str]:
    # Inspection and queue validation may refer to a registered folder before its first download.
    root = Path(root_dir).expanduser().resolve(strict=create_parents)
    selected = requested_filename or Path(resolved_filename).name
    if not isinstance(selected, str) or not selected or "\0" in selected:
        raise ValueError("Invalid download filename")
    normalized = selected.replace("\\", "/")
    raw_parts = normalized.split("/")
    relative = PurePosixPath(normalized)
    if relative.is_absolute() or not raw_parts or any(part in {"", ".", ".."} for part in raw_parts):
        raise ValueError("Unsafe download filename")

    current = root
    for part in raw_parts[:-1]:
        candidate = current / part
        if candidate.is_symlink():
            raise ValueError("Symlinked download directories are forbidden")
        if candidate.exists():
            if not candidate.is_dir():
                raise ValueError("Download directory must be a non-symlink directory")
        elif create_parents:
            try:
                candidate.mkdir()
            except FileExistsError:
                if candidate.is_symlink() or not candidate.is_dir():
                    raise ValueError(
                        "Download directory must be a non-symlink directory",
                    ) from None
        current = candidate

    if current.is_symlink():
        raise ValueError("Symlinked download directories are forbidden")
    destination = current / raw_parts[-1]
    if destination.is_symlink():
        raise ValueError("Symlinked download destinations are forbidden")
    resolved_destination = destination.resolve(strict=False)
    try:
        resolved_destination.relative_to(root)
    except ValueError as error:
        raise ValueError("Download destination escapes its folder role") from error
    return root, resolved_destination, relative.as_posix()


def promote_verified_replacement(
    *,
    role: str,
    original_filename: str,
    replacement_filename: str,
    expected_sha256: str,
    cleanup_filenames: list[str] | None = None,
    prompt_queue=None,
) -> list[str]:
    with maintenance_if_idle(prompt_queue) as acquired:
        if not acquired:
            raise BlockingIOError("Prompt queue is active")
        root, replacement, replacement_relative = resolve_role_target(
            role,
            replacement_filename,
        )
        if (
            not isinstance(original_filename, str)
            or not original_filename
            or "\0" in original_filename
            or Path(original_filename).is_absolute()
        ):
            raise ValueError("Invalid promotion target")
        normalized_original = original_filename.replace("\\", "/")
        original_parts = Path(normalized_original).parts
        if any(part in {"", ".", ".."} for part in original_parts):
            raise ValueError("Unsafe promotion target")
        original = (root / normalized_original).absolute()
        if len(original_parts) == 1:
            original = replacement.parent / original_parts[0]
        if original.is_symlink() or original.parent.is_symlink():
            raise ValueError("Symlinked promotion targets are forbidden")
        original_resolved_parent = original.parent.resolve(strict=True)
        try:
            original_resolved_parent.relative_to(root)
        except ValueError as error:
            raise ValueError("Promotion target escapes its folder role") from error
        if original.parent != replacement.parent:
            raise ValueError("Replacement must share the original model directory") from None
        if original == replacement:
            raise ValueError("Replacement must differ from the original model")
        replacement_identity = _identity(replacement)
        result = verify(replacement, expected_sha256, on_mismatch="error")
        if result["status"] != "ok":
            raise ValueError("Replacement file failed integrity verification")

        cleanup_targets: list[Path] = []
        deleted: list[str] = []
        retry_match = re.fullmatch(
            rf"(.+)_([1-9][0-9]*){re.escape(replacement.suffix)}",
            replacement.name,
        )
        retry_prefix = retry_match.group(1) if retry_match else None
        for name in cleanup_filenames or []:
            if not isinstance(name, str):
                continue
            try:
                _cleanup_root, candidate, _cleanup_relative = resolve_role_target(
                    role,
                    name,
                )
            except (FileNotFoundError, ValueError):
                continue
            if candidate.parent != replacement.parent or retry_prefix is None:
                continue
            if (
                re.fullmatch(
                    rf"{re.escape(retry_prefix)}_[1-9][0-9]*{re.escape(replacement.suffix)}",
                    candidate.name,
                )
                is None
            ):
                continue
            if candidate in {original, replacement} or candidate in cleanup_targets:
                continue
            cleanup_targets.append(candidate)
            deleted.append(name.replace("\\", "/"))

        selected = ResolvedModelFile(_ROLE_ALIASES.get(role, role), replacement_relative, replacement, "model")
        replace_model_files(
            selected, original, original.relative_to(root).as_posix(), replacement_identity, cleanup_targets
        )
        invalidate_cache_entry(replacement)
        invalidate_cache_entry(original)
        log.msg(
            _LOG_PREFIX,
            f"Promoted verified replacement for {Path(replacement_relative).name}",
        )
        return deleted


def _deletable_integrity_sidecars(target: Path) -> tuple[Path, ...]:
    sidecars = [path for path in model_sidecars(target) if path.is_file() and not path.is_symlink()]

    legacy = target.with_suffix(".sha256")
    if (
        legacy not in sidecars
        and legacy.is_file()
        and not legacy.is_symlink()
        and not _legacy_sidecar_has_sibling_owner(target)
    ):
        sidecars.append(legacy)
    return tuple(sidecars)


def delete_template_transaction(
    name: str,
    *,
    delete_models: bool,
    prompt_queue=None,
) -> list[str]:
    with maintenance_if_idle(prompt_queue) as acquired:
        if not acquired:
            raise BlockingIOError("Prompt queue is active")
        config = load_template(name)
        if not config:
            raise FileNotFoundError("Template was not found")

        targets: list[Path] = []
        deleted_names: list[str] = []
        if delete_models:
            model_type = config.get("model_type", "Standard Checkpoint")
            selection = _MODEL_FIELDS.get(model_type)
            if selection:
                role, field, reference_type = selection
                filename = config.get(field)
                if isinstance(filename, str) and filename not in {"", "None"}:
                    try:
                        target = resolve_model_file(
                            role,
                            filename,
                            reference_type=reference_type,
                        ).path
                    except ModelFileNotFoundError as error:
                        sidecar_groups = [
                            sidecars
                            for candidate in error.candidate_paths
                            if (sidecars := _deletable_integrity_sidecars(candidate))
                        ]
                        if len(sidecar_groups) == 1:
                            targets.extend(sidecar_groups[0])
                        elif len(sidecar_groups) > 1:
                            log.warning(
                                _LOG_PREFIX,
                                "Preserved orphaned integrity sidecars because multiple configured model roots matched",
                            )
                    else:
                        targets.append(target)
                        deleted_names.append(filename)
                        targets.extend(_deletable_integrity_sidecars(target))

        template_target = Path(TEMPLATE_DIR) / f"{name}.json"
        if template_target.is_symlink() or not template_target.is_file():
            raise FileNotFoundError("Template was not found")
        targets.append(template_target)

        moved: list[tuple[Path, Path]] = []
        try:
            for target in targets:
                tombstone = target.with_name(f".{target.name}.rvtools-tombstone-{uuid.uuid4().hex}")
                os.replace(target, tombstone)
                moved.append((target, tombstone))
        except Exception:
            for target, tombstone in reversed(moved):
                if tombstone.exists() and not target.exists():
                    os.replace(tombstone, target)
            for directory in {target.parent for target, _tombstone in moved}:
                _fsync_directory(directory)
            raise

        for directory in {target.parent for target, _tombstone in moved}:
            _fsync_directory(directory)
        for _target, tombstone in moved:
            try:
                tombstone.unlink()
            except OSError as error:
                log.warning(_LOG_PREFIX, f"Could not remove tombstone: {type(error).__name__}")
        for directory in {target.parent for target, _tombstone in moved}:
            _fsync_directory(directory)
        return deleted_names
