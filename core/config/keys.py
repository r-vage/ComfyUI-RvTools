from enum import Enum
from typing import Iterable

__all__ = ["TEXTS", "CATEGORY", "KEYS", "category_display"]


class TEXTS(Enum):
    CUSTOM_NODE_NAME = "RvTools"
    LOGGER_PREFIX = "RvTools"
    CONCAT = "concatenated"
    INACTIVE_MSG = "inactive"
    INVALID_METADATA_MSG = "Invalid metadata raw"
    FILE_NOT_FOUND = "File not found!"


class CATEGORY(Enum):
    MAIN = "🫦 RvTools"
    # ComfyUI splits paths on literal slashes. Spaces after a slash start a different folder.
    AUDIO = "/Audio"
    CHARACTER = "/Character"
    CONDITIONING = "/Conditioning"
    CONVERSION = "/Conversion"
    FOLDER = "/Folder"
    IMAGE = "/Image"
    IMAGE_BATCH = IMAGE + "/Batch Operations"
    IMAGE_FX = IMAGE + "/FX & Color"
    IMAGE_LOADERS = IMAGE + "/Loaders"
    IMAGE_MASKS = IMAGE + "/Masks & SEGS"
    IMAGE_SAVE_PREVIEW = IMAGE + "/Save & Preview"
    IMAGE_TRANSFORMS = IMAGE + "/Transforms"
    LOADER = "/Loader"
    MODEL_PATCHES = "/Model Patches"
    PIPE = "/Pipe"
    ROUTER = "/Router"
    ROUTER_MODES = ROUTER + "/Modes"
    ROUTER_TYPED = ROUTER + "/Typed Passers"
    SAMPLER = "/Sampler"
    SETTINGS = "/Settings"
    TEXT = "/Text"
    TOOLS = "/Tools"
    VIDEO = "/Video"
    VIDEO_CAPTIONS = VIDEO + "/Captions"
    VIDEO_GUIDANCE = VIDEO + "/Guidance"
    MINIMAX = VIDEO + "/MiniMax"
    VIDEO_RUNS = VIDEO + "/Runs & Loops"
    VIDEO_WAN = VIDEO + "/WAN"
    VIDEO_SCENE = VIDEO + "/Scene"
    VIDEO_TIMELINE = VIDEO + "/Timeline"


def category_display(cat: "CATEGORY") -> str:
    # Return a cleaned, human-friendly string for a CATEGORY value.
    #
    # This strips any leading slashes and surrounding whitespace so it can be
    # shown in UIs without duplicated separators.
    # type: ignore[name-defined]
    return cat.value.lstrip("/ ").strip()


# remember, all keys should be in lowercase!
class KEYS(Enum):
    LIST = "list_string"
    PREFIX = "prefix"


# Sanity check: ensure KEYS values are lowercase to match downstream usage.
def _assert_keys_lowercase(items: Iterable[KEYS]) -> None:
    for k in items:
        if k.value != k.value.lower():
            raise AssertionError(f"KEYS value must be lowercase: {k!r}")


_assert_keys_lowercase(KEYS)
