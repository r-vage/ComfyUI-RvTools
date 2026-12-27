# RvTools Server Endpoints
#
# Centralized REST API endpoints for all RvTools functionality:
# - Wildcard management (list, refresh, preview)
# - Config management (log_level, dev_mode)
# - Smart Prompt folder/file access

import asyncio
import os
import re
import stat
import sys
import threading
import time
from io import BytesIO
from pathlib import Path
from typing import Any

# Prevent shadowing of ComfyUI's top-level utils package by comfy/utils.py when nodes.py has been imported first.
if "utils" not in sys.modules:
    try:
        import utils  # type: ignore  # noqa: F401
    except ImportError:
        pass

import folder_paths  # type: ignore
from aiohttp import web  # type: ignore
from PIL import Image, ImageOps, UnidentifiedImageError  # type: ignore
from server import PromptServer  # type: ignore

from ...core.config.config_store import DEFAULT_NODE_DESIGN
from ...core.runtime.common import get_config_value, update_config_value, update_config_values
from ...core.runtime.logger import log
from ...core.security.network_security import read_stream_limited
from ...core.ui.node_designs import available_node_design, load_node_designs, valid_design_id
from ...core.security.request_security import global_mutation_denial, read_json_object_request
from ...core.ui.theme_editor import register_theme_editor_routes
from ...core.text.wildcard_engine import get_wildcard_list, wildcard_load

# Inline pattern to avoid regex_patterns dependency
RE_LEADING_NUMBERS = re.compile(r"^\d+[._-]*", re.IGNORECASE)

# Module-level storage for wildcard path (set by WildcardEndpoints)
_wildcard_path: str | None = None

# Debounce repeat /rvtools/reload_all calls — multiple RvTools extensions
# can request a shared library refresh in quick succession.
_RELOAD_ALL_DEBOUNCE_S = 2.0
_last_reload_all_ts: float = 0.0
_last_reload_all_result: dict[str, Any] | None = None
_MAX_IMAGE_BYTES = 100 * 1024 * 1024
_IMAGE_UPLOAD_LOCK = threading.Lock()
_LOAD_IMAGE_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
    ".gif",
    ".tiff",
    ".tif",
}
_LOAD_IMAGE_THUMBNAIL_SIZE = (192, 192)
_LOAD_IMAGE_THUMBNAIL_QUALITY = 80
# Detect ComfyUI native dynamic VRAM:
# 0.18.x: ModelPatcher gained 'model_mmap_residency'
# 0.23.0+: ModelPatcherDynamic subclass (is_dynamic() returns True) replaces that attribute
try:
    import comfy.model_patcher as _mp  # type: ignore

    _HAS_NATIVE_DYNAMIC_VRAM = hasattr(_mp, "ModelPatcherDynamic") or hasattr(  # 0.23.0+
        _mp.ModelPatcher, "model_mmap_residency"
    )  # 0.18.x
except Exception:  # noqa: BLE001 - optional ComfyUI compatibility probe
    _HAS_NATIVE_DYNAMIC_VRAM = False


def _prompt_folder_entries(folder=None):
    """Serve the same installed text files as the Smart Prompt editor."""
    from ...core.text import smart_prompt

    def order(row):
        number, _, _ = row["name"].partition("_")
        return int(number) if number.isdecimal() else float("inf")

    result = {}
    for entry in smart_prompt.catalog()["folders"]:
        name = entry["id"]
        if "/" in name or (folder is not None and name != folder):
            continue
        label = RE_LEADING_NUMBERS.sub("", name)
        for row in sorted(entry["files"], key=order):
            text = RE_LEADING_NUMBERS.sub("", row["name"]).replace("_", " ")
            display = f"{label} {text}"
            if folder is None:
                result[display] = name
            else:
                try:
                    result[display] = smart_prompt.read_file(row["id"])["options"]
                except (OSError, ValueError):
                    result[display] = []
    return result


def _matches_upload(path: Path, data: bytes) -> bool:
    # Compare the complete file, including animation frames and generation metadata.
    # The input root is already resolved. Never reuse a link or a special file.
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size != len(data) or path.resolve(strict=True) != path:
            return False
        flags = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with open(path, "rb", opener=lambda name, mode: os.open(name, mode | flags)) as handle:
            if not os.path.samestat(info, os.fstat(handle.fileno())):
                return False
            block = 256 * 1024
            for offset in range(0, len(data), block):
                if handle.read(block) != data[offset : offset + block]:
                    return False
            current = path.lstat()
            return (
                os.path.samestat(info, current)
                and info.st_mtime_ns == current.st_mtime_ns
                and info.st_size == current.st_size
                and not handle.read(1)
            )
    except (OSError, RuntimeError):
        return False


def _upload_candidates(root: Path, filename: str):
    # Browsers send only the basename, even for files dragged from a subfolder.
    # Try the direct path before listing anything. Prefer exact names to copies.
    yield root / filename
    stem, suffix = os.path.splitext(filename)
    numbered = re.compile(re.escape(stem) + r" \([1-9][0-9]*\)" + re.escape(suffix))
    copies = []
    for folder, subdirs, files in os.walk(root):
        # A literal backslash would be interpreted as a path separator by the loader.
        subdirs[:] = sorted(name for name in subdirs if "\\" not in name)
        directory = Path(folder)
        if directory == root:
            copies = [name for name in files if numbered.fullmatch(name)]
        elif filename in files:
            yield directory / filename
    for name in sorted(copies, key=lambda value: (len(value), value)):
        yield root / name


def _save_uploaded_image(input_dir: str, filename: str, data: bytes) -> tuple[str, bool]:
    # Keep a concurrent drop from comparing against a partially written image.
    root = Path(input_dir).resolve()
    with _IMAGE_UPLOAD_LOCK:
        for candidate in _upload_candidates(root, filename):
            if _matches_upload(candidate, data):
                return candidate.relative_to(root).as_posix(), True
        return _write_new_image(root, filename, data), False


def _write_new_image(root: Path, filename: str, data: bytes) -> str:
    # Reserve a name in the same operation that opens it. An existence check
    # followed by write_bytes can overwrite another upload (or follow a link).
    stem, suffix = os.path.splitext(filename)
    counter = 0
    while True:
        name = filename if counter == 0 else f"{stem} ({counter}){suffix}"
        destination = root / name
        try:
            handle = destination.open("xb")
        except FileExistsError:
            counter += 1
            continue
        try:
            with handle:
                handle.write(data)
        except OSError:
            destination.unlink(missing_ok=True)
            raise
        return name


def _resolve_load_image_path(filename: str, subfolder: str, source_type: str) -> str:
    # Resolve the same input/output tuple used by ComfyUI's /view endpoint while
    # keeping every thumbnail read inside its selected base directory.
    if source_type not in {"input", "output"}:
        raise ValueError("Invalid image type")
    if not filename or filename in {".", ".."} or "\x00" in filename or "/" in filename or "\\" in filename:
        raise ValueError("Invalid filename")
    if os.path.splitext(filename)[1].lower() not in _LOAD_IMAGE_EXTENSIONS:
        raise ValueError("Unsupported image format")

    normalized_subfolder = subfolder
    if "\x00" in normalized_subfolder or "\\" in normalized_subfolder:
        raise ValueError("Invalid subfolder")
    parts = normalized_subfolder.split("/") if normalized_subfolder else []
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("Invalid subfolder")

    base_dir = folder_paths.get_input_directory() if source_type == "input" else folder_paths.get_output_directory()
    real_base = os.path.realpath(base_dir)
    real_path = os.path.realpath(os.path.join(real_base, *parts, filename))
    try:
        if os.path.commonpath((real_base, real_path)) != real_base:
            raise ValueError("Invalid image path")
    except ValueError as error:
        raise ValueError("Invalid image path") from error
    return real_path


def _render_load_image_thumbnail(image_path: str) -> bytes:
    # Decode and resize in a worker thread. copy() fixes the selected initial
    # frame before the source container is closed, including animated formats.
    with Image.open(image_path) as source_image:
        source_image.seek(0)
        frame = ImageOps.exif_transpose(source_image.copy())
        frame.thumbnail(_LOAD_IMAGE_THUMBNAIL_SIZE, Image.Resampling.LANCZOS)
        if "A" in frame.getbands() or "transparency" in frame.info:
            frame = frame.convert("RGBA")
        else:
            frame = frame.convert("RGB")
        output = BytesIO()
        frame.save(
            output,
            format="WEBP",
            quality=_LOAD_IMAGE_THUMBNAIL_QUALITY,
            save_all=False,
        )
        return output.getvalue()


class WildcardEndpoints:
    # Manages wildcard server endpoints.

    def __init__(self, wildcard_path: str | None = None):
        # nitialize endpoints.
        #
        # Args:
        #     wildcard_path: Path to wildcard directory. If None, uses default.
        global _wildcard_path

        if wildcard_path is None:
            wildcard_path = str(Path(__file__).resolve().parents[2] / "wildcards")

        self.wildcard_path = wildcard_path
        _wildcard_path = wildcard_path  # Store at module level for reload_all

        # Load wildcards on initialization
        log.debug("Wildcard", f"Loading wildcards from: {wildcard_path}")
        wildcard_load(wildcard_path)

        self._register_endpoints()

    def _register_endpoints(self):
        # Register all endpoints with PromptServer.

        # ==================== CONFIG ====================

        @PromptServer.instance.routes.get("/rvtools/config/log_level")
        async def get_log_level(request):
            # GET /rvtools/config/log_level
            #
            # Returns current log level from config.json
            log_level = get_config_value("log_level", "info")
            return web.json_response({"log_level": log_level})

        @PromptServer.instance.routes.post("/rvtools/config/log_level")
        async def set_log_level(request):
            # POST /rvtools/config/log_level
            #
            # Updates log level in config.json
            # Body: {"log_level": "error|warning|info|debug"}
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await read_json_object_request(request)
                log_level = data.get("log_level", "").lower()

                # Validate log level
                valid_levels = ["error", "warning", "info", "debug"]
                if log_level not in valid_levels:
                    return web.json_response(
                        {
                            "success": False,
                            "error": f"Invalid log level. Must be one of: {', '.join(valid_levels)}",
                        },
                        status=400,
                    )

                # Update config
                success = update_config_value("log_level", log_level)

                if success:
                    # Reload logger config
                    from ...core.runtime.logger import log

                    log._reload_config()
                    return web.json_response({"success": True, "log_level": log_level})
                else:
                    return web.json_response(
                        {"success": False, "error": "Failed to update config"},
                        status=500,
                    )
            except web.HTTPException:
                raise
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("Config", f"Log-level update failed: {type(e).__name__}")
                return web.json_response({"success": False, "error": "Config update failed"}, status=500)

        @PromptServer.instance.routes.get("/rvtools/themes")
        async def get_node_designs(_request):
            return web.json_response(load_node_designs(), headers={"Cache-Control": "no-store"})

        register_theme_editor_routes(PromptServer.instance.routes)

        @PromptServer.instance.routes.get("/rvtools/config/all")
        async def get_all_config(request):
            # GET /rvtools/config/all
            #
            # Returns current RvTools settings.
            node_design = get_config_value("node_design")
            return web.json_response(
                {
                    "log_level": get_config_value("log_level", "info"),
                    "use_sliders": get_config_value("use_sliders", False),
                    "theme_regular_nodes": get_config_value("theme_regular_nodes", False),
                    "theme_groups": get_config_value("theme_groups", False),
                    "theme_manual_colors": get_config_value("theme_manual_colors", False) is True,
                    "node_design": node_design if valid_design_id(node_design) else DEFAULT_NODE_DESIGN,
                    "has_native_dynamic_vram": _HAS_NATIVE_DYNAMIC_VRAM,
                }
            )

        @PromptServer.instance.routes.post("/rvtools/config/update")
        async def update_config(request):
            # POST /rvtools/config/update
            #
            # Updates multiple config values at once
            # Body: {"key": value, ...}
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await read_json_object_request(request)

                # Validate and update each key
                valid_keys = [
                    "log_level",
                    "use_sliders",
                    "theme_manual_colors",
                    "theme_regular_nodes",
                    "theme_groups",
                    "node_design",
                ]
                updated = {}

                for key, value in data.items():
                    if key not in valid_keys:
                        continue

                    # Type validation
                    if key == "log_level" and (
                        not isinstance(value, str)
                        or value
                        not in [
                            "error",
                            "warning",
                            "info",
                            "debug",
                        ]
                    ):
                        return web.json_response(
                            {
                                "success": False,
                                "error": "log_level must be one of: error, warning, info, debug",
                            },
                            status=400,
                        )
                    elif key in (
                        "use_sliders",
                        "theme_manual_colors",
                        "theme_regular_nodes",
                        "theme_groups",
                    ) and not isinstance(value, bool):
                        return web.json_response(
                            {
                                "success": False,
                                "error": f"{key} must be true or false",
                            },
                            status=400,
                        )
                    elif key == "node_design" and (not available_node_design(value)):
                        return web.json_response(
                            {"success": False, "error": "Select an available node design"},
                            status=400,
                        )

                    updated[key] = value

                if updated and not update_config_values(updated):
                    return web.json_response(
                        {"success": False, "error": "Failed to update config"},
                        status=500,
                    )

                return web.json_response({"success": True, "updated": updated})
            except web.HTTPException:
                raise
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("Config", f"Config update failed: {type(e).__name__}")
                return web.json_response({"success": False, "error": "Config update failed"}, status=500)

        # ==================== WILDCARDS ====================

        @PromptServer.instance.routes.post("/rvtools/wildcards/preview")
        async def handle_preview_wildcards(request):
            from ...core.text.wildcard_configuration import MAX_CONFIG_BYTES, generate

            body = await read_json_object_request(request, max_bytes=MAX_CONFIG_BYTES)
            if set(body) != {"configuration"}:
                return web.json_response({"success": False, "error": "Expected a wildcard configuration."}, status=400)
            try:
                # Preview uses the displayed seed. Only queueing resolves random
                # seeds or advances local controls; upstream sockets run normally.
                text, _lines, seed = generate(body["configuration"], preview=True)
                return web.json_response(
                    {"success": True, "text": text, "seed": str(seed) if seed is not None else None}
                )
            except (TypeError, ValueError, OverflowError) as error:
                return web.json_response({"success": False, "error": str(error)}, status=400)

        @PromptServer.instance.routes.get("/rvtools/wildcards/list")
        async def handle_get_wildcard_list(request):
            # GET /rvtools/wildcards/list
            #
            # Returns:
            #     JSON list of available wildcards in format: ['__keyword1__', '__keyword2__', ...]
            try:
                wildcard_list = get_wildcard_list()
                return web.json_response(wildcard_list)
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("Wildcard", f"Error getting wildcard list: {e}")
                return web.json_response([])

        @PromptServer.instance.routes.get("/rvtools/wildcards/refresh")
        async def handle_refresh_wildcards(request):
            # GET /rvtools/wildcards/refresh
            #
            # Reloads wildcards from disk. Useful for discovering newly added wildcard files.
            #
            # Returns:
            #     JSON with success status and count of loaded wildcards
            try:
                wildcard_load(self.wildcard_path)
                wildcard_list = get_wildcard_list()

                return web.json_response(
                    {
                        "success": True,
                        "message": f"Loaded {len(wildcard_list)} wildcard groups",
                        "count": len(wildcard_list),
                    }
                )
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("Wildcard", f"Error refreshing wildcards: {e}")
                return web.json_response({"success": False, "message": str(e), "count": 0})

        log.debug("Wildcard", "Registered server endpoints")


class SmartPromptEndpoints:
    # The new editor uses the same prompts/ library as execution.

    def __init__(self):
        from ...core.text import smart_prompt
        from ...core.storage.json_store import JsonStoreError

        async def respond(operation, *args):
            try:
                result = await asyncio.to_thread(operation, *args)
                return web.json_response(result, headers={"Cache-Control": "no-store"})
            except smart_prompt.PromptFileConflict as error:
                return web.json_response({"error": str(error)}, status=409)
            except FileNotFoundError as error:
                return web.json_response({"error": str(error)}, status=404)
            except (TypeError, ValueError) as error:
                return web.json_response({"error": str(error)}, status=400)
            except (OSError, JsonStoreError):
                return web.json_response({"error": "Could not access the prompt library."}, status=500)

        @PromptServer.instance.routes.get("/rvtools/smart_prompt/catalog")
        async def prompt_catalog(_request):
            return await respond(smart_prompt.catalog)

        @PromptServer.instance.routes.get("/rvtools/smart_prompt/file")
        async def prompt_file(request):
            return await respond(smart_prompt.read_file, request.query.get("path"))

        @PromptServer.instance.routes.post("/rvtools/smart_prompt/file")
        async def save_prompt_file(request):
            denied = global_mutation_denial(request)
            if denied is not None:
                return denied
            data = await read_json_object_request(request, max_bytes=smart_prompt.MAX_FILE_BYTES * 6 + 4096)
            if set(data) != {"path", "content", "revision"}:
                return web.json_response({"error": "Expected a prompt path, content and revision."}, status=400)
            return await respond(smart_prompt.save_file, data["path"], data["content"], data["revision"])


class SamplerPresetEndpoints:
    # Presets are explicit editor actions; execution uses the node's saved settings.

    def __init__(self):
        from ...core.sampling import sampler_presets
        from ...core.storage.json_store import JsonStoreError

        async def respond(operation, *args):
            try:
                result = await asyncio.to_thread(operation, *args)
                return web.json_response(result, headers={"Cache-Control": "no-store"})
            except FileExistsError as error:
                return web.json_response({"error": str(error)}, status=409)
            except FileNotFoundError:
                return web.json_response({"error": "Sampler preset does not exist."}, status=404)
            except (TypeError, ValueError, JsonStoreError):
                return web.json_response(
                    {
                        "error": "Invalid sampler preset, name, or existing file. Check the settings and choose a valid preset name."
                    },
                    status=400,
                )
            except OSError:
                return web.json_response({"error": "Could not access the sampler preset library."}, status=500)

        def save(name, preset, overwrite):
            sampler_presets.save_preset(name, preset, overwrite=overwrite)
            return {"presets": sampler_presets.list_presets()}

        def delete(name):
            sampler_presets.delete_preset(name)
            return {"presets": sampler_presets.list_presets()}

        @PromptServer.instance.routes.get("/rvtools/sampler/presets")
        async def sampler_preset_list(_request):
            return await respond(lambda: {"presets": sampler_presets.list_presets()})

        @PromptServer.instance.routes.get("/rvtools/sampler/preset")
        async def sampler_preset_load(request):
            return await respond(sampler_presets.load_preset, request.query.get("name", ""))

        @PromptServer.instance.routes.post("/rvtools/sampler/preset")
        async def sampler_preset_save(request):
            denied = global_mutation_denial(request)
            if denied is not None:
                return denied
            data = await read_json_object_request(request)
            if set(data) != {"name", "preset", "overwrite"}:
                return web.json_response(
                    {"error": "Expected a preset name, settings and overwrite choice."}, status=400
                )
            return await respond(save, data["name"], data["preset"], data["overwrite"])

        @PromptServer.instance.routes.post("/rvtools/sampler/preset/delete")
        async def sampler_preset_delete(request):
            denied = global_mutation_denial(request)
            if denied is not None:
                return denied
            data = await read_json_object_request(request)
            if set(data) != {"name"}:
                return web.json_response({"error": "Expected a preset name."}, status=400)
            return await respond(delete, data["name"])


class RvToolsRuntimeEndpoints:
    # RvTools reload and Smart Prompt endpoints.

    def __init__(self):
        self._register_endpoints()

    def _register_endpoints(self):
        # ==================== RELOAD ALL ====================

        @PromptServer.instance.routes.get("/rvtools/reload_all")
        async def reload_all_configs(request):
            # GET /rvtools/reload_all
            #
            # Reloads ALL RvTools configs and caches from disk:
            # - Config (invalidate cache + reload logger)
            # - Wildcards
            # - Styles
            global _last_reload_all_ts, _last_reload_all_result
            now = time.monotonic()
            if _last_reload_all_result is not None and (now - _last_reload_all_ts) < _RELOAD_ALL_DEBOUNCE_S:
                return web.json_response({**_last_reload_all_result, "debounced": True})

            results: dict = {"success": True, "reloaded": []}

            # 1. Invalidate config cache and reload logger
            try:
                from ...core.runtime.common import invalidate_config_cache

                invalidate_config_cache()
                from ...core.runtime.logger import log as _log

                _log._reload_config()
                results["reloaded"].append("Config (cache invalidated, log level reloaded)")
            except Exception as e:  # noqa: BLE001 - optional reload boundary
                results["config_error"] = str(e)

            # 2. Reload wildcards
            try:
                from ...core.text.wildcard_engine import get_wildcard_list, wildcard_load

                if _wildcard_path:
                    wildcard_load(_wildcard_path)
                    wc_count = len(get_wildcard_list())
                    results["reloaded"].append(f"Wildcards ({wc_count} groups)")
                    results["wildcards"] = {"count": wc_count}
                else:
                    results["wildcards_error"] = "Wildcard path not initialized"
            except Exception as e:  # noqa: BLE001 - optional reload boundary
                results["wildcards_error"] = str(e)

            # 3. Reload styles
            try:
                from ...core.text.styles import reload_styles as core_reload_styles

                style_result = core_reload_styles()
                if style_result.get("success"):
                    results["reloaded"].append(f"Styles ({style_result.get('total_styles', 0)} styles)")
                    results["styles"] = style_result
                else:
                    results["styles_error"] = style_result.get("error")
            except Exception as e:  # noqa: BLE001 - optional reload boundary
                results["styles_error"] = str(e)

            _last_reload_all_ts = time.monotonic()
            _last_reload_all_result = results
            return web.json_response(results)

        # ==================== SMART PROMPT / FOLDER FILES ====================

        @PromptServer.instance.routes.get("/rvtools/folder_files/{folder}")
        async def get_folder_files(request):
            # Get files from a smart prompt folder.
            folder = request.match_info.get("folder", "")
            if not folder:
                return web.json_response({})

            return web.json_response(await asyncio.to_thread(_prompt_folder_entries, folder))

        @PromptServer.instance.routes.get("/rvtools/widget_folder_mapping")
        async def get_widget_folder_mapping(request):
            return web.json_response(await asyncio.to_thread(_prompt_folder_entries))

        log.debug("", "Registered template and config endpoints")


class LoadFilesEndpoints:
    # Catalog and refresh for the structured folder/file loader.

    def __init__(self):
        self._register_endpoints()

    def _register_endpoints(self):
        @PromptServer.instance.routes.post("/rvtools/load_files/catalog")
        async def files_catalog(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            data = await read_json_object_request(request)
            from ...core.image.image_loader_configuration import validate_files
            from ...core.image.image_loading import catalog

            try:
                config = validate_files(data.get("configuration"))
                refresh = data.get("refresh", False)
                if type(refresh) is not bool:
                    raise ValueError("Refresh must be a boolean.")
                sources, total, folders = await asyncio.to_thread(catalog, config, refresh)
                return web.json_response(
                    {"total": total, "files": len(sources), "folders": folders}, headers={"Cache-Control": "no-store"}
                )
            except (ValueError, TypeError, OSError) as error:
                return web.json_response({"error": str(error)}, status=400)

        log.debug("LoadFiles", "Registered folder/file catalog endpoint")


class LoadImageEndpoints:
    # Image browser listing, thumbnails, upload and deletion.

    def __init__(self):
        self._register_endpoints()

    def _register_endpoints(self):

        @PromptServer.instance.routes.get("/rvtools/load_image/metadata")
        async def image_metadata_endpoint(request):
            from ...core.image.image_metadata import read_generation_metadata

            try:
                image_path = _resolve_load_image_path(
                    request.query.get("filename", ""),
                    request.query.get("subfolder", ""),
                    request.query.get("type", ""),
                )
                values = await asyncio.to_thread(read_generation_metadata, image_path)
            except FileNotFoundError:
                return web.json_response({"error": "Image not found"}, status=404)
            except (OSError, UnidentifiedImageError, ValueError, TypeError, RecursionError):
                return web.json_response({"error": "Image metadata could not be read"}, status=400)
            return web.json_response({"values": values}, headers={"Cache-Control": "no-store"})

        @PromptServer.instance.routes.post("/rvtools/load_image/delete")
        async def delete_image_endpoint(request):
            # POST /rvtools/load_image/delete
            #
            # Deletes an image from the ComfyUI input or output folder.
            # Request body: {"filename": "image.png", "folder": "input"|"output"}
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await read_json_object_request(request)
                filename = data.get("filename", "")
                folder = data.get("folder", "input")
                if not isinstance(filename, str) or not isinstance(folder, str):
                    return web.json_response(
                        {"success": False, "error": "Filename and folder must be strings"}, status=400
                    )
                folder = folder.strip()

                # Deletion must target the exact path shown in the picker.
                if not filename.strip():
                    return web.json_response({"success": False, "error": "Filename is required"}, status=400)
                if folder not in ("input", "output"):
                    return web.json_response({"success": False, "error": "Invalid folder"}, status=400)

                # Block path traversal and null bytes
                if ".." in filename or "\\" in filename or "\x00" in filename:
                    log.warning("LoadImage", f"Blocked path traversal attempt: {filename}")
                    return web.json_response({"success": False, "error": "Invalid filename"}, status=400)

                base_dir = (
                    folder_paths.get_input_directory() if folder == "input" else folder_paths.get_output_directory()
                )
                filepath = os.path.join(base_dir, filename)

                # Verify the resolved path is still inside the base directory
                real_base = os.path.realpath(base_dir)
                real_file = os.path.realpath(filepath)
                if not real_file.startswith(real_base + os.sep) and real_file != real_base:
                    log.warning("LoadImage", f"Blocked path escape attempt: {filename}")
                    return web.json_response({"success": False, "error": "Invalid filename"}, status=400)

                if not os.path.isfile(filepath):
                    return web.json_response({"success": False, "error": "File not found"}, status=404)

                os.remove(filepath)
                log.msg(
                    "LoadImage",
                    f"\u2713 Deleted image '{filename}' from {folder} folder",
                )
                return web.json_response({"success": True})
            except web.HTTPException:
                raise
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("LoadImage", f"Error deleting image: {e}")
                return web.json_response({"success": False, "error": str(e)}, status=500)

        @PromptServer.instance.routes.get("/rvtools/load_image/list")
        async def list_input_images_endpoint(request):
            # GET /rvtools/load_image/list
            #
            # Returns an up-to-date list of images in the ComfyUI input folder
            # (including subfolders), sorted alphabetically.
            _img_exts = {
                ".png",
                ".jpg",
                ".jpeg",
                ".webp",
                ".bmp",
                ".gif",
                ".tiff",
                ".tif",
            }
            try:
                input_dir = folder_paths.get_input_directory()
                results = []
                for root, _dirs, filenames in os.walk(input_dir):
                    for f in filenames:
                        if os.path.splitext(f)[1].lower() not in _img_exts:
                            continue
                        full = os.path.join(root, f)
                        if not os.path.isfile(full):
                            continue
                        rel = os.path.relpath(full, input_dir).replace(os.sep, "/")
                        if "\\" in rel:  # A literal backslash cannot address an image in the picker.
                            continue
                        results.append(rel)
                files = sorted(results)
                return web.json_response({"success": True, "files": files})
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("LoadImage", f"Error listing images: {e}")
                return web.json_response({"success": False, "error": str(e)}, status=500)

        @PromptServer.instance.routes.get("/rvtools/load_image/list_output")
        async def list_output_images_endpoint(request):
            # GET /rvtools/load_image/list_output
            #
            # Returns image files in the ComfyUI output folder (including subfolders),
            # sorted by modification time descending (newest first).
            _img_exts = {
                ".png",
                ".jpg",
                ".jpeg",
                ".webp",
                ".bmp",
                ".gif",
                ".tiff",
                ".tif",
            }
            try:
                output_dir = folder_paths.get_output_directory()
                results = []
                for root, _dirs, filenames in os.walk(output_dir):
                    for f in filenames:
                        if os.path.splitext(f)[1].lower() not in _img_exts:
                            continue
                        full = os.path.join(root, f)
                        if not os.path.isfile(full):
                            continue
                        rel = os.path.relpath(full, output_dir).replace(os.sep, "/")
                        if "\\" in rel:
                            continue
                        try:
                            mtime = os.path.getmtime(full)
                        except Exception:  # noqa: BLE001 - cache cleanup is best effort
                            mtime = 0
                        results.append((rel, mtime))
                results.sort(key=lambda x: x[1], reverse=True)
                files = [r[0] for r in results]
                return web.json_response({"success": True, "files": files})
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("LoadImage", f"Error listing output images: {e}")
                return web.json_response({"success": False, "error": str(e)}, status=500)

        @PromptServer.instance.routes.get("/rvtools/load_image/thumbnail")
        async def load_image_thumbnail_endpoint(request):
            # GET /rvtools/load_image/thumbnail
            #
            # Returns a static, bounded picker thumbnail for an input/output image.
            # Animated sources deliberately contribute only their initial frame.
            filename = request.query.get("filename", "")
            subfolder = request.query.get("subfolder", "")
            source_type = request.query.get("type", "").strip()
            try:
                image_path = _resolve_load_image_path(
                    filename,
                    subfolder,
                    source_type,
                )
            except ValueError as error:
                return web.json_response({"error": str(error)}, status=400)

            if not os.path.isfile(image_path):
                return web.json_response({"error": "Image not found"}, status=404)

            try:
                thumbnail = await asyncio.to_thread(
                    _render_load_image_thumbnail,
                    image_path,
                )
            except FileNotFoundError:
                return web.json_response({"error": "Image not found"}, status=404)
            except (OSError, UnidentifiedImageError, ValueError):
                return web.json_response(
                    {"error": "Image could not be decoded"},
                    status=422,
                )
            except Exception as error:  # noqa: BLE001 - endpoint boundary
                log.error(
                    "LoadImage",
                    f"Thumbnail generation failed: {type(error).__name__}",
                )
                return web.json_response(
                    {"error": "Thumbnail generation failed"},
                    status=500,
                )

            return web.Response(
                body=thumbnail,
                content_type="image/webp",
                headers={"Cache-Control": "no-store"},
            )

        log.debug("LoadImage", "Registered Load Image endpoints")

        @PromptServer.instance.routes.post("/rvtools/load_image/upload")
        async def upload_images_endpoint(request):
            # POST /rvtools/load_image/upload (multipart/form-data)
            #
            # Return selected input paths in drop order, reusing byte-identical files.
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            saved = []
            reused = 0
            errors = []
            try:
                reader = await request.multipart()
                input_dir = folder_paths.get_input_directory()

                async for part in reader:
                    if part.name != "images":
                        await read_stream_limited(part, _MAX_IMAGE_BYTES, collect=False)
                        continue

                    original_name = part.filename or ""
                    # Sanitize filename
                    safe_name = os.path.basename(original_name).strip()
                    if not safe_name or ".." in safe_name or "\x00" in safe_name or "\\" in safe_name:
                        errors.append(f"Invalid filename: {original_name}")
                        await read_stream_limited(part, _MAX_IMAGE_BYTES, collect=False)
                        continue

                    ext = os.path.splitext(safe_name)[1].lower()
                    if ext not in _LOAD_IMAGE_EXTENSIONS:
                        errors.append(f"Unsupported format: {safe_name}")
                        await read_stream_limited(part, _MAX_IMAGE_BYTES, collect=False)
                        continue

                    # Read file data in bounded chunks. Do not trust multipart
                    # headers to enforce the per-file limit.
                    data = await read_stream_limited(part, _MAX_IMAGE_BYTES)
                    if not data:
                        errors.append(f"Empty file: {safe_name}")
                        continue

                    final_name, existing = await asyncio.to_thread(_save_uploaded_image, input_dir, safe_name, data)

                    saved.append(final_name)
                    reused += existing
                    action = "Reused" if existing else "Uploaded"
                    log.msg("LoadImage", f"\u2713 {action} '{final_name}' in input folder")

                return web.json_response({"success": True, "files": saved, "errors": errors, "reused": reused})
            except ValueError as e:
                log.warning("LoadImage", f"Rejected oversized upload: {e}")
                return web.json_response(
                    {
                        "success": False,
                        "error": "File too large (max 100MB per image)",
                        "files": saved,
                    },
                    status=413,
                )
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("LoadImage", f"Error uploading images: {e}")
                return web.json_response({"success": False, "error": str(e), "files": saved}, status=500)


class PromptStylerEndpoints:
    # Manages Prompt Styler server endpoints.

    def __init__(self):
        self._register_endpoints()

    def _register_endpoints(self):
        @PromptServer.instance.routes.get("/rvtools/prompt_styler/styles/{mode}")
        async def get_styles_for_mode(request):
            # GET /rvtools/prompt_styler/styles/{mode}
            #
            # Returns styles for the specified mode (tag_based or natural_language).
            mode = "unknown"
            try:
                mode = request.match_info.get("mode", "tag_based")

                # Import from core styles module
                from ...core.text.styles import get_styles_for_mode as core_get_styles_for_mode

                # Get styles for the requested mode
                styles = core_get_styles_for_mode(mode)

                return web.json_response({"mode": mode, "styles": styles, "count": len(styles)})
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("PromptStyler", f"Error getting styles for mode {mode}: {e}")
                return web.json_response({"error": str(e), "styles": []}, status=500)

        @PromptServer.instance.routes.get("/rvtools/prompt_styler/reload")
        async def reload_styles(request):
            # GET /rvtools/prompt_styler/reload
            #
            # Reloads styles from disk. Useful for discovering newly added style files.
            try:
                from ...core.text.styles import reload_styles as core_reload_styles

                result = core_reload_styles()
                log.msg("PromptStyler", f"Reloaded styles: {result['total_styles']} total")
                return web.json_response(result)
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("PromptStyler", f"Error reloading styles: {e}")
                return web.json_response({"success": False, "error": str(e)}, status=500)

        log.debug("PromptStyler", "Registered style endpoints")


def initialize_endpoints(wildcard_path: str | None = None):
    # Initialize all RvTools server endpoints.
    #
    # Args:
    #     wildcard_path: Path to wildcard directory. If None, uses default.
    try:
        WildcardEndpoints(wildcard_path)
        RvToolsRuntimeEndpoints()
        SmartPromptEndpoints()
        SamplerPresetEndpoints()
        LoadFilesEndpoints()
        LoadImageEndpoints()
        PromptReviewEndpoints()
        PromptStylerEndpoints()
        ImageSelectorEndpoints()

        log.msg("", "All server endpoints initialized successfully")
    except Exception as e:  # noqa: BLE001 - optional processor initialization boundary
        log.error("", f"Failed to initialize endpoints: {e}")


class PromptReviewEndpoints:
    def __init__(self):
        from ...core.text.prompt_review import MAX_REQUEST_BYTES, broker
        from ...core.security.request_security import same_origin_browser_request

        async def payload_for(request, max_bytes):
            if not same_origin_browser_request(request):
                raise web.HTTPForbidden(text="Cross-origin prompt review request rejected")
            payload = await read_json_object_request(request, max_bytes=max_bytes)
            client = payload.get("client_id")
            if not isinstance(client, str) or not 1 <= len(client) <= 256:
                raise web.HTTPBadRequest(text="A ComfyUI client_id is required")
            return payload

        @PromptServer.instance.routes.post("/rvtools/prompt-review/pending")
        async def pending_reviews(request):
            payload = await payload_for(request, 4096)
            workflow = payload.get("workflow_id")
            if workflow is not None and (not isinstance(workflow, str) or len(workflow) > 256):
                return web.json_response({"error": "Invalid workflow_id"}, status=400)
            return web.json_response(
                {"reviews": broker.pending(payload["client_id"], workflow)}, headers={"Cache-Control": "no-store"}
            )

        @PromptServer.instance.routes.post("/rvtools/prompt-review/respond")
        async def respond_review(request):
            payload = await payload_for(request, MAX_REQUEST_BYTES)
            token, prompt_id = payload.get("token"), payload.get("prompt_id")
            if (
                not isinstance(token, str)
                or not re.fullmatch(r"[a-f0-9]{32}", token)
                or not isinstance(prompt_id, str)
                or not 1 <= len(prompt_id) <= 256
            ):
                return web.json_response({"error": "A current review token and prompt_id are required"}, status=400)
            try:
                accepted = broker.decide(
                    token=token,
                    prompt_id=prompt_id,
                    client_id=payload["client_id"],
                    action=payload.get("action"),
                    texts=payload.get("texts"),
                )
            except (ValueError, TypeError, UnicodeError) as error:
                return web.json_response({"error": str(error)}, status=400)
            if not accepted:
                return web.json_response({"error": "This review is no longer waiting. Refresh its status."}, status=409)
            return web.json_response({"success": True})


class ImageSelectorEndpoints:
    # REST endpoints for the Image Selector node.
    #
    # POST /rvtools/image_selector/confirm
    #   Body: {"node_id": str, "indices": [int, ...]}
    #   → Stores the selection; node will consume it on next re-queue.
    #
    # POST /rvtools/image_selector/discard
    #   Body: {"node_id": str}
    #   → Clears all state for this node (next queue = fresh first run).

    def __init__(self):
        self._register_endpoints()

    @staticmethod
    def _validate_state_request(data, *, require_generation=False):
        node_id = str(data.get("node_id", ""))
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,255}", node_id):
            return web.json_response({"error": "Invalid node_id"}, status=400)
        generation = data.get("generation")
        if (generation is not None or require_generation) and (
            not isinstance(generation, str) or not re.fullmatch(r"[0-9a-f]{32}", generation)
        ):
            return web.json_response({"error": "Invalid generation"}, status=400)
        return None

    @staticmethod
    def _stale_generation(data):
        # Older frontends can still use the existing mutation contract.
        if "generation" not in data:
            return None
        from ...core.image.image_selection import get_selector_state

        if get_selector_state(str(data["node_id"]), data["generation"]) is None:
            return web.json_response({"ok": False, "error": "Run workflow to reload images"}, status=409)
        return None

    def _register_endpoints(self):
        @PromptServer.instance.routes.get("/rvtools/image_selector/state")
        async def state(request):
            invalid = self._validate_state_request(request.query, require_generation=True)
            if invalid is not None:
                return invalid
            from ...core.image.image_selection import get_selector_state

            saved = get_selector_state(request.query["node_id"], request.query["generation"])
            # Pure validation: loading a workflow must never confirm, reset, or execute it.
            return web.json_response(
                {"ok": saved is not None, "state": saved},
                headers={"Cache-Control": "no-store"},
            )

        @PromptServer.instance.routes.post("/rvtools/image_selector/confirm")
        async def confirm(request):
            data = await read_json_object_request(request)
            invalid = self._validate_state_request(data)
            if invalid is None:
                invalid = self._stale_generation(data)
            if invalid is not None:
                return invalid
            try:
                node_id = str(data.get("node_id", ""))
                indices = data.get("indices", [])
                if not node_id:
                    return web.json_response({"error": "node_id required"}, status=400)
                if not isinstance(indices, list) or not all(type(i) is int and i >= 0 for i in indices):
                    return web.json_response({"error": "indices must be a list of ints"}, status=400)
                unique_indices = []
                seen = set()
                for i in indices:
                    if i not in seen:
                        seen.add(i)
                        unique_indices.append(i)
                from ...core.image.image_selection import store_selection

                if "generation" in data:
                    from ...core.image.image_selection import get_selector_state

                    saved = get_selector_state(node_id, data["generation"])
                    if saved is None or any(i >= saved["total_count"] for i in indices):
                        return web.json_response({"error": "Invalid image indices"}, status=400)
                store_selection(node_id, unique_indices)
                log.msg("ImageSelector", f"Node {node_id}: confirmed indices {indices}")
                return web.json_response({"ok": True, "node_id": node_id, "indices": indices})
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("ImageSelector", f"confirm error: {e}")
                return web.json_response({"error": str(e)}, status=500)

        @PromptServer.instance.routes.post("/rvtools/image_selector/reset_selection")
        async def reset_selection(request):
            data = await read_json_object_request(request)
            invalid = self._validate_state_request(data)
            if invalid is None:
                invalid = self._stale_generation(data)
            if invalid is not None:
                return invalid
            try:
                node_id = str(data.get("node_id", ""))
                if not node_id:
                    return web.json_response({"error": "node_id required"}, status=400)
                from ...core.image.image_selection import reset_selection as py_reset_selection

                py_reset_selection(node_id)
                log.msg("ImageSelector", f"Node {node_id}: selection reset")
                return web.json_response({"ok": True, "node_id": node_id})
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("ImageSelector", f"reset_selection error: {e}")
                return web.json_response({"error": str(e)}, status=500)

        @PromptServer.instance.routes.post("/rvtools/image_selector/discard")
        async def discard(request):
            data = await read_json_object_request(request)
            invalid = self._validate_state_request(data)
            if invalid is None:
                invalid = self._stale_generation(data)
            if invalid is not None:
                return invalid
            try:
                node_id = str(data.get("node_id", ""))
                if not node_id:
                    return web.json_response({"error": "node_id required"}, status=400)
                from ...core.image.image_selection import clear_state

                clear_state(node_id)
                log.msg("ImageSelector", f"Node {node_id}: state discarded")
                return web.json_response({"ok": True, "node_id": node_id})
            except Exception as e:  # noqa: BLE001 - endpoint boundary sanitizes failures
                log.error("ImageSelector", f"discard error: {e}")
                return web.json_response({"error": str(e)}, status=500)
