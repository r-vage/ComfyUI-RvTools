"""Shared menu, configuration and runtime primitives."""

from .config.keys import CATEGORY as CATEGORY
from .runtime.common import RESOLUTION_MAP as RESOLUTION_MAP, purge_vram as purge_vram

version = __version__ = "3.0.6"
USER_AGENT = f"ComfyUI-RvTools/{version}"
