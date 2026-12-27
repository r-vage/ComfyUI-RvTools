"""MiniMax Music 3's text interchange contract (no model dependencies)."""

import json
import re
from dataclasses import dataclass

from ..models.minimax_music3 import _HEADING, _unique_fields, parse_song_json
from .song import active_source, instrumental_only, protected_song_json, resolve_sheet, unfence_song_json

__all__ = [
    "CONVERT_PROMPT",
    "CONVERT_TRAINING",
    "TASK_NAME",
    "Music3Source",
    "active_source",
    "parse_generated_song",
    "parse_song_json",
    "protected_song_json",
    "resolve_source",
    "unfence_song_json",
]

TASK_NAME = "MiniMax Music 3"

CONVERT_PROMPT = "MiniMax Music 3 Conversion"
CONVERT_TRAINING = "minimax_music_3_convert"


@dataclass(frozen=True)
class Music3Source:
    mode: str
    lyrics: str | None = None

    @property
    def prompt_key(self) -> str:
        return CONVERT_PROMPT if self.mode == "convert" else TASK_NAME

    @property
    def training_key(self) -> str:
        return CONVERT_TRAINING if self.mode == "convert" else "minimax_music_3"

    def instruction(self) -> str:
        if self.mode == "convert":
            return (
                "CONVERSION MODE: Use the complete source including performance hints. "
                "The application retains the original lyrics. Do not reproduce or rewrite them."
            )
        return "COMPOSITION MODE: Follow the user's song brief and complete only the requested step."

    def assemble(self, output: str) -> dict[str, str]:
        if self.mode == "compose":
            return parse_generated_song(output)
        try:
            value = json.loads(
                protected_song_json(output) or unfence_song_json(output), object_pairs_hook=_unique_fields
            )
        except json.JSONDecodeError:
            raise ValueError("MiniMax Music 3 conversion requires caption JSON.") from None
        if not isinstance(value, dict) or set(value) != {"caption"} or not isinstance(value["caption"], str):
            raise ValueError("MiniMax Music 3 conversion requires exactly one caption string; omit lyrics.")
        return parse_generated_song(
            json.dumps({"caption": value["caption"], "lyrics": self.lyrics}, ensure_ascii=False)
        )


def resolve_source(source: str, previous_task: str | None = None) -> Music3Source:
    """Resolve once, before generation. Recognizable invalid sources fail closed."""
    candidate = unfence_song_json(source)
    if (
        candidate.startswith("{")
        or candidate.lower().startswith("```json")
        or re.search(r'"(?:lyrics|caption)"\s*:', candidate)
    ):
        song = parse_song_json(candidate)
        return Music3Source("convert", song["lyrics"])
    lyrics = resolve_sheet(source, previous_task, TASK_NAME)
    return Music3Source("convert", lyrics) if lyrics is not None else Music3Source("compose")


def parse_generated_song(text: str) -> dict[str, str]:
    """Reject missing sung words unless the vocal direction is instrumental."""
    song = parse_song_json(protected_song_json(text) or text)
    words = re.sub(r"(?m)^\s*\[[^\]\n]+\]\s*$", "", song["lyrics"]).strip()
    if not words:
        headings = list(_HEADING.finditer(song["caption"]))
        vocals = song["caption"][headings[1].end() : headings[2].start()].strip()
        if not instrumental_only(vocals, leading=True):
            raise ValueError(
                "MiniMax Music 3 vocal song is missing lyrics. Write complete sung "
                "lyrics from the user's style and subject, with verses and a chorus. "
                "Empty lyrics are reserved for explicitly instrumental output."
            )
    return song
