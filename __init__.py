"""ComfyUI RvTools V3 extension."""

from pathlib import Path

from comfy_api.latest import ComfyExtension, io

from .core import version
from .core.config.defaults import install_defaults
from .core.runtime.logger import log
from .core.storage.json_store import JsonStoreError

WEB_DIRECTORY = "./js"
_ROOT = Path(__file__).resolve().parent


def _initialize():
    log.msg("", f"Version: {version}")
    try:
        install_defaults(_ROOT)
    except (OSError, ValueError, JsonStoreError) as exc:
        log.warning("Defaults", f"Preserving existing installation: {exc}")

    from .core.llm.config_templates import initialize_llm_paths
    from .core.llm.model_registry import sync_yolo_registry
    from .server import register

    for initialize in (initialize_llm_paths, sync_yolo_registry):
        try:
            initialize()
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            log.warning("Startup", str(exc))
    register(_ROOT)


_initialize()


class RvToolsExtension(ComfyExtension):
    async def get_node_list(self) -> list[type[io.ComfyNode]]:
        from .py import FEATURES

        return [node for feature in FEATURES for node in feature.NODES]


async def comfy_entrypoint() -> RvToolsExtension:
    return RvToolsExtension()
