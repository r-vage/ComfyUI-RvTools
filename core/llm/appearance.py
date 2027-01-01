"""Portable identity for RGB picture assignments. The cache lasts one execution."""

import re
from collections import Counter
from weakref import WeakKeyDictionary

from ..image.image_helpers import picture_key
from .result_review import review, unusable

TRAITS = (
    "Identify the subject for continuity across different shots. Use only clearly visible, distinctive "
    "features such as face shape, hair, clothing, accessories, colors or markings. Describe each detail "
    "once. Omit pose, gaze, expression, action, framing, surroundings and lighting. Never inventory body "
    "parts or infer hidden details."
)
_REQUEST = (
    "Write one short paragraph of up to three sentences about this subject's appearance. "
    "Use at most 50 words. No lists or headings."
)
_RETRY = (
    "Choose the two most recognizable features visible in this picture. Combine them in a single "
    "sentence of at most 25 words and stop."
)


def _short_draft(text: str) -> str:
    # A model can keep the same sentence stem while changing its ending on every line.
    # Never present such an inventory as a proposed identity or pass it to the scene writer.
    if len(text) > 768:
        return ""
    words = re.findall(r"\w+", text.casefold())
    if len(words) > 96:
        return ""
    phrases = Counter(zip(words, words[1:], words[2:], words[3:]))
    return "" if any(count >= 4 for count in phrases.values()) else text


_EXCLUDE = re.compile(
    r"(?i)\b(?:portrait|close[- ]?up|head[- ]and[- ]shoulders|framing|shot|camera|angle|perspective|"
    r"background|backdrop|lit|lighting|light source|gaze|posing|posed|pose|looking|facing|standing|sitting|"
    r"seated|kneeling|smiling|cropped|mid[- ]shot|full[- ]body|foreground|behind|wall|outdoors|indoors|"
    r"(?:hands?|fingers?|gloves?)\s+(?:(?:are|is|held|rests?|resting|placed|partly|partially|lightly)\s+){0,3}"
    r"(?:near|on|by|across|over|cover(?:s|ing)?|touch(?:es|ing)?)\s+"
    r"(?:(?:the|their|his|her|one|left|right|lower|upper)\s+){0,2}(?:face|cheeks?|chin|temples?|mouth|lips?|eyes?)|"
    r"(?:hands?|arms?|fingers?|legs?|head|shoulders?)\s+(?:(?:are|is|held|loosely|tightly)\s+){0,3}"
    r"(?:clasped|folded|crossed|raised|tilted|turned|extended|resting|interlocked|behind|in front)|"
    r"(?:clasps?|crosses|folds|raises|tilts)\s+(?:her|his|their|both|the)\s+(?:hands|arms|head|legs))\b"
)

# Loop expansion preserves the display ID and shares the queue's DynamicPrompt.
# Keep only text and content keys. Releasing that execution releases its entries.
_scene_traits = WeakKeyDictionary()


def scene_reference(images, generate, *, dynprompt, node_id, model, max_image_side, cache=None):
    """Leave multiple distinct targets to timeline image assignment."""
    first = images[0]
    key = picture_key(first)
    if any(picture_key(other) != key for other in images[1:]):
        return None
    if cache is None:
        if dynprompt is None or node_id is None:
            return describe([first], generate)
        cache = _scene_traits.setdefault(dynprompt, {})
        node_id = dynprompt.get_display_node_id(str(node_id))
    slot = (node_id, model, max_image_side, key)
    if slot not in cache:
        cache[slot] = describe([first], generate)["entries"][key]
    return {"version": 1, "entries": {key: cache[slot]}}


def describe(images, generate):
    entries = {}

    def validate(text):
        parts = re.split(r"(?<=[.!?])\s+|,\s+(?=(?:with |in |against |looking |standing |facing ))", _short_draft(text))
        safe = " ".join(part.strip() for part in parts if not _EXCLUDE.search(part))
        if unusable(safe):
            raise ValueError(
                "The reference image needs a short appearance description. Enter a few distinctive visible traits once, without pose, framing or surroundings."
            )
        return safe

    for image in images:
        key = picture_key(image)
        if key in entries:
            continue
        for request in (_REQUEST, _RETRY):
            raw = generate(image, request)
            try:
                entries[key] = validate(raw)
                break
            except ValueError as error:
                if request == _RETRY:
                    entries[key] = review(
                        _short_draft(raw), str(error), validate, lambda item=image: _short_draft(generate(item, _RETRY))
                    )
    return {"version": 1, "entries": entries}
