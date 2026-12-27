# RvTools Server Endpoints
#
# Centralized REST API endpoints for RvTools functionality:
# - Config management (log level, dev mode, LLM paths)
# - Model registry (list, entry, reload)
# - Task list (filtered by vision/family)

import asyncio
import sys
import time
from typing import Any
from ...core.security.request_security import global_mutation_denial, read_json_object_request

# Prevent shadowing of ComfyUI's top-level utils package by comfy/utils.py when nodes.py has been imported first.
if "utils" not in sys.modules:
    try:
        import utils  # type: ignore  # noqa: F401
    except ImportError:
        pass

from aiohttp import web  # type: ignore
from server import PromptServer  # type: ignore

from ...core.llm.config_templates import (
    get_config_snapshot,
    resolve_llm_models_path,
    update_config_values,
)
from ...core.security.credentials import get_auth_token_status
from ...core.llm.lifecycle import model_maintenance_if_idle
from ...core.runtime.logger import log

_LOG_PREFIX = "Endpoints"

# Coalesce closely spaced explicit Registry Manager reload requests.
_REGISTRY_RELOAD_DEBOUNCE_S = 2.0
_last_registry_reload_ts = 0.0
_MAX_JSON_REQUEST_BYTES = 16 * 1024


async def _read_json_object(request: web.Request, max_bytes: int = _MAX_JSON_REQUEST_BYTES):
    return await read_json_object_request(request, max_bytes)


async def _delete_model_if_idle(
    display_name: str,
    quantization: str | None = None,
) -> tuple[dict[str, Any], int]:
    # Reserve destructive maintenance without waiting behind a long inference.
    with model_maintenance_if_idle() as maintenance_acquired:
        if not maintenance_acquired:
            return (
                {
                    "success": False,
                    "error": ("A Smart LM model is currently active; retry deletion after the prompt finishes"),
                },
                409,
            )

        from ...core.llm.model_files import delete_model

        # Model deletion can remove large directories or call Docker. Keep that
        # blocking work off the aiohttp event-loop thread.
        result = await asyncio.to_thread(delete_model, display_name, quantization)
    return result, 200 if result["success"] else 404


async def _verify_model_if_idle(
    display_name: str,
    quantization: str | None = None,
) -> tuple[dict[str, Any], int]:
    # A forced hash can saturate the model drive for minutes. Keep it outside
    # active inference and off the aiohttp event-loop thread.
    with model_maintenance_if_idle() as maintenance_acquired:
        if not maintenance_acquired:
            return (
                {
                    "success": False,
                    "error": ("A Smart LM model is currently active; retry verification after the prompt finishes"),
                },
                409,
            )

        from ...core.llm.model_files import force_verify_registered_model

        result = await asyncio.to_thread(
            force_verify_registered_model,
            display_name,
            quantization,
        )
    return result, 200 if result["success"] else 422


async def _download_model_if_idle(
    display_name: str,
    quantization: str | None = None,
) -> tuple[dict[str, Any], int]:
    with model_maintenance_if_idle() as maintenance_acquired:
        if not maintenance_acquired:
            return (
                {
                    "success": False,
                    "error": ("A Smart LM model is currently active; retry the download after the prompt finishes"),
                },
                409,
            )

        from ...core.llm.model_acquisition import download_registered_model
        from ...core.llm.model_registry import get_model_entry

        entry = get_model_entry(display_name)
        if entry is None:
            return {"success": False, "error": "Registry entry was not found"}, 404
        result = await asyncio.to_thread(
            download_registered_model,
            entry,
            quantization,
            log_prefix="Registry Manager",
        )
    return result, 200


async def _registry_write_if_idle(
    operation,
    *args,
    **kwargs,
) -> tuple[dict[str, Any], int]:
    with model_maintenance_if_idle() as maintenance_acquired:
        if not maintenance_acquired:
            return (
                {
                    "success": False,
                    "error": (
                        "A Smart LM model is currently active; retry the registry change after the prompt finishes"
                    ),
                },
                409,
            )
        result = await asyncio.to_thread(operation, *args, **kwargs)
    return result, 200


async def _remove_docker_image_if_idle(
    backend: str,
    vendor: str,
) -> tuple[dict[str, Any], int]:
    with model_maintenance_if_idle() as maintenance_acquired:
        if not maintenance_acquired:
            return (
                {
                    "success": False,
                    "error": (
                        "A Smart LM model is currently active; retry Docker image removal after the prompt finishes"
                    ),
                },
                409,
            )

        from ...core.llm.docker_image_manager import remove_managed_image

        result = await asyncio.to_thread(remove_managed_image, backend, vendor)
    return result, 200


async def _stop_docker_containers_if_idle(
    backend: str,
    vendor: str,
) -> tuple[dict[str, Any], int]:
    with model_maintenance_if_idle() as maintenance_acquired:
        if not maintenance_acquired:
            return (
                {
                    "success": False,
                    "error": (
                        "A Smart LM model is currently active; retry stopping Docker "
                        "containers after the prompt finishes"
                    ),
                },
                409,
            )

        from ...core.llm.docker_image_manager import stop_managed_containers

        result = await asyncio.to_thread(stop_managed_containers, backend, vendor)
    return result, 200


def _registry_display_name(data: dict[str, Any]) -> str:
    value = data.get("display_name", "")
    if not isinstance(value, str):
        raise TypeError("display_name must be a string")
    display_name = value.strip()
    if not display_name or len(display_name) > 512:
        raise ValueError("Invalid display_name")
    if ".." in display_name or "\x00" in display_name:
        raise ValueError("Invalid model name")
    return display_name


def _registry_quantization(data: dict[str, Any]) -> str | None:
    value = data.get("quantization")
    if value in (None, ""):
        return None
    if not isinstance(value, str) or len(value.strip()) > 128:
        raise ValueError("quantization must be a string of at most 128 characters")
    return value.strip()


class LanguageConfigEndpoints:
    # Config management endpoints for RvTools.LM.

    def __init__(self):
        self._register_endpoints()

    def _register_endpoints(self):
        from ...core.llm.generation_api import register

        register(PromptServer.instance.routes, _read_json_object, global_mutation_denial)

        # ==================== CONFIG ====================

        @PromptServer.instance.routes.get("/rvtools/llm/config/all")
        async def get_all_config(request):
            config = get_config_snapshot()
            hf_token_configured, hf_token_source = get_auth_token_status()
            modelscope_token_configured, modelscope_token_source = get_auth_token_status("modelscope")
            return web.json_response(
                {
                    "llm_models_path": config.get("llm_models_path", "LLM"),
                    "retry_download_attempts": config.get("retry_download_attempts", 2),
                    "hf_token_configured": hf_token_configured,
                    "hf_token_source": hf_token_source,
                    "modelscope_token_configured": modelscope_token_configured,
                    "modelscope_token_source": modelscope_token_source,
                }
            )

        @PromptServer.instance.routes.post("/rvtools/llm/config/update")
        async def update_config(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await _read_json_object(request)

                valid_keys = [
                    "llm_models_path",
                    "retry_download_attempts",
                    "hf_token",
                    "modelscope_token",
                ]
                pending_updates = {}
                response_updates = {}

                for key, value in data.items():
                    if key not in valid_keys:
                        return web.json_response(
                            {"success": False, "error": f"Unknown config key: {key}"},
                            status=400,
                        )

                    if key == "retry_download_attempts":
                        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 20:
                            return web.json_response(
                                {
                                    "success": False,
                                    "error": ("retry_download_attempts must be an integer between 0 and 20"),
                                },
                                status=400,
                            )
                    elif key in ["llm_models_path", "hf_token", "modelscope_token"]:
                        if not isinstance(value, str):
                            return web.json_response(
                                {"success": False, "error": f"{key} must be a string"},
                                status=400,
                            )
                        # Hardening: reject path traversal, null bytes, and absurdly
                        # long values for the model directory path. Absolute paths
                        # are allowed (USB / external drive use case).
                        if key == "llm_models_path":
                            if len(value) > 4096:
                                return web.json_response(
                                    {
                                        "success": False,
                                        "error": "llm_models_path is too long (max 4096 chars)",
                                    },
                                    status=400,
                                )
                            if "\x00" in value:
                                return web.json_response(
                                    {
                                        "success": False,
                                        "error": "llm_models_path contains null bytes",
                                    },
                                    status=400,
                                )
                            # Reject parent-traversal segments anywhere in the path.
                            normalized = value.replace("\\", "/")
                            if any(seg == ".." for seg in normalized.split("/")):
                                return web.json_response(
                                    {
                                        "success": False,
                                        "error": "llm_models_path may not contain '..' segments",
                                    },
                                    status=400,
                                )

                    pending_updates[key] = value
                    # Tokens remain write-only in every response.
                    response_updates[key] = bool(value) if key in {"hf_token", "modelscope_token"} else value

                if "llm_models_path" in pending_updates:
                    value = pending_updates["llm_models_path"]
                    value = value if value.strip() else "LLM"
                    pending_updates["llm_models_path"] = value
                    response_updates["llm_models_path"] = value
                    pending_updates["llm_models_absolute_path"] = str(resolve_llm_models_path(value).resolve())

                if pending_updates and not update_config_values(pending_updates):
                    return web.json_response(
                        {"success": False, "error": "Failed to update config"},
                        status=500,
                    )

                return web.json_response({"success": True, "updated": response_updates})
            except web.HTTPException:
                raise
            except Exception as e:  # noqa: BLE001 -- endpoint boundary
                log.error(_LOG_PREFIX, f"Failed to update Smart LM config: {e}")
                return web.json_response(
                    {"success": False, "error": "Failed to update config"},
                    status=500,
                )

        # ==================== RELOAD ALL ====================

        async def reload_all_configs(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            log.debug(_LOG_PREFIX, "reload_all called")
            results: dict[str, Any] = {"success": True, "reloaded": []}

            # Invalidate config cache and reload logger
            try:
                from ...core.llm.config_templates import invalidate_config_cache

                invalidate_config_cache()
                log._reload_config()
                results["reloaded"].append("Config (cache invalidated, log level reloaded)")
                log.debug(_LOG_PREFIX, "reload_all: config cache invalidated + log reloaded")
            except Exception as e:  # noqa: BLE001 -- independent reload boundary
                log.error(_LOG_PREFIX, f"reload_all: config reload failed: {e}")
                results["config_error"] = "Config reload failed; see server log"

            # Reload task instructions and templates.
            try:
                from ...core.llm.config_templates import reload_task_configs

                tasks = reload_task_configs()
                results["reloaded"].append(f"Task instructions ({tasks['tasks']} tasks)")
                results["tasks"] = tasks
            except Exception as e:  # noqa: BLE001 -- independent reload boundary
                log.error(_LOG_PREFIX, f"reload_all: task reload failed: {e}")
                results["tasks_error"] = "Task reload failed; see server log"

            log.debug(_LOG_PREFIX, f"reload_all: done, reloaded: {results['reloaded']}")
            return web.json_response(results)

        PromptServer.instance.routes.post("/rvtools/llm/reload_all")(reload_all_configs)

        @PromptServer.instance.routes.get("/rvtools/llm/reload_all")
        async def reload_all_requires_post(_request):
            return web.json_response(
                {
                    "success": False,
                    "error": "This mutation requires POST",
                },
                status=405,
                headers={"Allow": "POST"},
            )

        log.debug(_LOG_PREFIX, "Registered config endpoints")


class LanguageRegistryEndpoints:
    # Model registry endpoints for the new Smart Model Loader.

    def __init__(self):
        self._register_endpoints()

    def _register_endpoints(self):

        @PromptServer.instance.routes.get("/rvtools/llm/loras")
        async def local_loras(request):
            from ...core.llm.lora import discover

            return web.json_response({"files": await asyncio.to_thread(discover)})

        @PromptServer.instance.routes.get("/rvtools/llm/model_list")
        async def get_model_list(request):
            from ...core.llm.model_registry import get_model_list_for_api

            return web.json_response(await asyncio.to_thread(get_model_list_for_api))

        @PromptServer.instance.routes.get("/rvtools/llm/model_entry")
        async def get_model_entry(request):
            display_name = request.query.get("name", "")
            if not display_name:
                return web.json_response({"error": "Missing 'name' parameter"}, status=400)
            from ...core.llm.model_registry import get_model_entry_for_api

            entry = get_model_entry_for_api(display_name)
            if entry is None:
                return web.json_response({"error": f"Model not found: {display_name}"}, status=404)
            return web.json_response(entry)

        @PromptServer.instance.routes.post("/rvtools/llm/model/delete")
        async def delete_model_endpoint(request):
            # Delete a model from disk by its registry display name.
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await _read_json_object(request)
                display_name_value = data.get("display_name", "")
                if not isinstance(display_name_value, str):
                    return web.json_response(
                        {"success": False, "error": "display_name must be a string"},
                        status=400,
                    )
                display_name = display_name_value.strip()
                if not display_name:
                    return web.json_response(
                        {"success": False, "error": "display_name is required"},
                        status=400,
                    )
                if len(display_name) > 512:
                    return web.json_response(
                        {"success": False, "error": "display_name is too long"},
                        status=400,
                    )

                # Block path traversal in the display name itself
                if ".." in display_name or "\x00" in display_name:
                    log.warning(
                        _LOG_PREFIX,
                        f"Blocked suspicious model delete request: {display_name!r}",
                    )
                    return web.json_response({"success": False, "error": "Invalid model name"}, status=400)

                result, status = await _delete_model_if_idle(display_name, _registry_quantization(data))

                if status == 409:
                    return web.json_response(result, status=status)

                if result["success"]:
                    log.msg(_LOG_PREFIX, f"Model deleted: {display_name}")
                else:
                    log.warning(
                        _LOG_PREFIX,
                        f"Model delete failed: {display_name} — {result.get('error', '')}",
                    )

                return web.json_response(result, status=status)
            except web.HTTPException:
                raise
            except (TypeError, ValueError) as error:
                return web.json_response({"success": False, "error": str(error)}, status=400)
            except Exception as e:  # noqa: BLE001 -- endpoint boundary
                log.error(_LOG_PREFIX, f"Error in model delete endpoint: {e}")
                return web.json_response(
                    {"success": False, "error": "Model deletion failed"},
                    status=500,
                )

        @PromptServer.instance.routes.post("/rvtools/llm/model/verify")
        async def verify_model_endpoint(request):
            # Force a full SHA-256 read of the selected local model artifacts.
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await _read_json_object(request)
                display_name_value = data.get("display_name", "")
                quantization_value = data.get("quantization")
                if not isinstance(display_name_value, str):
                    return web.json_response(
                        {"success": False, "error": "display_name must be a string"},
                        status=400,
                    )
                display_name = display_name_value.strip()
                if not display_name or len(display_name) > 512:
                    return web.json_response(
                        {"success": False, "error": "Invalid display_name"},
                        status=400,
                    )
                if ".." in display_name or "\x00" in display_name:
                    return web.json_response(
                        {"success": False, "error": "Invalid model name"},
                        status=400,
                    )
                if quantization_value is not None and not isinstance(quantization_value, str):
                    return web.json_response(
                        {"success": False, "error": "quantization must be a string"},
                        status=400,
                    )
                quantization = quantization_value.strip() if quantization_value else None
                if quantization is not None and len(quantization) > 128:
                    return web.json_response(
                        {"success": False, "error": "quantization is too long"},
                        status=400,
                    )

                result, status = await _verify_model_if_idle(
                    display_name,
                    quantization,
                )
                if result["success"]:
                    log.msg(
                        _LOG_PREFIX,
                        f"Forced model verification completed: {display_name}",
                    )
                else:
                    log.warning(
                        _LOG_PREFIX,
                        f"Forced model verification failed: {display_name}",
                    )
                return web.json_response(result, status=status)
            except web.HTTPException:
                raise
            except Exception as error:  # noqa: BLE001 -- endpoint boundary
                log.error(
                    _LOG_PREFIX,
                    f"Error in model verification endpoint: {error}",
                )
                return web.json_response(
                    {"success": False, "error": "Model verification failed"},
                    status=500,
                )

        @PromptServer.instance.routes.post("/rvtools/llm/model/download")
        async def download_model_endpoint(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await _read_json_object(request)
                display_name = _registry_display_name(data)
                quantization = _registry_quantization(data)
                result, status = await _download_model_if_idle(
                    display_name,
                    quantization,
                )
                if result.get("success"):
                    log.msg(_LOG_PREFIX, f"Model download completed: {display_name}")
                return web.json_response(result, status=status)
            except web.HTTPException:
                raise
            except (TypeError, ValueError) as error:
                return web.json_response({"success": False, "error": str(error)}, status=400)
            except Exception as error:  # noqa: BLE001 -- endpoint boundary
                log.error(_LOG_PREFIX, f"Model download failed: {error}")
                return web.json_response(
                    {"success": False, "error": "Model download failed"},
                    status=500,
                )

        @PromptServer.instance.routes.post("/rvtools/llm/registry/inspect")
        async def inspect_registry_entry(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await _read_json_object(request)
                entry = data.get("entry")
                original_display_name = data.get("original_display_name")
                if original_display_name is not None and not isinstance(original_display_name, str):
                    raise ValueError("original_display_name must be a string")
                from ...core.llm.model_registry import inspect_registry_candidate

                inspected = await asyncio.to_thread(
                    inspect_registry_candidate,
                    entry,
                    original_display_name=original_display_name or None,
                )
                return web.json_response({"success": True, "entry": inspected})
            except web.HTTPException:
                raise
            except (TypeError, ValueError) as error:
                return web.json_response({"success": False, "error": str(error)}, status=400)
            except Exception as error:  # noqa: BLE001 -- endpoint boundary
                log.error(_LOG_PREFIX, f"Registry inspection failed: {error}")
                return web.json_response(
                    {"success": False, "error": "Registry inspection failed"},
                    status=500,
                )

        @PromptServer.instance.routes.post("/rvtools/llm/registry/upsert")
        async def upsert_registry_entry_endpoint(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await _read_json_object(request)
                entry = data.get("entry")
                original_display_name = data.get("original_display_name")
                if original_display_name is not None and not isinstance(original_display_name, str):
                    raise ValueError("original_display_name must be a string")
                from ...core.llm.model_registry import upsert_registry_entry

                result, status = await _registry_write_if_idle(
                    upsert_registry_entry,
                    entry,
                    original_display_name=original_display_name or None,
                )
                if status != 200:
                    return web.json_response(result, status=status)
                return web.json_response(
                    {"success": True, "entry": result},
                    status=status,
                )
            except web.HTTPException:
                raise
            except (TypeError, ValueError) as error:
                return web.json_response({"success": False, "error": str(error)}, status=400)
            except Exception as error:  # noqa: BLE001 -- endpoint boundary
                log.error(_LOG_PREFIX, f"Registry save failed: {error}")
                return web.json_response(
                    {"success": False, "error": "Registry save failed"},
                    status=500,
                )

        @PromptServer.instance.routes.post("/rvtools/llm/registry/remove")
        async def remove_registry_entry_endpoint(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await _read_json_object(request)
                display_name = _registry_display_name(data)
                from ...core.llm.model_registry import remove_registry_entry

                result, status = await _registry_write_if_idle(
                    remove_registry_entry,
                    display_name,
                )
                return web.json_response(result, status=status)
            except web.HTTPException:
                raise
            except (TypeError, ValueError) as error:
                return web.json_response({"success": False, "error": str(error)}, status=400)
            except Exception as error:  # noqa: BLE001 -- endpoint boundary
                log.error(_LOG_PREFIX, f"Registry removal failed: {error}")
                return web.json_response(
                    {"success": False, "error": "Registry removal failed"},
                    status=500,
                )

        @PromptServer.instance.routes.post("/rvtools/llm/registry/reload")
        async def reload_registry(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            global _last_registry_reload_ts
            now = time.monotonic()
            if (now - _last_registry_reload_ts) < _REGISTRY_RELOAD_DEBOUNCE_S:
                # Recent reload — return cached state. Avoids duplicate work
                # when multiple RvTools node extensions trigger refresh together.
                return web.json_response({"success": True, "debounced": True})
            _last_registry_reload_ts = now
            from ...core.llm.model_registry import invalidate_cache, invalidate_yolo_cache, load_all_registries

            invalidate_cache()
            invalidate_yolo_cache()
            load_all_registries(force=True)
            return web.json_response({"success": True})

        log.debug(_LOG_PREFIX, "Registered model registry endpoints")


class LanguageDockerEndpoints:
    # Docker installation overview and managed backend image operations.

    def __init__(self):
        self._register_endpoints()

    def _register_endpoints(self):

        @PromptServer.instance.routes.get("/rvtools/llm/docker/images")
        async def get_docker_images(request):
            try:
                vendor = request.query.get("vendor", "auto")
                from ...core.llm.docker_image_manager import get_docker_manager_overview

                result = await asyncio.to_thread(get_docker_manager_overview, vendor)
                return web.json_response(result)
            except ValueError as error:
                return web.json_response({"success": False, "error": str(error)}, status=400)
            except Exception as error:  # noqa: BLE001 -- endpoint boundary
                log.error(_LOG_PREFIX, f"Docker overview failed: {error}")
                return web.json_response(
                    {"success": False, "error": "Docker overview failed"},
                    status=500,
                )

        @PromptServer.instance.routes.post("/rvtools/llm/docker/images/pull")
        async def pull_docker_image(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await _read_json_object(request)
                backend = data.get("backend")
                vendor = data.get("vendor", "auto")
                runtime_version = data.get("runtime_version")
                from ...core.llm.docker_image_manager import (
                    DockerImageManagerBusy,
                    DockerImageManagerError,
                    normalize_managed_image_selection,
                    pull_managed_image,
                )

                backend, vendor = await asyncio.to_thread(
                    normalize_managed_image_selection,
                    backend,
                    vendor,
                )

                try:
                    result = await asyncio.to_thread(
                        pull_managed_image,
                        backend,
                        vendor,
                        runtime_version,
                    )
                except DockerImageManagerBusy as error:
                    return web.json_response({"success": False, "error": str(error)}, status=409)
                except DockerImageManagerError as error:
                    return web.json_response({"success": False, "error": str(error)}, status=503)
                return web.json_response(result)
            except web.HTTPException:
                raise
            except (TypeError, ValueError) as error:
                return web.json_response({"success": False, "error": str(error)}, status=400)
            except Exception as error:  # noqa: BLE001 -- endpoint boundary
                log.error(_LOG_PREFIX, f"Docker image pull failed: {error}")
                return web.json_response(
                    {"success": False, "error": "Docker image pull failed"},
                    status=500,
                )

        @PromptServer.instance.routes.post("/rvtools/llm/docker/images/remove")
        async def remove_docker_image(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await _read_json_object(request)
                backend = data.get("backend")
                vendor = data.get("vendor", "auto")
                from ...core.llm.docker_image_manager import (
                    DockerImageInUse,
                    DockerImageManagerBusy,
                    DockerImageManagerError,
                    normalize_managed_image_selection,
                )

                backend, vendor = await asyncio.to_thread(
                    normalize_managed_image_selection,
                    backend,
                    vendor,
                )

                try:
                    result, status = await _remove_docker_image_if_idle(
                        backend,
                        vendor,
                    )
                except DockerImageInUse as error:
                    return web.json_response(
                        {
                            "success": False,
                            "error": str(error),
                            "containers": error.containers,
                        },
                        status=409,
                    )
                except DockerImageManagerBusy as error:
                    return web.json_response({"success": False, "error": str(error)}, status=409)
                except DockerImageManagerError as error:
                    return web.json_response({"success": False, "error": str(error)}, status=503)
                return web.json_response(result, status=status)
            except web.HTTPException:
                raise
            except (TypeError, ValueError) as error:
                return web.json_response({"success": False, "error": str(error)}, status=400)
            except Exception as error:  # noqa: BLE001 -- endpoint boundary
                log.error(_LOG_PREFIX, f"Docker image removal failed: {error}")
                return web.json_response(
                    {"success": False, "error": "Docker image removal failed"},
                    status=500,
                )

        @PromptServer.instance.routes.post("/rvtools/llm/docker/images/stop")
        async def stop_docker_containers(request):
            denial = global_mutation_denial(request)
            if denial is not None:
                return denial
            try:
                data = await _read_json_object(request)
                backend = data.get("backend")
                vendor = data.get("vendor", "auto")
                from ...core.llm.docker_image_manager import (
                    DockerImageManagerBusy,
                    DockerImageManagerError,
                    normalize_managed_image_selection,
                )

                backend, vendor = await asyncio.to_thread(
                    normalize_managed_image_selection,
                    backend,
                    vendor,
                )

                try:
                    result, status = await _stop_docker_containers_if_idle(
                        backend,
                        vendor,
                    )
                except DockerImageManagerBusy as error:
                    return web.json_response({"success": False, "error": str(error)}, status=409)
                except DockerImageManagerError as error:
                    return web.json_response({"success": False, "error": str(error)}, status=503)
                return web.json_response(result, status=status)
            except web.HTTPException:
                raise
            except (TypeError, ValueError) as error:
                return web.json_response({"success": False, "error": str(error)}, status=400)
            except Exception as error:  # noqa: BLE001 -- endpoint boundary
                log.error(_LOG_PREFIX, f"Docker container stop failed: {error}")
                return web.json_response(
                    {"success": False, "error": "Docker container stop failed"},
                    status=500,
                )

        log.debug(_LOG_PREFIX, "Registered Docker manager endpoints")


class LanguageTaskEndpoints:
    # Task list endpoint for the new Smart Model Loader.

    def __init__(self):
        self._register_endpoints()

    def _register_endpoints(self):
        from ...core.llm.task_api import register

        register(PromptServer.instance.routes, _read_json_object, global_mutation_denial)

        @PromptServer.instance.routes.get("/rvtools/llm/task_list")
        async def get_task_list(request):
            # Return filtered task names for a model.
            # Query params: has_vision (bool), family (str, optional)
            has_vision = request.query.get("has_vision", "true").lower() == "true"
            family = request.query.get("family", "")
            from ...core.llm.tasks import get_task_names

            return web.json_response(get_task_names(has_vision, family, with_separators=True))

        log.debug(_LOG_PREFIX, "Registered task endpoints")


class LanguageDetectionEndpoints:
    # Detection model list endpoint for the Detection node.

    def __init__(self):
        self._register_endpoints()

    def _register_endpoints(self):

        @PromptServer.instance.routes.get("/rvtools/llm/detection/model_list")
        async def get_detection_model_list(request):
            # Return detection-capable models (VLM + YOLO) with separator tokens.
            from ...core.llm.model_registry import get_detection_model_list

            return web.json_response(get_detection_model_list())

        log.debug(_LOG_PREFIX, "Registered detection endpoints")


def initialize_endpoints():
    # Initialize all RvTools server endpoints.
    try:
        LanguageConfigEndpoints()
        LanguageRegistryEndpoints()
        LanguageDockerEndpoints()
        LanguageTaskEndpoints()
        LanguageDetectionEndpoints()

        log.msg(_LOG_PREFIX, "All server endpoints initialized successfully")
    except Exception as e:  # noqa: BLE001 -- extension initialization boundary
        log.error(_LOG_PREFIX, f"Failed to initialize endpoints: {e}")
