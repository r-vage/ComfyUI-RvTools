"""Studio body controls. Read the attribute table from existing editable presets."""
import json
from pathlib import Path
from typing import NamedTuple

_ROOT = Path(__file__).resolve().parents[2]
_TRAITS = _ROOT / "prompts/character_sheets.json"
_DEFAULTS = _ROOT / ".defaults/prompts/character_sheets.json.example"
MANNEQUIN_ATTRIBUTES = ("gender", "build", "muscularity", "breast_size", "chest_breadth", "hip_width", "buttock_size")


class Stature(NamedTuple):
    """Artistic guide landmarks measured down from the crown as fractions of standing height."""
    chin: float
    waist: float
    hips: float
    knees: float
    description: str


STATURES = {
    "short": Stature(.139, .360, .540, .730, "short adult stature with shorter legs relative to the torso"),
    "medium": Stature(.130, .346, .512, .707, "average adult height with balanced leg and torso lengths"),
    "tall": Stature(.119, .324, .475, .680, "tall adult stature with longer legs relative to the torso"),
}
HEIGHT_CHOICES = ("unspecified", *STATURES)


def mannequin_options():
    path = _TRAITS if _TRAITS.exists() else _DEFAULTS
    if path.stat().st_size > 65536:
        raise ValueError("character_sheets.json must be at most 64 KiB.")
    try:
        rules = json.loads(path.read_bytes())
        if rules["schema_version"] != 1:
            raise ValueError("schema_version must be 1")
        attributes = rules["mannequin_attributes"]
        # Earlier customized files may predate the hourglass build.
        if "hourglass" not in attributes["build"]:
            defaults = json.loads(_DEFAULTS.read_bytes())
            attributes["build"]["hourglass"] = defaults["mannequin_attributes"]["build"]["hourglass"]
        for name in MANNEQUIN_ATTRIBUTES:
            entries = attributes[name]
            if not isinstance(entries, dict) or not 0 < len(entries) <= 256:
                raise ValueError(f"{name} must contain 1–256 selection descriptions")
            for option, text in entries.items():
                if (not isinstance(option, str) or not 0 < len(option) <= 80
                        or option != option.strip() or any(ord(char) < 32 for char in option)
                        or option == "unspecified"):
                    raise ValueError(f"{name} selection names must contain 1–80 characters without edge whitespace "
                                     "or control characters. The name 'unspecified' is reserved.")
                if not isinstance(text, str) or not 0 < len(text) <= 1000:
                    raise ValueError(f"{name}/{option} must contain 1–1000 characters")
        if "average" not in attributes["build"]:
            raise ValueError("build must include the default average selection")
        # Height has fixed geometric presets, independent of the editable build names.
        options = {name: ("unspecified", *attributes[name]) for name in MANNEQUIN_ATTRIBUTES}
        return {"gender": options.pop("gender"), "body_height": HEIGHT_CHOICES, **options}
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Invalid character_sheets.json: {error}") from error


def attribute_prompt(selected):
    """Describe the active selectors without copying guide instructions or free text."""
    nouns = {
        "gender": "presentation", "build": "build", "muscularity": "muscle definition",
        "breast_size": "breasts", "chest_breadth": "ribcage", "hip_width": "hips", "buttock_size": "buttocks",
    }
    phrases = {
        ("gender", "female"): "Adult woman", ("gender", "male"): "Adult man",
        ("gender", "androgynous"): "Androgynous adult", ("build", "hourglass"): "hourglass figure",
        ("breast_size", "flat"): "flat chest", ("breast_size", "medium"): "medium-sized breasts",
        ("chest_breadth", "medium"): "medium-width ribcage", ("hip_width", "medium"): "medium-width hips",
        ("buttock_size", "medium"): "medium-sized buttocks",
    }
    parts = []
    for name in MANNEQUIN_ATTRIBUTES:
        if name in selected:
            value = selected[name]
            parts.append(phrases.get((name, value), f"{value} {nouns[name]}"))
    stature = STATURES.get(selected.get("body_height"))
    if stature:
        parts.append(stature.description)
    return ", ".join(parts) + "." if parts else ""
