"""Read and validate the editable camera, pose and expression pools for Studio."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

DISTANCE_IDS = ("close", "mid", "wide")
BODY_MODES = ("seated", "standing", "lying")
POSE_CATEGORIES = ("everyday", "sports", "sexy")
POOL_DIRECTORY = Path(__file__).resolve().parents[2] / "prompts" / "shot_planner"
POOL_FILES = ("camera.json", "poses.json", "expressions.json", "rules.json")
_MAX_FILE_BYTES = 256 * 1024
_MAX_CAMERA_KEYS = 50000
_KEY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}\Z")


@dataclass(frozen=True)
class ShotPools:
    distances: dict
    cameras: dict
    orientations: dict
    lenses: dict
    compositions: dict
    expressions: dict
    poses: dict
    pose_categories: dict
    pose_body_descriptions: dict
    body_overrides: dict
    rules: dict


def is_pool_id(value) -> bool:
    return isinstance(value, str) and _KEY_RE.fullmatch(value) is not None


def _object(value, context, *, keys=None, max_entries=128):
    if not isinstance(value, dict) or not value or len(value) > max_entries:
        raise ValueError(f"{context}: expected a non-empty object with at most {max_entries} entries.")
    if not all(is_pool_id(k) for k in value):
        raise ValueError(f"{context}: IDs must be 1–80 letters, digits, underscores, dots or hyphens.")
    if keys is not None and set(value) != set(keys):
        raise ValueError(f"{context}: expected fields {', '.join(keys)}.")
    return value


def _text(value, context, *, empty=False):
    if not isinstance(value, str) or len(value) > 4000 or (not empty and not value.strip()):
        raise ValueError(f"{context}: expected {'optional' if empty else 'non-empty'} text of at most 4000 characters.")
    return value


def _text_map(value, context, *, keys=None):
    return {k: _text(v, f"{context}.{k}") for k, v in _object(value, context, keys=keys).items()}


def _options(value, allowed, context):
    if (not isinstance(value, list) or not value or len(value) > len(allowed)
            or any(not isinstance(v, str) or v not in allowed for v in value)
            or len(set(value)) != len(value)):
        raise ValueError(f"{context}: use a non-empty list of unique values from {', '.join(allowed)}.")
    return tuple(value)


def parse_pools(snapshot: dict) -> ShotPools:
    _object(snapshot, "Shot planner files", keys=POOL_FILES)
    for filename in POOL_FILES:
        value = snapshot[filename]
        if not isinstance(value, dict) or type(value.get("schema_version")) is not int or value["schema_version"] != 1:
            raise ValueError(f"{filename}: schema_version must be 1.")
    camera = _object(snapshot["camera.json"], "camera.json")
    _object({k: v for k, v in camera.items() if k != "body_overrides"}, "camera.json", keys=(
        "schema_version", "distances", "cameras", "orientations", "lenses", "compositions"))
    distances = _text_map(camera["distances"], "camera.json.distances", keys=DISTANCE_IDS)
    distances = {key: distances[key] for key in DISTANCE_IDS}
    cameras = {}
    for key, value in _object(camera["cameras"], "camera.json.cameras").items():
        context = f"camera.json.cameras.{key}"
        _object(value, context, keys=("family", "text", "distances"))
        family = value["family"]
        if not is_pool_id(family):
            raise ValueError(f"{context}.family: expected a stable camera-family ID.")
        cameras[key] = (family, _text(value["text"], context + ".text"),
                        _options(value["distances"], DISTANCE_IDS, context + ".distances"))
    orientations = _text_map(camera["orientations"], "camera.json.orientations")
    compositions = _text_map(camera["compositions"], "camera.json.compositions")
    body_overrides = {}
    if "body_overrides" in camera:
        for body, overrides in _object(camera["body_overrides"], "camera.json.body_overrides").items():
            context = f"camera.json.body_overrides.{body}"
            if body not in BODY_MODES:
                raise ValueError(f"{context}: unknown body mode.")
            _object(overrides, context)
            allowed = {"distances": distances, "cameras": cameras, "orientations": orientations}
            for section, values in overrides.items():
                if section == "camera_orientations":
                    for camera_id, views in _object(values, f"{context}.{section}").items():
                        if camera_id not in cameras:
                            raise ValueError(f"{context}.{section}: override references an unknown camera ID.")
                        texts = _text_map(views, f"{context}.{section}.{camera_id}")
                        if not set(texts) <= set(orientations):
                            raise ValueError(f"{context}.{section}.{camera_id}: override references an unknown orientation ID.")
                    continue
                if section not in allowed:
                    raise ValueError(f"{context}: use distances, cameras, orientations or camera_orientations.")
                texts = _text_map(values, f"{context}.{section}")
                if not set(texts) <= set(allowed[section]):
                    raise ValueError(f"{context}.{section}: override references an unknown ID.")
            body_overrides[body] = overrides
    lenses = {key: _text_map(value, f"camera.json.lenses.{key}") for key, value in
              _object(camera["lenses"], "camera.json.lenses", keys=DISTANCE_IDS).items()}
    capacity = sum(sum(d in c[2] for c in cameras.values()) * len(orientations)
                   * len(lenses[d]) * len(compositions) for d in DISTANCE_IDS)
    if capacity > _MAX_CAMERA_KEYS:
        raise ValueError(f"camera.json: at most {_MAX_CAMERA_KEYS} camera combinations are supported.")
    if any(not any(d in c[2] for c in cameras.values()) for d in DISTANCE_IDS):
        raise ValueError("camera.json: every distance needs a compatible camera.")
    expressions_file = _object(snapshot["expressions.json"], "expressions.json", keys=("schema_version", "expressions"))
    expressions = _text_map(expressions_file["expressions"], "expressions.json.expressions")
    if {"random", "off"} & expressions.keys():
        raise ValueError("expressions.json: random and off are reserved expression control IDs.")
    poses_file = _object(snapshot["poses.json"], "poses.json", keys=("schema_version", "poses"))
    poses = {}
    pose_categories = {}
    pose_body_descriptions = {}
    for key, value in _object(poses_file["poses"], "poses.json.poses", max_entries=512).items():
        context = f"poses.json.poses.{key}"
        _object(value, context)
        _object({k: v for k, v in value.items() if k not in {"category", "body_descriptions"}}, context,
                keys=("distances", "body_modes", "text"))
        category = value.get("category", "everyday")
        if category not in POSE_CATEGORIES:
            raise ValueError(f"{context}.category: use everyday, sports or sexy.")
        pose_categories[key] = category
        poses[key] = (_options(value["distances"], DISTANCE_IDS, context + ".distances"),
                      _options(value["body_modes"], BODY_MODES, context + ".body_modes"),
                      _text(value["text"], context + ".text"))
        if "body_descriptions" in value:
            descriptions = _text_map(value["body_descriptions"], context + ".body_descriptions")
            if not set(descriptions) <= set(poses[key][1]):
                raise ValueError(f"{context}.body_descriptions: use only this pose's compatible body modes.")
            pose_body_descriptions[key] = descriptions
    rules = _object(snapshot["rules.json"], "rules.json")
    _object({k: v for k, v in rules.items() if k != "expression_prefix"}, "rules.json",
            keys=("schema_version", "staging", "no_text", "quality", "body"))
    if "expression_prefix" in rules:
        _text(rules["expression_prefix"], "rules.json.expression_prefix", empty=True)
    for key in ("staging", "no_text", "quality"):
        _text(rules[key], "rules.json." + key, empty=True)
    body_rules = _text_map(rules["body"], "rules.json.body")
    used_bodies = {body for _, bodies, _ in poses.values() for body in bodies}
    if not used_bodies <= set(body_rules) or not set(body_rules) <= set(BODY_MODES):
        raise ValueError("rules.json.body: provide a description for every body mode used by poses (seated, standing, lying).")
    return ShotPools(distances, cameras, orientations, lenses, compositions,
                     expressions, poses, pose_categories, pose_body_descriptions,
                     body_overrides, rules)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field/ID; give every entry a unique ID.")
        result[key] = value
    return result


def load_pools() -> ShotPools:
    if POOL_DIRECTORY.is_symlink():
        raise ValueError("The shot planner folder may not be a symlink.")
    snapshot = {}
    for name in POOL_FILES:
        path = POOL_DIRECTORY / name
        try:
            if path.is_symlink() or not path.resolve().is_relative_to(POOL_DIRECTORY.resolve()):
                raise ValueError(f"{name}: pool files may not be symlinks.")
            with path.open("rb") as handle:
                raw = handle.read(_MAX_FILE_BYTES + 1)
            if len(raw) > _MAX_FILE_BYTES:
                raise ValueError(f"{name}: file exceeds 256 KiB.")
            snapshot[name] = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
            detail = f"line {error.lineno}, column {error.colno}" if isinstance(error, json.JSONDecodeError) else type(error).__name__
            raise ValueError(f"Cannot load {name} ({detail}). Fix or restore this file in prompts/shot_planner.") from error
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from error
    return parse_pools(snapshot)


def expression_options() -> list[str]:
    # Broken pool files must not prevent reopening saved shots.
    try:
        expressions = list(load_pools().expressions)
    except ValueError:
        expressions = []
    return ["random", "off", *expressions]
