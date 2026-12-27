"""Keep explicit subject notes in the photo series."""

import re

# String Multiline may prepend the connected identity notes on the same line.
_FIELD = re.compile(r"(?i)(?<!\S)(?:subject|proportions)[ \t]*[:：][ \t]*(.*)")


def split_traits(brief):
    """Separate the user-supplied description from pose and camera directions."""
    directions, traits = [], []
    for line in brief.splitlines():
        match = _FIELD.search(line)
        if not match:
            directions.append(line)
            continue
        for piece in re.split(r"(?i)[,;]\s*(?:and\s+)?", match[1]):
            value = piece.strip().rstrip(". ")
            if value.casefold() not in {"", "-", "n/a", "none"}:
                traits.append(value)
        directions.append(line[: match.start()].rstrip())
    return ("\n".join(directions).strip() if traits else brief), traits


def missing_traits(traits, opening, detail):
    """Preserve supplied traits once, regardless of the scene."""
    existing = f"{opening} {detail}".casefold()
    selected = []
    for value in traits:
        if value.casefold() not in existing:
            selected.append(value)
            existing += " " + value.casefold()
    return ", ".join(selected)


# Only the wardrobe uses framing. A full-length portrait still shows the entire outfit.
