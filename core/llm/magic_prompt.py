"""Ideogram 4.6 caption protocol, independent of the ComfyUI extras version."""

import json
import math
import re
from io import BytesIO

import numpy as np
import torch
from PIL import Image

from .common import repair_model_output_encoding, strip_thinking_tags
from .prompt_flow import user_message

_EDIT_KEYS = (
    "high_level_instruction",
    "content_change_instructions",
    "content_that_stay_the_same",
    "style_change_instructions",
    "style_that_stay_the_same",
)
_ELEMENT_KEYS = ("type", "text", "desc", "color_palette")


def ratio(width, height):
    if min(width, height) <= 0:
        raise ValueError("Magic Prompt needs positive dimensions.")
    if max(width, height) > 6 * min(width, height):
        return "6:1" if width > height else "1:6"
    divisor = math.gcd(width, height)
    return f"{width // divisor}:{height // divisor}"


def framing(value):
    if value.strip().lower() == "auto":
        return "auto"
    match = re.fullmatch(r"\s*([0-9]{1,6})\s*[:xX]\s*([0-9]{1,6})\s*", value)
    if not match:
        raise ValueError("Use auto, a ratio such as 3:2, or dimensions such as 1536x1024.")
    return ratio(*map(int, match.groups()))


def reference(batch):
    if max(batch.shape[1:3]) <= 1024:
        return batch
    pixels = (batch[0] * 255).round().clamp(0, 255).to(device="cpu", dtype=torch.uint8)
    with Image.fromarray(pixels.numpy()) as picture, BytesIO() as data:
        picture.thumbnail((1024, 1024))
        picture.save(data, "JPEG", quality=90)
        data.seek(0)
        with Image.open(data) as decoded:
            return torch.from_numpy(np.array(decoded.convert("RGB"))).float().div_(255).unsqueeze(0)


def pair_faces(scenes, faces):
    if scenes and len(faces) not in (0, 1, len(scenes)):
        raise ValueError("Magic Prompt needs one face or one face per scene.")
    count = len(scenes) or len(faces)
    return faces if len(faces) > 1 else (faces or [None]) * max(1, count)


def _object(text):
    # The general prose cleaner unwraps {"prompt": ...}. Keep the JSON envelope.
    answer, _ = strip_thinking_tags(repair_model_output_encoding(text))
    decoder = json.JSONDecoder()
    for start in re.finditer(r"\{", answer):
        try:
            obj, _ = decoder.raw_decode(answer, start.start())
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    raise ValueError("Magic Prompt returned no JSON object. Try a higher token limit or another seed.")


def _ordered(entries, keys, *, extras=False):
    if not isinstance(entries, list) or not all(isinstance(item, dict) for item in entries):
        raise ValueError("Magic Prompt expected a list of caption objects.")
    return [
        {key: item[key] for key in ((*keys, *item) if extras else keys) if key in item and key != "bbox"}
        for item in entries
    ]


def _edit(data):
    instruction = data.get("instruction_caption")
    if not isinstance(instruction, dict) or not any(key in instruction for key in _EDIT_KEYS):
        raise ValueError("Magic Prompt needs an instruction_caption object.")
    result = {}
    for key in _EDIT_KEYS:
        if key in instruction:
            value = instruction[key]
            result[key] = _ordered(value, ("type", "desc")) if isinstance(value, list) else value
    return {"instruction_caption": result}


def _caption(data):
    data.pop("aspect_ratio", None)
    composition = data.get("compositional_deconstruction", {})
    if not isinstance(composition, dict) or not (composition or data.get("high_level_description")):
        raise ValueError("Magic Prompt returned an incomplete caption.")
    if "elements" in composition:
        composition["elements"] = _ordered(composition["elements"], _ELEMENT_KEYS, extras=True)
    return data


def instructions(text):
    pieces = re.split(r"(?m)^\[(brief|caption|edit)\]\s*$", text)
    sections = {name: content.strip() for name, content in zip(pieces[1::2], pieces[2::2])}
    if len(pieces) != 7 or pieces[0].strip() or len(sections) != 3 or not all(sections.values()):
        raise ValueError("Magic Prompt instructions need [brief], [caption] and [edit] sections.")
    sections["edit"] += "\n"
    return sections


def write(task, prompt, scene, face, aspect, generate):
    systems = instructions(task.definition["instructions"])
    prompt = user_message(task, prompt)
    images = tuple(item for item in (scene, face) if item is not None)
    if images:
        ratios = "\n".join(f"  image {i}: {ratio(item.shape[2], item.shape[1])}" for i, item in enumerate(images, 1))
        if face is not None and scene is None:
            prompt = (
                "Turn image 1 into the requested portrait while preserving the subject’s facial identity. " + prompt
            )
        elif face is not None:
            prompt = "Edit image 1 using the person's facial identity from image 2. " + prompt
        text = f"REFERENCE IMAGE ASPECT RATIOS:\n{ratios}\n\nUSER PROMPT:\n{prompt}"
        data = _edit(_object(generate(systems["edit"], text, tuple(map(reference, images)))))
    else:
        prefix = f"Aspect ratio: {framing(aspect)}\nPrompt: "
        brief = _object(generate(systems["brief"], prefix + prompt, None)).get("prompt")
        if not isinstance(brief, str) or not brief.strip():
            raise ValueError("Magic Prompt needs a nonempty prompt in the generated brief.")
        data = _caption(_object(generate(systems["caption"], prefix + brief, None)))
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
