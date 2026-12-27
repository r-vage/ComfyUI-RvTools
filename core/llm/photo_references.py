"""Read the portrait, clothing and scene independently for still-image tasks."""

import json
from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock

from .appearance import picture_key
from .generation_control import check_cancelled
from .image_inputs import prepare_images
from .result_review import review
from .task_stages import render
from .scene_motion import parse_scene_response

_FACE_FIELDS = {
    "subject": "noun phrase for the person with their apparent age",
    "hair": "hair color and style",
    "facial_features": "distinctive features of the face",
}
_OUTFIT_FIELDS = {"wardrobe": "exact visible wearable pieces, colors, patterns, materials and cut"}
_MISSING = {"", "none", "n/a", "-", "unknown", "not visible"}
# Validated phrases only. Never retain images, models, briefs or private review edits.
_recent = OrderedDict()
_lock = Lock()


def _phrases(*values):
    return ", ".join(value.rstrip(". ") for value in values if value)


_GARMENT_KEYS = {
    "garment",
    "type",
    "item",
    "name",
    "garments",
    "pieces",
    "clothing",
    "color",
    "colors",
    "pattern",
    "patterns",
    "material",
    "materials",
    "fabric",
    "cut",
    "style",
    "fit",
    "length",
    "sleeves",
    "neckline",
    "top",
    "bottom",
    "dress",
    "shoes",
    "footwear",
    "accessories",
}


def _wardrobe(value):
    """Some VLMs split the requested phrase into separate garment attributes."""
    if isinstance(value, dict):
        value = [v for k, v in value.items() if k.casefold() in _GARMENT_KEYS]
    if isinstance(value, list):
        parts = [
            _phrases(*(v for k, v in item.items() if k.casefold() in _GARMENT_KEYS and isinstance(v, str)))
            if isinstance(item, dict)
            else item
            for item in value
        ]
        return _phrases(*(part for part in parts if isinstance(part, str) and part.strip().casefold() not in _MISSING))
    return value


class Reader:
    def __init__(self, observe, instance, max_side, node_id, options, *, task):
        self.task = task
        self.observe = observe
        self.instance = instance
        self.max_side = max_side
        self.seen = {}
        # The native signature covers the encoder, optional projector, devices and ordered LoRAs.
        # Backends without an equivalent stable identity only reuse observations within this run.
        signature = getattr(instance, "cache_key", None) if getattr(instance, "is_comfyui", False) else None
        self.scope = (node_id, signature, options) if signature and node_id is not None else None

    def read(self, image, instruction, fields, caption=""):
        check_cancelled()
        request = (
            instruction + "\nFill this JSON object. Use one short string per key, no nested objects. "
            "Return only the object.\n" + json.dumps(fields)
        )
        key = None
        if image is not None:
            limit = 1024 if fields is _OUTFIT_FIELDS else 640
            side = min(self.max_side or limit, limit)
            if self.max_side or max(image.shape[1:3]) > side:
                image = prepare_images(image, self.instance, side)
            key = (self.scope, self.task.revision, request, tuple(picture_key(frame) for frame in image))
            if key in self.seen:
                return self.seen[key]
            if self.scope:
                with _lock:
                    if key in _recent:
                        _recent.move_to_end(key)
                        return _recent[key]
        elif caption.strip():
            request += "\n\nSource description:\n" + caption
        else:
            return {}

        def validate(raw, *, accept_partial=False):
            data = parse_scene_response(raw)
            if isinstance(data, dict) and "wardrobe" in fields and "wardrobe" in data:
                data["wardrobe"] = _wardrobe(data["wardrobe"])
            if (
                not isinstance(data, dict)
                or not accept_partial
                and any(not isinstance(data.get(k), str) for k in fields)
            ):
                raise ValueError("Supply a short text value for every requested reference field.")
            facts = {
                k: " ".join(data[k].split())
                for k in fields
                if isinstance(data.get(k), str) and data[k].strip().casefold() not in _MISSING
            }
            if not facts or any("<think>" in value.casefold() for value in facts.values()):
                raise ValueError("Supply the requested reference details.")
            return facts

        def keep(raw):
            # A single descriptive phrase is also usable for the selected source.
            if not raw.lstrip().startswith(("{", "[", "```")):
                raw = json.dumps({next(iter(fields)): raw})
            return validate(raw, accept_partial=True)

        def retry():
            correction = "\n" + render(self.task, "reference_retry")
            return self.observe(image, request + correction, instruction)

        raw = self.observe(image, request, instruction)
        try:
            facts = validate(raw)
        except ValueError:
            raw = retry()
            try:
                facts = validate(raw)
            except ValueError as error:
                return review(raw, str(error), validate, retry, ignore=keep)
        if key is not None:
            self.seen[key] = facts
            if self.scope:
                with _lock:
                    _recent[key] = facts
                    if len(_recent) > 32:
                        _recent.popitem(last=False)
        return facts


@dataclass(frozen=True)
class Profile:
    subject: str
    wardrobe: str
    setting: str
    assigned_outfit: bool


@dataclass(frozen=True)
class References:
    face: str
    outfit: str

    def scene_instruction(self, task):
        identity = (
            "Omit the source person's identity, face, hair, build and profession."
            if self.face
            else "Include the visible subject's physical appearance and hair."
        )
        wardrobe = (
            "Omit all clothing, footwear and worn accessories, including colors and uniform details."
            if self.outfit
            else "Include the source subject's clothing, colors and worn accessories."
        )
        return render(task, "setting", identity=identity, wardrobe=wardrobe)

    def profile(self, reader, image, caption=""):
        fields = {
            "setting": "place or backdrop",
            "background": "stationary objects behind the subject",
            "light": "lighting",
        }
        if not self.face:
            fields["subject"] = "subject's physical features, hair or distinguishing marks"
        if not self.outfit:
            fields.update(_OUTFIT_FIELDS)
        scene = reader.read(image, self.scene_instruction(reader.task), fields, caption)
        return Profile(
            self.face or scene.get("subject", ""),
            self.outfit or scene.get("wardrobe", ""),
            _phrases(*(scene.get(k) for k in ("setting", "background", "light"))),
            bool(self.outfit),
        )


def pair(scenes, faces, outfits, reader):
    """Broadcast single references and pair batches by position without constructing a cross product."""
    count = max(len(scenes), len(faces), len(outfits))
    for role, values in (("scenes", scenes), ("portraits", faces), ("outfits", outfits)):
        if len(values) not in (0, 1, count):
            raise ValueError(f"Received {len(values)} {role}. Supply one or {count} to match the other references.")

    def broadcast(values, empty):
        return values if len(values) == count else (values or [empty]) * count

    portraits = [
        _phrases(*reader.read(image, render(reader.task, "portrait"), _FACE_FIELDS).values()) for image in faces
    ]
    garments = [reader.read(image, render(reader.task, "outfit"), _OUTFIT_FIELDS)["wardrobe"] for image in outfits]
    return [
        (scene, References(face, outfit))
        for scene, face, outfit in zip(
            broadcast(scenes, None), broadcast(portraits, ""), broadcast(garments, ""), strict=True
        )
    ]
