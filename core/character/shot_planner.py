"""Seeded automatic shot planning for Character Studio."""
import hashlib
import itertools
import json
import random
from collections import Counter

from .shot_planner_pools import ShotPools, load_pools


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _prompt(camera: tuple, pose: str, expression: str | None, body: str, pools: ShotPools) -> str:
    distance, height, orientation, lens, composition = camera
    overrides = pools.body_overrides.get(body, {})
    view = overrides.get("camera_orientations", {}).get(height, {}).get(
        orientation, overrides.get("orientations", {}).get(orientation, pools.orientations[orientation]))
    camera_rules = [overrides.get("distances", {}).get(distance, pools.distances[distance]),
                    overrides.get("cameras", {}).get(height, pools.cameras[height][1]),
                    view,
                    pools.lenses[distance][lens],
                    pools.compositions[composition]]
    pose_rules = [pools.poses[pose][2]]
    body_description = pools.pose_body_descriptions.get(pose, {}).get(body)
    if body_description:
        pose_rules.insert(0, body_description)
    if expression is not None:
        prefix = pools.rules.get("expression_prefix", "").strip()
        pose_rules.append(f"{prefix} {pools.expressions[expression]}".strip())
    if distance == "close":
        pose_rules.append(pools.rules["body"][body])
    sections = [
        ("CAMERA AND FRAMING", "\n".join(f"- {rule}" for rule in camera_rules)),
        ("POSE AND EXPRESSION", "\n".join(f"- {rule}" for rule in pose_rules)),
        ("CHARACTER AND REFERENCE LOCK", "The same character as the reference images"),
        ("ANATOMY AND STAGING", pools.rules["staging"]),
        ("TEXT AND SURFACE RULES", pools.rules["no_text"]),
        ("STYLE AND QUALITY", pools.rules["quality"]),
        ("FINAL OUTPUT", ("One image of the same character in the requested shot. "
         "Preserve identity, physique and wardrobe while changing only the specified shot attributes. "
         "No contact sheet, panels, inset portraits or duplicate people.")),
    ]
    return "\n\n".join(f"{title}:\n{value.strip()}" for title, value in sections if value.strip())


def _cycle(options, previous):
    """Use every eligible entry before repeating. Relax the oldest exclusions first."""
    counts = Counter(previous)
    least = min(counts[key] for key in options)
    choices = [key for key in options if counts[key] == least]
    for key in reversed(previous[-3:]):
        if len(choices) == 1:
            break
        if key in choices:
            choices.remove(key)
    return choices


def plan_shots(*, project, count, seed, selection, body_mode, pose_category, expression):
    """Return one direction and seed per shot, cycling within the chosen filters."""
    pools = load_pools()
    if expression not in ("random", "off") and expression not in pools.expressions:
        raise ValueError(f"Expression '{expression}' is missing from expressions.json. "
                         "Restore this ID or select another expression.")
    poses = {}
    for distance in pools.distances:
        matches = [key for key, (distances, bodies, _) in pools.poses.items()
                   if distance in distances and (body_mode == "any" or body_mode in bodies)
                   and (pose_category == "all" or pose_category == pools.pose_categories[key])]
        if matches:
            poses[distance] = matches
    if not poses or (selection != "balanced" and selection not in poses):
        raise ValueError("No matching poses. Change Body position, Pose category or Framing.")

    cameras = {
        distance: [(distance, height, *view)
                   for height, (_, _, compatible) in pools.cameras.items() if distance in compatible
                   for view in itertools.product(pools.orientations, pools.lenses[distance], pools.compositions)]
        for distance in poses
    }
    project = project.strip()
    rng = random.Random(int(_digest([project, "studio", seed]), 16))
    framings, camera_counts, orientations, compositions = Counter(), Counter(), Counter(), Counter()
    families, used_poses, expressions = [], [], []
    shots = []
    for index in range(1, count + 1):
        # Preserve the draw order of saved Studio plans, even for a fixed framing.
        options = {distance: keys.copy() for distance, keys in poses.items()}
        for keys in options.values():
            rng.shuffle(keys)
        distance = min(poses, key=framings.__getitem__) if selection == "balanced" else selection
        pose = _cycle(options[distance], used_poses)[0]
        pool = cameras[distance]
        least = min(camera_counts[c] for c in pool)
        available = [c for c in pool if camera_counts[c] == least]
        candidates = [c for c in available if pools.cameras[c[1]][0] not in families[-2:]] or available
        rng.shuffle(candidates)
        camera = min(candidates, key=lambda c: (orientations[c[2]], compositions[c[4]]))
        look = None if expression == "off" else expression
        if expression == "random":
            look = rng.choice(_cycle(pools.expressions, expressions))
        body = rng.choice(pools.poses[pose][1]) if body_mode == "any" else body_mode
        shot_id = f"studio/{index:04d}/{distance}"
        shot_seed = int(_digest([seed, project, shot_id])[:15], 16)
        shots.append((_prompt(camera, pose, look, body, pools), shot_seed))

        framings[distance] += 1
        camera_counts[camera] += 1
        orientations[camera[2]] += 1
        compositions[camera[4]] += 1
        families.append(pools.cameras[camera[1]][0])
        used_poses.append(pose)
        expressions.append(look)
    return shots
