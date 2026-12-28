"""Read-only run import and conservative prefix reuse for Creator revisions."""
from copy import deepcopy
from dataclasses import replace
from itertools import groupby

from comfy_api.latest import InputImpl

from ..image.image_helpers import picture_key
from ..storage.json_store import read_json_object
from .creator_media import audio_key
from .creator_planner import part_map
from .creator_state import parse_state, shot
from .minimax_h3_clips import H3ClipPlan
from .minimax_h3_segment_plan import PLAN_KIND
from .video_checkpoint import load_checkpoint, render_inputs
from .video_part_prompts import _part_rows, apply_prompt_edits
from .video_resume import plan_ranges
from .video_run import media_root, run_revision
from .video_run_history import selected_run_path
from .video_source_guidance import GUIDED_MODELS, is_guided
from .video_timeline import model_path
from .wan_timeline import WAN_KIND, wan_parts


def metadata(plan):
    return (plan.source_metadata if isinstance(plan, H3ClipPlan) else plan.get("source_metadata")) or {}


def legacy_state(data):
    plan = data.plan
    kind, fps, ranges = plan_ranges(plan)
    parts = _part_rows(kind, plan, fps, data.prompts, data.first_part_prompt)
    meta = metadata(plan)
    if isinstance(plan, H3ClipPlan):
        rows = [(c.part, c.image_index) for c in plan.clips]
    elif is_guided(plan):
        rows = [(c["part"], c.get("image_index")) for c in plan["clips"]]
    elif plan["kind"] == WAN_KIND:
        rows = [(t["image_index"], t["image_index"]) for t in wan_parts(plan)]
    else:
        rows = [(t["prompt_index"], t["prompt_index"]) for t in plan["tasks"]]
    shots = []
    ids = [f"saved-image:{i}" for i in range(len(data.images or []))]
    # A long scene can have distinct part-level replacements. Keep their boundaries.
    for _, group in groupby(range(len(parts)), key=lambda i: (rows[i], parts[i]["prompt"])):
        indices = list(group)
        i = indices[0]
        scene, image = rows[i]
        if image is None and scene < len(meta.get("scene_images", [])):
            image = meta["scene_images"][scene]
        image_id = ids[image] if image is not None and 0 <= image < len(ids) else None
        row = shot(sum(ranges[j][1] for j in indices) / fps, parts[i]["prompt"], image_id, "saved")
        row["id"] = f"saved-shot:{i}"
        shots.append(row)
    for row in meta.get("scene_transitions", []):
        n = row["after_scene"]
        if 0 < n < len(shots):
            shots[n - 1]["transition"] = {"motion": "continue" if row["continue"] else "new",
                                          "influence": row["previous_prompt"], "picture": row["picture"],
                                          "seconds": row["seconds"]}
    return parse_state({"version": 1, "shots": shots, "picture_ids": ids, "fps": fps, "automatic": False,
                        "width": data.width, "height": data.height, "resolution": "custom", "legacy": True,
                        "transition": {"motion": "new"}, "video": {"motion": is_guided(plan)}})


def open_run(path):
    path = selected_run_path(path)
    manifest = read_json_object(path)
    revision = run_revision(path, manifest)
    data = load_checkpoint(str(path))
    if revision != run_revision(path):
        raise ValueError("The run changed while opening it. Reload before editing.")
    saved = metadata(data.plan).get("creator")
    state = parse_state(saved) if saved else legacy_state(data)
    warnings = []
    if not saved:
        warnings.append("Reconstructed from the checkpoint. Original untrimmed media and separate prompt drafts may be missing.")
        if manifest.get("workflow"):
            from .video_run_report import _document

            try:
                workflow = _document(media_root(path.parent, manifest), manifest, "workflow")
                state["archived_sources"] = [node["type"] for node in workflow.get("nodes", [])
                                             if node.get("type", "").startswith(("Load Video ", "Load Image ", "Load Audio "))]
            except (OSError, ValueError):
                warnings.append("Archived source workflow unavailable.")
    controls = state.get("controls", {}).copy()
    if not saved:
        controls["shot_mode"] = "Separate at cuts"
        controls["guidance"] = metadata(data.plan).get("guidance", "First frame")
        if isinstance(data.plan, H3ClipPlan):
            clips = data.plan.clips
            controls.update(opening_warmup=clips[0].crop_start / data.fps,
                            warmup=clips[min(1, len(clips) - 1)].crop_start / data.fps)
        elif data.plan.get("kind") == WAN_KIND:
            controls.update(wan_context=data.plan["context_length"], wan_overlap=data.plan["overlap_frames"])
        elif data.plan.get("kind") == PLAN_KIND:
            controls.update(opening_warmup=data.plan.get("opening_warmup_frames", 0) / data.fps,
                            warmup=data.plan.get("warmup_frames", 0) / data.fps,
                            h3_capacity=data.plan.get("max_render_frames", 362))
    if isinstance(data.plan, dict) and data.plan.get("conditioning_family") == "ref2va_active_reference":
        # Older lip-sync runs used the later warmup even for part one. Match
        # the sampled frames when editing or reusing their completed parts.
        prefix = data.plan["tasks"][0]["crop_start_frames"]
        if round(controls.get("opening_warmup", 0) * data.fps) != prefix:
            controls["opening_warmup"] = prefix / data.fps
    state["run"] = {"revision": revision, "completed": len(manifest["chunks"]), "family": model_path(data.plan),
                    "controls": controls,
                    "width": data.width, "height": data.height}
    if is_guided(data.plan):
        state["run"]["source_guidance"] = deepcopy(data.plan["settings"])
    state["parts"] = part_map(state["shots"], data.plan)
    kind, fps, _ = plan_ranges(data.plan)
    for item, part in zip(state["parts"], _part_rows(kind, data.plan, fps, data.prompts, data.first_part_prompt), strict=True):
        item["prompt"] = part["prompt"]
    state["automatic"] = False
    state["stop"] = True
    bindings = {}
    state.setdefault("original_media", deepcopy(state["media"]))
    state.setdefault("original_audio", deepcopy(state["audio"]))
    media = {item["id"]: item for item in state["media"]}
    for key, pixels in zip(state["picture_ids"], data.images or []):
        if key in bindings:
            continue
        slot = media.setdefault(key, {"id": key, "kind": "image"})
        # The checkpoint's resolved pixels remain authoritative even when an upload changed.
        if slot.get("file"):
            slot["original_file"] = slot.pop("file")
        slot.update(binding=key, resolved=picture_key(pixels))
        bindings[key] = ("image", pixels)
    for role, track in (("soundtrack", data.audio), ("conditioning_audio", data.conditioning_audio)):
        key = f"saved-{role}"
        if track is not None:
            media[key] = {"id": key, "kind": "audio", "binding": key}
            bindings[key] = ("audio", track)
            state["audio"][role] = key
        else:
            state["audio"][role] = "mute"
    if data.source_video is not None:
        key = "saved-motion"
        media[key] = {"id": key, "kind": "video", "binding": key}
        video = InputImpl.VideoFromFile(str(data.source_video.path))
        if label := state["run"].get("source_guidance", {}).get("prepared_guide"):
            video.rvtools_preprocessor = label
        bindings[key] = ("video", video)
    # Previously connected tracks cannot be reconstructed from their names. Keep the
    # original references in the snapshot, separately from the playable excerpts.
    if any(row["kind"] == "video" for row in state["original_media"]) and data.source_video is None:
        warnings.append("Original video is not in this checkpoint. Reconnect it to analyze footage again.")
    state["media"] = [row for key, row in media.items() if key in bindings or row["kind"] == "image"]
    state["audio"].update(master="auto", timing_audio="inherit", activity_audio="inherit")
    return state, bindings, warnings


def first_change(before, after):
    """First one-based part needing sampling. Visual blends happen after assembly."""
    def global_key(state):
        return (state.get("image_fit", "legacy"), state.get("guide_opening", False), state.get("remove_opening_flash", True),
                state["direction"], state["sound"],
                state["resolution"], state["aspect"], state["width"], state["height"])
    if global_key(before) != global_key(after):
        return 1
    def media_key(state):
        track = state["audio"]["conditioning_audio"]
        isolate = track == "isolate_vocals"
        if isolate:
            track = state["audio"]["soundtrack"]
        if track == "inherit":
            track = state["audio"]["master"]
        motion = before["run"]["family"] in GUIDED_MODELS or track == "embedded"
        used = [(m["id"], m.get("file"), m.get("binding"), m.get("start", 0), m.get("end", 0))
                for m in state["media"] if (motion and m["kind"] == "video") or
                (m["kind"] == "audio" and track in (m["id"], "auto"))]
        return isolate, track, used, state["audio"]["fit"] if track != "mute" else None
    if media_key(before) != media_key(after):
        return 1

    def identities(state):
        pictures = {m["id"]: m.get("resolved") for m in state["media"] if m["kind"] == "image"}
        previous = None
        for row in state["shots"]:
            yield (row["id"], row["duration"], row["prompt"], pictures.get(row.get("image")), previous)
            effect = row.get("transition") or state["transition"]
            previous = (effect["motion"], effect["influence"])
    for index, (old, new) in enumerate(zip(identities(before), identities(after))):
        if old != new:
            target = before["shots"][index]["id"]
            part = next((n for n, p in enumerate(before["parts"], 1) if target in p["shots"]), 1)
            if old[3] != new[3] and index and before["run"]["controls"].get("guidance") == "First and last":
                return max(1, part - 1)
            return part
    if len(before["shots"]) != len(after["shots"]):
        retained = {s["id"] for s in after["shots"]}
        return next((n for n, p in enumerate(before["parts"], 1)
                     if set(p["shots"]) - retained), len(before["parts"]) + 1)
    return 0


def revised_inputs(data, timeline, revision, completed, restart):
    """Use the planner's technical ranges. Keep originals and the single-part update path independent."""
    state = metadata(timeline.plan).get("creator")
    if not state or state.get("parent_revision") != revision:
        raise ValueError("Open the selected run in Creator before resuming its edited timeline.")
    if model_path(timeline.plan) != model_path(data.plan):
        raise ValueError("The edited planner family differs from the saved run. Select its original model family.")
    if state["canvas"] != [data.width, data.height]:
        raise ValueError("Restore the saved canvas dimensions or choose New run.")
    if not state["restart"]:
        # A visual blend or final soundtrack edit needs no new sampling. Retain the exact
        # saved generation plan, including per-part prompt overrides and historical warmups.
        original = metadata(data.plan)
        planned = metadata(timeline.plan)
        visuals = planned.get("scene_transitions", [])
        def blends(rows):
            return [(row["frame"], row["picture"], row["seconds"]) for row in rows
                    if row["picture"] != "cut" and row["seconds"]]
        changed = (blends(visuals) != blends(original.get("scene_transitions", []))
                   or audio_key(timeline.soundtrack) != audio_key(data.audio))
        if not changed and original.get("creator"):
            return data, restart, False
        state = {**state, "parts": part_map(state["shots"], data.plan)}
        info = {**original, "creator": state, "scene_transitions": visuals,
                "scene_boundaries": planned.get("scene_boundaries", [])}
        if isinstance(data.plan, H3ClipPlan):
            plan = replace(data.plan, source_metadata=info, audio=timeline.soundtrack)
        else:
            plan = {**data.plan, "source_metadata": info}
        return replace(data, plan=plan, audio=timeline.soundtrack), restart, changed
    candidate = render_inputs(timeline, data.width, data.height, reference_mode=data.reference_mode,
                              visual_condition_strength=data.visual_condition_strength, video_loader=data.video_loader,
                              caption_audio=data.caption_audio, caption_start=data.caption_start,
                              caption_review=data.caption_review, prompt_source_id=data.prompt_source_id)
    old = plan_ranges(data.plan)[2]
    new = plan_ranges(candidate.plan)[2]
    first = state["restart"] or completed + 1
    for i, (a, b) in enumerate(zip(old, new), 1):
        if a != b:
            first = min(first, i)
            break
    if len(new) < len(old):
        first = min(first, len(new))
    if audio_key(candidate.conditioning_audio) != audio_key(data.conditioning_audio):
        first = 1
    if restart and restart > first:
        raise ValueError(f"Restart at part {first} or earlier to include the edited shots.")
    restart = restart or min(first, completed + 1)
    # Part Prompt Editor overrides on the retained prefix must survive a new checkpoint.
    if restart > 1:
        kind, fps, _ = plan_ranges(data.plan)
        rows = _part_rows(kind, data.plan, fps, data.prompts, data.first_part_prompt)
        overrides = {str(i): row["prompt"] for i, row in enumerate(rows[:restart - 1], 1) if row["prompt"].strip()}
        candidate = apply_prompt_edits(candidate, {"source": data.prompt_source_id, "enabled": True, "edits": overrides}, 0)
    return candidate, restart, False
