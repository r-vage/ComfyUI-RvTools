"""Portable editor state. Requests are transient and never become workflow fields."""
import json
import re

from .shot_planner_pools import POSE_CATEGORIES, expression_options, is_pool_id
from .studio_traits import HEIGHT_CHOICES, MANNEQUIN_ATTRIBUTES, mannequin_options
from ..image.resolution_sizing import DIMENSIONS, SIZING, default_image_size, require_choice, require_fields, validate_size

MAX_TEXT = 65536
POSE_INSTRUCTION = """Describe only the main subject’s pose, camera angle, and framing in precise detail. Use gender-neutral terms such as “the subject” and “they.”

Explain the subject’s orientation, posture, torso rotation, head position, limb placement, joint bends, hand and foot positions, weight distribution, and points of support where visible. Specify left and right from the subject’s perspective. Describe the camera’s viewpoint, height, tilt, and framing, including how tightly the subject is cropped.

Do not describe clothing, appearance, body proportions, facial expression, hair, colors, eyes, lighting, background, environment, or other people. Do not mention nudity or exposed intimate anatomy. Refer to body parts only when necessary to explain the pose. Describe only what is visible; do not infer hidden positions.

Output one clear paragraph containing only the pose, camera angle, and framing description."""
WARDROBE_PROMPTS = {
    "wardrobe_extract_prompt": (
        "Arrange the clothing, footwear and accessories worn in <image2> on the white canvas in <image1>. "
        "Photograph each item once in a neat overhead flat lay. Match the colors, cut, patterns and fabrics. "
        "Reconstruct covered parts of the garments. Leave out the wearer, hair, body parts and background props."
    ),
    "wardrobe_edit_prompt": (
        "Edit the outfit flat lay in <image1>. Make only the requested changes. Fill cleared areas with "
        "the surrounding background or matching fabric. Keep the other items and their positions unchanged."
    ),
}
ROLES = ("face", "outfit", "front", "rear", "scene", "mask", "poses")
SHOT_RENDERS = {"generate", "render", "retake"}
RENDERS = {"restore", "portrait", "extract", "front", "rear", "match"} | SHOT_RENDERS
ACTIONS = RENDERS | {"new", "load", "list", "save", "import", "original", "attach", "approve", "use_face", "crop", "detect",
                     "size", "fit", "unfit", "unmatch",
                     "guides", "placement", "plan", "analyze", "describe", "output"}
PLANNER_CATEGORIES = ["all", *POSE_CATEGORIES]
CHOICES = {
    "mode": ["simple", "proportions", "description"], "scene_mode": ["prompt", "describe", "masked"],
    "source": ["single", "manual", "planner", "series", "references"],
    "distance": ["balanced", "close", "mid", "wide"], "body": ["any", "standing", "seated", "lying"],
    "policy": ["automatic", "shared", "per shot"], "mask_mode": ["rectangle", "connected", "paint", "combined"],
}


def defaults():
    lm = {"model": "", "context_size": 8192, "max_tokens": 1024}
    return {
        "version": 1, "name": "Character", "run": "", "revision": 0, "inherit": False,
        "size": default_image_size(), "dimensions": [], "mode": "simple",
        "traits": {k: "average" if k == "build" else "unspecified" for k in MANNEQUIN_ATTRIBUTES},
        "sources": {}, "candidates": {}, "approved": {}, "prepared": {}, "view_keys": {},
        "identity": "", "wardrobe": "", "detector": "bbox/face_yolov8n.pt", "padding": 1.65,
        "crop": [0, 0, 1, 1], "scene_mode": "prompt", "scene": "", "framing": [0.5, 0.5, 1],
        "mask_mode": "rectangle", "rect": [0.25, 0.05, 0.75, 0.95], "feather": 12, "strokes": [],
        "source": "single", "single": "", "manual": "", "count": 4, "body": "any", "distance": "balanced",
        "policy": "automatic", "seed": "42", "instruction": POSE_INSTRUCTION, "shots": [],
        "language": {"poses": dict(lm, task="builtin.direct-chat"), "scene": dict(lm, task="builtin.direct-chat"),
                     "series": dict(lm, task="builtin.image-story")},
        "sampler": {"inherit": True, "steps": 20, "cfg": 1, "sampler_name": "euler", "scheduler": "simple",
                    "denoise": 1, "negative": "", "tiled": False},
        "model": {},
    }


def editor_spec():
    import comfy.samplers
    from ..detection.detailer_models import yolo_files

    choices = {**CHOICES, "pose_category": PLANNER_CATEGORIES, "expression": expression_options()}
    return {"title": "Character Studio (Pipe)", "traits": mannequin_options(), "sizing": SIZING, "dimensions": DIMENSIONS,
            "instruction": POSE_INSTRUCTION, **WARDROBE_PROMPTS, "choices": choices, "detectors": yolo_files(),
            "samplers": comfy.samplers.KSampler.SAMPLERS, "schedulers": comfy.samplers.KSampler.SCHEDULERS}


def seed_number(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,20}", value) or int(value) >= 2**64:
        raise ValueError("Use an unsigned 64-bit decimal seed.")
    return int(value)


def bounded(value, lo, hi):
    if type(value) not in (int, float) or not lo <= value <= hi:
        raise ValueError(f"Value outside {lo}–{hi}.")
    return value


def fixed_size(width, height):
    divisor = next((d for d in (16, 8) if width % d == height % d == 0), 1)
    return dict(width=width, height=height, sizing={"mode": "fixed", "divisor": divisor})


def local_size(state):
    """Keep the last effective pixels when opening an older inherited project."""
    if state.get("inherit") is True:
        dims = state["dimensions"]
        if len(dims) == 2 and list(dims) != [state["size"]["width"], state["size"]["height"]]:
            state["size"] = fixed_size(*dims)
        state["inherit"] = False


def _validate_takes(takes, *, archived=False):
    if not isinstance(takes, list):
        raise ValueError("Invalid Studio take list.")
    for take in takes:
        require_fields(take, ("image", "prompt", "mask", "seed", "revision", "key"),
                       ("number", "slot", "shot_id", "old_number", "direction"))
        if type(take["revision"]) is not int or (archived and not {"slot", "number"} <= take.keys()):
            raise ValueError("Invalid Studio take history.")
        seed_number(take["seed"])
        for field in ("number", "slot", "old_number"):
            if field in take and (type(take[field]) is not int or not 1 <= take[field] <= 99999999):
                raise ValueError("Invalid Studio take number or shot position.")
        if "shot_id" in take and not isinstance(take["shot_id"], str):
            raise ValueError("Invalid Studio take ID.")
        if "direction" in take and not isinstance(take["direction"], str):
            raise ValueError("Invalid Studio take direction.")


def validate(state):
    template = defaults()
    # Optional fields keep existing version 1 workflows and revisions byte-for-byte compatible.
    notes = ("portrait_prompt", "body_description", "scene_draft", "wardrobe_include", "wardrobe_exclude",
             *WARDROBE_PROMPTS)
    require_fields(state, template, (*notes, "pose_category", "expression", "edit_silhouette", "face_history", "remove_background",
                                     "take_number", "pending_take", "pending_take_number", "extra_takes", "output_picks"),
                   name="Character Studio")
    if not isinstance(state.get("remove_background", False), bool):
        raise ValueError("Remove background must be on or off.")
    number = state.get("take_number", 0)
    if type(number) is not int or not 0 <= number <= 99999999:
        raise ValueError("Invalid project take number.")
    pending = state.get("pending_take", {})
    if not isinstance(pending, dict) or not all(isinstance(v, str) for v in pending.values()):
        raise ValueError("Invalid unfinished Studio take.")
    if "pending_take_number" in state:
        active = state["pending_take_number"]
        if not pending or type(active) is not int or not 1 <= active <= number:
            raise ValueError("Invalid unfinished Studio take number.")
    extra = state.get("extra_takes", [])
    if not isinstance(extra, list) or len(extra) > 100:
        raise ValueError("Invalid Studio shot history.")
    for takes in extra:
        _validate_takes(takes, archived=True)
    history = state.get("face_history", [])
    if not isinstance(history, list) or not all(isinstance(k, str) and re.fullmatch(r"[a-f0-9]{64}\.png", k) for k in history):
        raise ValueError("Invalid approved face history.")
    if not isinstance(state.get("edit_silhouette", True), bool):
        raise ValueError("Edit silhouette must be on or off.")
    for key in notes:
        value = state.get(key, "")
        if not isinstance(value, str) or len(value) > MAX_TEXT:
            raise ValueError(f"{key} must be text up to {MAX_TEXT} characters.")
    for key, default in template.items():
        if isinstance(default, (bool, list, dict, str)) and not isinstance(state[key], type(default)):
            raise ValueError(f"Invalid Studio field {key}.")
    if len(state["name"]) > 200 or not state["name"].strip():
        raise ValueError("Give the project a name of 1–200 characters.")
    if state["version"] != 1 or type(state["revision"]) is not int or state["revision"] < 0:
        raise ValueError("Expected a version 1 Studio project and a valid revision.")
    for key, values in CHOICES.items():
        require_choice(state[key], values, key)
    require_choice(state.get("pose_category", "all"), PLANNER_CATEGORIES, "Pose category")
    # Only a new plan needs the expression to still exist in the editable pool.
    if not is_pool_id(state.get("expression", "random")):
        raise ValueError("Expression must be random, off or an expression ID.")
    validate_size(state["size"])
    seed_number(state["seed"])
    # Leave height absent in old projects so saved guide and approval keys remain valid.
    require_fields(state["traits"], MANNEQUIN_ATTRIBUTES, ("body_height",))
    require_choice(state["traits"].get("body_height", "unspecified"), HEIGHT_CHOICES, "Body height")
    require_fields(state["sampler"], template["sampler"])
    require_fields(state["sources"], (), ROLES)
    poses = state["sources"].get("poses", [])
    if not isinstance(poses, list) or len(poses) > 100 or not all(isinstance(p, str) for p in poses):
        raise ValueError("Use up to 100 pose references.")
    if not all(isinstance(value, str) for value in state["view_keys"].values()):
        raise ValueError("Invalid Studio view dependency.")
    for group in ("candidates", "approved"):
        require_fields(state[group], (), ("front", "rear", "face", "outfit"))
    if len(state["dimensions"]) not in (0, 2) or any(type(n) is not int for n in state["dimensions"]):
        raise ValueError("Choose width and height together.")
    if len(state["strokes"]) > 4096:
        raise ValueError("Too many placement strokes. Use a connected mask for detailed painting.")
    for stroke in state["strokes"]:
        require_fields(stroke, ("points", "size", "erase"))
        bounded(stroke["size"], .001, 1)
        for x, y in stroke["points"]:
            bounded(x, 0, 1)
            bounded(y, 0, 1)
    require_fields(state["language"], ("poses", "scene", "series"))
    for setup in state["language"].values():
        require_fields(setup, ("task", "model", "context_size", "max_tokens"), ("quantization",))
        bounded(setup["context_size"], 1, 1048576)
        bounded(setup["max_tokens"], 1, 131072)
    for field in ("count", "feather"):
        bounded(state[field], 1 if field == "count" else 0, 100 if field == "count" else 512)
        if type(state[field]) is not int:
            raise ValueError(f"{field} must be an integer.")
    bounded(state["padding"], 1, 5)
    x, y, zoom = state["framing"]
    bounded(x, 0, 1)
    bounded(y, 0, 1)
    bounded(zoom, 1, 8)
    for field in ("rect", "crop"):
        left, top, right, bottom = state[field]
        if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
            raise ValueError(f"Adjust {field} to a nonempty rectangle inside the image.")
    shots = state["shots"]
    if len(shots) > 100 or len({s["id"] for s in shots}) != len(shots):
        raise ValueError("Use at most 100 unique shots.")
    for shot in shots:
        require_fields(shot, ("id", "prompt", "draft", "seed", "reference", "selected", "pick", "takes"),
                       ("source_revision",))
        seed_number(shot["seed"])
        if (not isinstance(shot["id"], str) or not shot["id"] or type(shot["selected"]) is not bool
                or not isinstance(shot["takes"], list)):
            raise ValueError("Invalid Studio shot.")
        _validate_takes(shot["takes"])
        if "source_revision" in shot:
            source = shot["source_revision"]
            if type(source) is not int or not any(t["revision"] == source for t in shot["takes"]):
                raise ValueError("Invalid source take for this shot.")
        if type(shot["pick"]) is not int or not -1 <= shot["pick"] < len(shot["takes"]):
            raise ValueError("Invalid selected take.")
        if not isinstance(shot["prompt"], str) or not isinstance(shot["draft"], str):
            raise ValueError("Shot directions must be text.")
    if "output_picks" in state:
        # A completion owns its revision even when two renders share the same PNG.
        picks = state["output_picks"]
        if not isinstance(picks, list) or not all(type(p) is int for p in picks) or len(set(picks)) != len(picks):
            raise ValueError("Expected distinct Studio output picks.")
        selected = set(picks)
        histories = [shot["takes"] for shot in shots] + extra
        matches = [t["revision"] for history in histories for t in history if t["revision"] in selected]
        if len(matches) != len(picks) or set(matches) != selected:
            raise ValueError("Unknown or ambiguous Studio output pick.")


def parse(raw):
    if not isinstance(raw, str) or len(raw.encode()) > 8 * 1024 * 1024:
        raise ValueError("Studio configuration must be JSON text up to 8 MiB.")
    state = json.loads(raw)
    request = state.pop("request", {})
    require_fields(request, (), ("action", "target", "token", "revision", "run", "uploads"))
    require_choice(request.get("action", "output"), ACTIONS, "Studio action")
    if not isinstance(request.get("uploads", []), list) or not isinstance(request.get("target", ""), str):
        raise ValueError("Invalid Studio request.")
    # A bad draft must not prevent the user from opening a healthy checkpoint.
    if request.get("action") not in ("list", "load"):
        validate(state)
    return state, request
