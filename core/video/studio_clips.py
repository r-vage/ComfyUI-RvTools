"""Native LTX and Wan clip planning, reference fitting and precise timeline cuts."""
from dataclasses import replace

from . import ltx_timeline as ltx
from . import wan_native as wan
from .video_source_guidance import VACE

FPS = {ltx.FAMILY: ltx.FPS, **wan.FPS}


def is_studio_clip(plan):
    return isinstance(plan, dict) and plan.get("kind") in (ltx.KIND, wan.KIND)


def mode_key(family):
    return wan.mode_key(family) if family in wan.FPS else "ltx_mode"


def part_seconds(config):
    return config["wan_seconds" if config["model"] in wan.FPS else "ltx_seconds"]


def end_key(family):
    if family == VACE:
        return "vace_end"
    if family in wan.FPS:
        return "wan_end"
    return "ltx_end" if family == ltx.FAMILY else "h3_end"


def last_references(rows, family, indices, media=()):
    """Resolve the same endpoint IDs for planning and saved-prefix reuse."""
    paired = {m["end_for"]: m["id"] for m in media if m.get("end_for")}
    children = set(paired.values())
    pictures = [key for key in indices if key not in children]
    positions = {key: i for i, key in enumerate(pictures)}
    key = end_key(family)
    for i, row in enumerate(rows):
        if row.get(key):
            yield row[key]
        elif row.get("image") in paired:
            yield paired[row["image"]]
        elif i + 1 < len(rows):
            yield rows[i + 1].get("image")
        else:
            start = positions.get(row.get("image"))
            yield pictures[min(start + 1, len(pictures) - 1)] if start is not None else None


def render_length(family, keep):
    # Request a trailing boundary picture and keep the exact editorial frame count.
    grid = 4 if family in wan.FPS else 8
    return ((keep + grid - 1) // grid) * grid + 1


def ranges(plan):
    settings, family = plan["settings"], plan["family"]
    is_wan = plan["kind"] == wan.KIND
    label = "Wan" if is_wan else "LTX"
    if (plan.get("version") != 1 or family not in FPS or (family in wan.FPS) != is_wan
            or plan.get("fps") != FPS[family]
            or settings.get("mode") not in (wan.modes(family) if is_wan else ltx.MODES)):
        raise ValueError(f"Invalid native {label} plan.")
    if not is_wan:
        ltx.validate_upscaler(settings)
    result = []
    for part in plan["clips"]:
        start, keep = part["start"], part["keep"]
        if (type(start) is not int or type(keep) is not int or not 1 <= keep <= 15 * FPS[family]
                or type(part["render"]) is not int or part["render"] != render_length(family, keep)
                or type(part.get("opening")) is not bool or type(part.get("closing")) is not bool
                or not isinstance(part.get("prompt"), str)):
            raise ValueError(f"Invalid native {label} part length.")
        result.append((start, keep))
    if sum(count for _, count in result) != plan["total_frames"]:
        raise ValueError(f"Native {label} part lengths disagree with the timeline.")
    return result


def check_references(plan, count):
    mode = plan["settings"]["mode"]
    for clip in plan["clips"]:
        for key, needed in (("image_index", mode != wan.TEXT), ("end_index", mode == wan.PAIR)):
            slot = clip.get(key)
            if (needed and (type(slot) is not int or not 0 <= slot < count)) or (not needed and slot is not None):
                raise ValueError(f"{plan['family']} refers to an unavailable reference image.")


def pictures(data, part, previous, width, height):
    """Fit the guides to the visible canvas before adding the model's grid padding."""
    from torch.nn.functional import pad
    from .reference_fit import fit_reference
    from .video_guided_conditioning import _last_picture

    def fitted(image):
        pixels = fit_reference(image, data.plan["source_metadata"], data.width, data.height, legacy_crop="center")
        dx, dy = width - data.width, height - data.height
        if not dx and not dy:
            return pixels
        border = dx // 2, dx - dx // 2, dy // 2, dy - dy // 2
        return pad(pixels.movedim(-1, 1), border, mode="replicate").movedim(1, -1)

    start = end = None
    continued = part["image_index"] is not None and not part["opening"]
    if continued:
        if previous is None or previous.get_frame_count() != part["start"]:
            raise ValueError("Resume from the preceding part to continue this shot.")
        start = fitted(_last_picture(previous, data.plan["fps"]))
    elif part["image_index"] is not None:
        start = fitted(data.images[part["image_index"]])
    if part["end_index"] is not None and part["closing"]:
        end = fitted(data.images[part["end_index"]])
    return start, end, int(continued)


def retained_frames(data, part, frames, width, height, first):
    """Drop a repeated start and keep both guided endpoints even for off-grid cuts."""
    if tuple(frames.shape[:3]) != (part["render"], height, width):
        raise ValueError(f"Unexpected {data.plan['family']} decode size. Check the model, video VAE and scaling.")
    x, y = (width - data.width) // 2, (height - data.height) // 2
    frames = frames[:, y:y + data.height, x:x + data.width]
    keep = part["keep"]
    if part["end_index"] is not None and part["closing"] and keep > 1:
        import torch
        indices = torch.linspace(first, len(frames) - 1, keep).round().long()
        return frames.index_select(0, indices.to(frames.device))
    return frames[first:first + keep]


def prompts(timeline, directions, sound):
    fps = timeline.plan["fps"]
    result = []
    offset = 0
    groups = [g.shots for g in timeline.shot_groups] or [(s,) for s in timeline.scenes]
    for shots in groups:
        lines = [timeline.global_prompt.strip()]
        for shot in shots:
            text = directions[offset].strip()
            offset += 1
            if len(shots) > 1:
                text = f"[{(shot.start - shots[0].start) / fps:.3f}s] {text}"
            lines.append(text)
        if ltx.is_ltx(timeline.plan) and sound.strip():
            lines.append("Audio: " + sound.strip())
        result.append("\n".join(filter(None, lines)))
    return result


def timeline(state, shots, sources, indices, images, soundtrack, transitions):
    from .video_scene_transitions import resolve_transitions
    from .video_timeline import SHOT_MODES, VideoTimeline, _group_shots

    config = state["planning"]
    family = config["model"]
    fps = FPS[family]
    mode = config[mode_key(family)]
    is_wan = family in wan.FPS
    seconds = part_seconds(config)
    limit = seconds * fps
    settings = {"mode": mode}
    if is_wan:
        if family == wan.WAN21 and mode != wan.TEXT:
            settings["vision"] = config["wan_vision"]
    else:
        settings["upscaler"] = config["ltx_upscaler"] if config["ltx_upscale"] and mode != wan.PAIR else None
    if mode == wan.TEXT:
        shots = tuple(replace(s, image=None) for s in shots)
    elif any(s.image is None for s in shots):
        raise ValueError(f"Assign a reference to every shot or choose Text to video for {family}.")
    ends = {}
    if mode == wan.PAIR:
        if len(images) < 2:
            raise ValueError("Add two reference images for First and last, or choose First frame.")
        last = last_references(state["shots"], family, indices, state["media"])
        for i, (key, shot) in enumerate(zip(last, shots, strict=True)):
            if not isinstance(key, str) or key not in indices:
                raise ValueError(f"Replace the missing last reference on shot {i + 1}.")
            if shot.end - shot.start < 2:
                raise ValueError(f"Shot {i + 1} needs at least two visible frames for First and last at {fps} FPS.")
            ends[shot.start] = indices[key]

    boundaries = resolve_transitions(shots, transitions, h3=False, protect_source_edits=False)
    groups = ()
    scenes = shots
    # Each first/last pair needs its own two endpoint guides.
    if mode != wan.PAIR and config["shot_mode"] == SHOT_MODES[1]:
        groups = _group_shots(shots, family, mode, limit, limit, 0, 0, None, False, boundaries, {})
        scenes = tuple(replace(g.shots[0], end=g.shots[-1].end) for g in groups)
    clips = []
    for i, scene in enumerate(scenes):
        # Balance technical splits so a few excess frames never create a tiny last part.
        length = scene.end - scene.start
        count = (length + limit - 1) // limit
        start = scene.start
        for n in range(1, count + 1):
            end = scene.start + round(length * n / count)
            keep = end - start
            clips.append({"part": i, "start": start, "keep": keep, "render": render_length(family, keep),
                          "opening": n == 1, "closing": n == count, "prompt": scene.prompt,
                          "image_index": scene.image, "end_index": ends.get(scene.start)})
            start = end
    total = shots[-1].end
    metadata = {"sources": sources, "guidance": mode, "image_assignment": state.get("image_assignment"),
                "scene_sources": [s.source for s in scenes], "scene_images": [s.image for s in scenes],
                "scene_boundaries": [s.start for s in shots[1:]], "scene_transitions": list(boundaries.values())}
    if ends:
        metadata["scene_end_images"] = [ends[s.start] for s in scenes]
    if groups:
        metadata.update(shot_start_frames=[[s.start for s in g.shots] for g in groups],
                        max_group_seconds=seconds)
    report = (f"{family} · {mode} · Shots {len(shots)} · Render parts {len(clips)}\n"
              f"{total} retained frames at {fps} FPS")
    if is_wan:
        report += " · " + ("High → low noise" if family == wan.DUAL else "Single model")
    else:
        report += " · " + ("2× spatial upscale" if settings["upscaler"] else "Single pass")
    plan = {"kind": wan.KIND if is_wan else ltx.KIND, "version": 1, "family": family, "fps": fps, "total_frames": total,
            "settings": settings, "source_metadata": metadata,
            "clips": clips, "report": report}
    return VideoTimeline(plan, scenes, images, soundtrack, None, report, state["direction"], groups)
