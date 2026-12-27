"""Editable per-task messages. Only named slots are substituted, once."""

import json
import re
from pathlib import Path

from .task_operations import IMAGE_PROMPT_HANDLERS

FIELDS = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
_SLOT = re.compile(r"\{([a-zA-Z_][a-zA-Z_0-9]*)\}")
_SERIES = (
    "portrait",
    "outfit",
    "setting",
    "reference_retry",
    "source",
    "subject",
    "outline",
    "single",
    "continuity",
    "picture",
    "simple",
    "retry",
    "assemble",
)
_SUPPORT = ("visual_notes", "support")
_CLIPS = ("story_action", "clip_plan", "clip_continuity", "clip")
_H3 = ("sound_direction", "h3_retry")
SETS = {
    **{key: (*_SERIES, *_SUPPORT) for key in IMAGE_PROMPT_HANDLERS},
    "story": _SUPPORT,
    "song_lyrics": _SUPPORT,
    "music3": (*_SUPPORT, "song_words", "song_direction", "song_retry"),
    "yue2": (*_SUPPORT, "song_words", "song_direction", "song_retry"),
    "lyric_storyboard": ("film", "storyboard_retry", "interval_retry"),
    "h3_story": (*_CLIPS, "visual_notes", "story_support", *_H3),
    "scene_description": ("full_scene",),
    "scene_motion": ("motion",),
    "scene_transfer": ("motion", "transfer"),
    "h3_scene": (*_CLIPS, "clip_source", "clip_writer", "h3_blank", "h3_sequence", *_H3),
    **{
        key: (*_CLIPS, "clip_source", "clip_writer", "h3_sequence", *_H3)
        for key in ("h3_t2va", "h3_i2va", "h3_fl2va", "h3_l2va")
    },
    "video": (*_CLIPS, "clip_source", "clip_writer"),
}


def stage_set(task):
    return "video" if task.story_clip_format in {"wan", "wan_cn", "ltx"} else task.handler


def validate_stages(task):
    definition = task.definition
    if "series_mode" in definition and (
        task.handler not in IMAGE_PROMPT_HANDLERS or definition["series_mode"] not in ("planned", "simple")
    ):
        raise ValueError("Choose Planned or Simple for a still-image series.")
    stages = definition.get("stages", {})
    if not isinstance(stages, dict) or set(stages).difference(SETS.get(stage_set(task), ())):
        raise ValueError("Unknown prompt stage for this task.")
    for key, text in stages.items():
        field = FIELDS[key]
        if not isinstance(text, str) or not text.strip() or "\0" in text:
            raise ValueError(f"{field['label']} needs a nonempty message.")
        slots = set(_SLOT.findall(text))
        unexpected = slots.difference(field.get("slots", []))
        if unexpected:
            raise ValueError(f"Unknown placeholder in {field['label']}: {{{sorted(unexpected)[0]}}}.")
        for slot in field.get("required", []):
            if slot not in slots:
                raise ValueError(f"{field['label']} needs {{{slot}}}.")


def render(task, key, **values):
    field = FIELDS[key]
    template = field["default"]
    if task is not None:
        template = task.definition.get("stages", {}).get(key, field.get(task.handler, template))
    return _SLOT.sub(lambda match: str(values.get(match[1], match[0])), template).strip()


def preview_stages(task, prompt):
    hidden = (
        {"subject", "outline", "continuity", "picture", "single"}
        if task.definition.get("series_mode") == "simple"
        else {"simple"}
    )
    return {
        key: render(task, key, prompt=prompt or "{prompt}")
        for key in SETS.get(stage_set(task), ())
        if key not in hidden
    }
