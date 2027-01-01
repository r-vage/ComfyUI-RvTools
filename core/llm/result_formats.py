"""Public result preferences and normalization at all version-one settings boundaries."""

import json
import re

DEFAULT = "Task default"
FORMATS = [DEFAULT, "Text", "Scene caption", "Scene observation", "H3", "Music 3", "YuE2", "Lyric storyboard"]
MODES = ["Frames", "Grid", "Native Video"]


def compatible(operation, images="optional"):
    special = {"music3": "Music 3", "yue2": "YuE2", "lyric_storyboard": "Lyric storyboard"}
    if operation in special:
        return [DEFAULT, special[operation]]
    if operation in ("scene_motion", "scene_transfer", "scene_description"):
        return [DEFAULT, "Text", "Scene observation"]
    if operation in ("grounding", "region_caption", "florence"):
        return [DEFAULT]
    formats = [DEFAULT, "Text"]
    if operation in ("chat", "direct_chat", "story") or operation.startswith("h3_"):
        if images != "none" and operation != "h3_story":
            formats.append("Scene caption")
        formats.append("H3")
    return formats


def resolve(task, choice, *, visual=None, multiple=False):
    if task.raw_output:
        # A saved node may still request the structured format of this task.
        return "Text"
    if choice == DEFAULT:
        choice = task.definition.get("result_format", DEFAULT)
    if choice not in compatible(task.handler, task.definition["input"]["images"]):
        raise ValueError(f"{choice} is incompatible with {task.name}. Choose Task default.")
    if choice == "Scene caption" and (visual is False or multiple):
        raise ValueError("Scene caption needs visual input and one result per request.")
    return choice


def as_text(task, text):
    if task.output == "scene":
        record = json.loads(text)
        return record.get("target_prompt") or record["performance_prompt"]
    if task.output in ("h3", "h3_clips"):
        visual = re.split(r"(?im)^\s*overall_soundscape:", text)[0]
        return re.sub(r"(?i)^(?:integrated_multimodal_description:\s*)?|\[shot \d+\]\s*", "", visual).strip()
    return text
