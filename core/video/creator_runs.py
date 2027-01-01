"""Read-only run import and conservative prefix reuse for Creator revisions."""
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from itertools import groupby

from comfy_api.latest import InputImpl

from ..image.image_helpers import picture_key
from ..storage.json_store import read_json_object
from . import studio_clips
from .creator_media import audio_key, local_path, original_video_path
from .creator_planner import part_map
from .creator_state import ROLES, h3_pair, parse_state, shot
from .creator_story import restore_story
from .minimax_h3_clips import H3ClipPlan
from .minimax_h3_segment_plan import PLAN_KIND, frame_to_sample
from .video_checkpoint import load_checkpoint, render_inputs
from .video_part_prompts import _part_rows, apply_prompt_edits
from .video_resume import plan_ranges
from .video_run import media_root, run_revision
from .video_run_history import selected_run_path
from .video_source_guidance import GUIDE_AUDIO, GUIDED_MODELS, VACE, is_guided, resets_source_motion, source_window
from .video_timeline import MODELS, model_path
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
    elif is_guided(plan) or studio_clips.is_studio_clip(plan):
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


def _available_footage(media):
    """Keep cut positions stable by restoring the entire original playlist or none of it."""
    footage = [row for row in media.values() if row["kind"] == "video"]
    if not footage or not all(row.get("file") for row in footage):
        return set()
    try:
        for row in footage:
            original_video_path(row)
    except (OSError, ValueError):
        return set()
    return {row["id"] for row in footage}


def _available_recordings(media):
    """A model-audio checkpoint need not contain the project's separate recordings."""
    available = set()
    for row in media.values():
        if row["kind"] == "audio" and row.get("file"):
            try:
                local_path(row)
            except (OSError, ValueError):
                continue
            available.add(row["id"])
    return available


def sync_saved_footage(state, baseline):
    """Recheck a browser draft against the uploads still available for this run."""
    # A project may have imported a checkpoint's old input files into its own folder.
    # Recover exact timestamps from disk or the saved string after a browser round trip.
    archived = {m["id"]: m for m in state.get("original_media", [])
                if m.get("storage") == "output" and m.get("file")}
    originals = []
    for row in baseline["original_media"]:
        copy = archived.get(row["id"])
        if copy and copy["kind"] == row["kind"] and copy["file"] != row.get("file"):
            row = dict(copy)
            if row["kind"] == "video" and row.get("stamp"):
                row["resolved"] = [int(n) for n in row["stamp"].split(":")]
        originals.append(row)
    state["original_media"] = originals
    unavailable = {(m["id"], m["file"]) for m in baseline["original_media"]
                   if m["kind"] in ("video", "audio") and m.get("file")}
    unavailable.difference_update((m["id"], m.get("file")) for m in baseline["media"])
    if unavailable:
        # A saved project can outlive a separate recording. Use the same
        # fallback as Open run, leaving replacements and archived copies alone.
        missing = {m["id"] for m in state["media"] if m["kind"] == "audio"
                   and (m["id"], m.get("file")) in unavailable}
        for role in ("master", *ROLES):
            if state["audio"][role] in missing:
                state["audio"][role] = baseline["audio"][role]
        state["original_media"] = [m for m in originals
                                   if m["kind"] != "audio" or (m["id"], m.get("file")) not in unavailable]
        state["media"] = [m for m in state["media"] if (m["id"], m.get("file")) not in unavailable]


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
    controls = state.get("controls", {}).copy()
    if not saved:
        if manifest.get("workflow"):
            from .video_run_report import _document

            try:
                workflow = _document(media_root(path.parent, manifest), manifest, "workflow")
                state["archived_sources"] = [node["type"] for node in workflow.get("nodes", [])
                                             if isinstance(node, dict) and isinstance(node.get("type"), str)
                                             and node["type"].startswith(("Load Video ", "Load Image ", "Load Audio "))]
            except (OSError, ValueError, TypeError, RecursionError):
                warnings.append("Archived source workflow unavailable.")
        controls["shot_mode"] = "Separate at cuts"
        # Guided plans use this metadata field for the motion guide. Its
        # settings are restored separately from the image guidance control.
        if not is_guided(data.plan):
            controls["guidance"] = metadata(data.plan).get("guidance", "First frame")
        if isinstance(data.plan, H3ClipPlan):
            clips = data.plan.clips
            controls.update(opening_warmup=clips[0].crop_start / data.fps,
                            warmup=clips[min(1, len(clips) - 1)].crop_start / data.fps)
            if manifest.get("prompt"):
                try:
                    restore_story(media_root(path.parent, manifest), manifest, state, data.plan, controls)
                except (OSError, ValueError, TypeError, RecursionError):
                    warnings.append("Archived prompt inputs unavailable.")
        elif is_guided(data.plan):
            clips = data.plan["clips"]
            controls.update(opening_warmup=clips[0].get("crop_start", 0) / data.fps,
                            warmup=clips[min(1, len(clips) - 1)].get("crop_start", 0) / data.fps)
        elif data.plan.get("kind") == WAN_KIND:
            controls.update(wan_context=data.plan["context_length"], wan_overlap=data.plan["overlap_frames"])
        elif data.plan.get("kind") == PLAN_KIND:
            controls.update(opening_warmup=data.plan.get("opening_warmup_frames", 0) / data.fps,
                            warmup=data.plan.get("warmup_frames", 0) / data.fps,
                            h3_capacity=data.plan.get("max_render_frames", 362))
        if state["mode"] == "story":
            source = "ordered prompts" if state.get("storyboard") else "a story brief"
            warnings.append(f"Recovered {source} from the saved workflow. Review under Timeline → Build timeline.")
        else:
            warnings.append("Reconstructed from the checkpoint. Original untrimmed media and separate prompt drafts may be missing.")
    if isinstance(data.plan, dict) and data.plan.get("conditioning_family") == "ref2va_active_reference":
        # Older lip-sync runs used the later warmup even for part one. Match
        # the sampled frames when editing or reusing their completed parts.
        prefix = data.plan["tasks"][0]["crop_start_frames"]
        if round(controls.get("opening_warmup", 0) * data.fps) != prefix:
            controls["opening_warmup"] = prefix / data.fps
    state["run"] = {"revision": revision, "completed": len(manifest["chunks"]), "family": model_path(data.plan),
                    "controls": controls,
                    "width": data.width, "height": data.height}
    if h3_pair(state, state["run"]["family"], controls.get("guidance")) and "h3_end" not in state["shots"][-1]:
        # Older editable plans closed on their last start. Pin the saved
        # destination so a retake cannot silently switch to a spare picture.
        if isinstance(data.plan, H3ClipPlan):
            ends = metadata(data.plan).get("scene_end_images")
            closing = ends[-1] if ends else None
        else:
            closing = data.plan["tasks"][-1].get("last_image_index")
        if closing is not None and 0 <= closing < len(state["picture_ids"]):
            state["shots"][-1]["h3_end"] = state["picture_ids"][closing]
    if state["run"]["family"] == MODELS[2]:
        state["run"]["wan_overlap_in_warmup"] = bool(data.plan.get("overlap_in_warmup"))
    if not saved and state.get("storyboard"):
        state["run"]["recovered_ordered"] = True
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
    for row in state["original_media"]:
        if row["kind"] == "audio" and row.get("file") and row["id"] not in state["removed"]:
            media.setdefault(row["id"], deepcopy(row))
    recordings = _available_recordings(media)
    if any(m["kind"] == "audio" and m.get("file") and m["id"] not in recordings for m in media.values()):
        warnings.append("An original recording is unavailable. Saved audio and takes are still usable.")
    routes = {"auto", "embedded", "mute", *recordings}
    if state["audio"]["master"] not in routes:
        state["audio"]["master"] = "auto"
    routes.add("inherit")
    for role in ("timing_audio", "activity_audio"):
        if state["audio"][role] not in routes:
            state["audio"][role] = "inherit"
    for key, pixels in zip(state["picture_ids"], data.images or []):
        if key in bindings:
            continue
        slot = media.setdefault(key, {"id": key, "kind": "image"})
        # The checkpoint's resolved pixels remain authoritative even when an upload changed.
        if slot.get("file"):
            slot["original_file"] = slot.pop("file")
        slot.update(binding=key, resolved=picture_key(pixels))
        bindings[key] = ("image", pixels)
    # Older timelines saved one recording once per role. Keep separate editor
    # sources separate, even when their rendered excerpts happen to match.
    shared = (not saved or state["audio"]["conditioning_audio"] == state["audio"]["soundtrack"] == "saved-soundtrack")
    shared = (shared and data.audio is not None and data.conditioning_audio is not None
              and data.audio["sample_rate"] == data.conditioning_audio["sample_rate"]
              and data.audio["waveform"].equal(data.conditioning_audio["waveform"]))
    for role, track in (("soundtrack", data.audio), ("conditioning_audio", data.conditioning_audio)):
        key = f"saved-{role}"
        if track is not None:
            bindings[key] = ("audio", track)
            if shared and role == "conditioning_audio":
                state["audio"][role] = "saved-soundtrack"
                continue
            media[key] = {"id": key, "kind": "audio", "binding": key}
            state["audio"][role] = key
        elif state["audio"][role] not in routes:
            # A missing recording ID cannot be rebound. An absent checkpoint
            # waveform, however, says nothing about the editor's source routing.
            state["audio"][role] = "mute"
    uploads = set()
    if data.source_video is not None:
        key = "saved-motion"
        media[key] = {"id": key, "kind": "video", "binding": key}
        video = InputImpl.VideoFromFile(str(data.source_video.path))
        sources = metadata(data.plan).get("sources", ())
        if len(sources) == 1 and sources[0].get("clip_starts"):
            video.rvtools_clip_starts = sources[0]["clip_starts"]
        if label := state["run"].get("source_guidance", {}).get("prepared_guide"):
            video.rvtools_preprocessor = label
        bindings[key] = ("video", video)
    # Cuts and lip-sync need no motion file in the checkpoint.
    elif any(row["kind"] == "video" for row in state["original_media"]):
        uploads = _available_footage(media)
        if not uploads:
            warnings.append("Original footage unavailable. Saved cuts and audio are still usable.")
    state["media"] = [row for key, row in media.items()
                      if key in bindings or row["kind"] == "image" or key in uploads or key in recordings]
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
        guidance = before["run"].get("source_guidance")
        if before["run"]["family"] == MODELS[0] or (guidance and guidance.get("audio_mode") != GUIDE_AUDIO):
            # A playback-only recording doesn't change the model inputs.
            track = "mute"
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
    controls = before["run"]["controls"]
    family = before["run"]["family"]
    native = family in studio_clips.FPS
    mode = controls.get(studio_clips.mode_key(family)) if native else None
    end_key = studio_clips.end_key(family)
    reference_mode = before["run"].get("source_guidance", {}).get("reference_mode", "")
    pair = mode == "First and last" or (family == VACE and reference_mode.startswith("First and last"))
    h3_end = h3_pair(before, family, controls.get("guidance"))
    if h3_end != h3_pair(after, family, controls.get("guidance")):
        # Per-source guidance closes each shot on its own picture.
        return 1
    if not native and media_key(before) != media_key(after):
        return 1

    def identities(state):
        pictures = {m["id"]: m.get("resolved") for m in state["media"] if m["kind"] == "image" and not m.get("missing")}
        if pair or h3_end:
            last = studio_clips.last_references(state["shots"], family, pictures, state["media"])
        previous = None
        source_warmup = before["run"].get("source_guidance", {}).get("source_warmup")
        for row in state["shots"]:
            image = pictures.get(row.get("image"))
            if h3_end:
                image = (image, pictures.get(next(last)))
            elif pair:
                image = (image, pictures.get(next(last)), row.get(end_key))
            elif mode == "Text to video":
                image = None
            transition = None
            if previous is not None:
                effect = {**state["transition"], **(previous.get("transition") or {})}
                reset = bool(source_warmup and resets_source_motion(
                    previous, row, reference_changed=previous.get("image") != row.get("image")))
                transition = (effect["motion"], effect["influence"], reset)
            yield (row["id"], row["duration"], row["prompt"], image, transition)
            previous = row
    for index, (old, new) in enumerate(zip(identities(before), identities(after))):
        if old != new:
            target = before["shots"][index]["id"]
            part = next((n for n, p in enumerate(before["parts"], 1) if target in p["shots"]), 1)
            if old[3] != new[3] and index and not native and not h3_end and controls.get("guidance") == "First and last":
                return max(1, part - 1)
            return part
    if pair and before.get("picture_ids") != [m["id"] for m in after["media"] if m["kind"] == "image"]:
        return 1
    if len(before["shots"]) != len(after["shots"]):
        retained = {s["id"] for s in after["shots"]}
        return next((n for n, p in enumerate(before["parts"], 1)
                     if set(p["shots"]) - retained), len(before["parts"]) + 1)
    return 0


def _motion_window(plan, index, *, checkpoint=False):
    """Source intervals used by this part, including hidden warmup and alignment frames."""
    part = source_window(plan, index)
    start = part["start"] - part.get("source_preroll", 0)
    end = part["start"] + part["keep"]
    window = (part.get("crop_start", 0), part["render"])
    if checkpoint:
        # The saved guide has already been resampled onto the old output
        # clock. Compare a re-edit of that file to reading it frame for frame.
        step = Fraction(1, plan["fps"])
        return window, [(start, end, 0, plan["total_frames"] * step, 0, step)]
    spans = []
    for row in metadata(plan)["sources"]:
        left, right = max(start, row["start"]), min(end, row["end"])
        if left < right:
            spans.append((left, right, Fraction(row["source_start"]), Fraction(row["source_end"]),
                          Fraction(row["joined_start"]), Fraction(row["source_seconds_per_frame"])))
    return window, spans


def revision_start(data, timeline, completed):
    """Find the first part that cannot be reused, for both planning and rendering."""
    creator = metadata(timeline.plan)["creator"]
    first = min(creator["restart"] or completed + 1, completed + 1)
    guided = is_guided(data.plan)
    if guided != is_guided(timeline.plan):
        return 1
    checkpoint = any(m.get("binding") == "saved-motion" and not m.get("file") for m in creator.get("media", ()))
    old = plan_ranges(data.plan)[2]
    new = plan_ranges(timeline.plan)[2]
    if len(new) < len(old):
        first = min(first, len(new))
    for i, (a, b) in enumerate(zip(old, new), 1):
        if i >= first:
            break
        if a != b or (guided and _motion_window(data.plan, i - 1, checkpoint=checkpoint)
                      != _motion_window(timeline.plan, i - 1)):
            first = i
            break
    if first == 1:
        return first

    before, after = data.conditioning_audio, timeline.guide
    if not isinstance(data.plan, dict) or data.plan.get("kind") != PLAN_KIND:
        # Other encoders can use the entire recording as context.
        return first if audio_key(before) == audio_key(after) else 1

    # H3 renders at least 124 frames. Its discarded tail can extend across
    # several later cuts. Compare the warmup and kept interval of each part.
    import torch

    if before["sample_rate"] != after["sample_rate"]:
        return 1
    fields = ("audio_start_sample", "audio_pad_start_samples", "crop_start_frames")
    for index in range(first - 1):
        a, b = data.plan["tasks"][index], timeline.plan["tasks"][index]
        if any(a[k] != b[k] for k in fields):
            return index + 1
        end = frame_to_sample(a["output_end_frame"], before["sample_rate"])
        window = slice(a["audio_start_sample"], end)
        if not torch.equal(before["waveform"][..., window].cpu(), after["waveform"][..., window].cpu()):
            return index + 1
    return first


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
    first = revision_start(data, timeline, completed)
    if restart and restart > first:
        raise ValueError(f"Restart at part {first} or earlier to include the edited shots.")
    restart = restart or first
    # Part Prompt Editor overrides on the retained prefix must survive a new checkpoint.
    if restart > 1:
        kind, fps, _ = plan_ranges(data.plan)
        rows = _part_rows(kind, data.plan, fps, data.prompts, data.first_part_prompt)
        overrides = {str(i): row["prompt"] for i, row in enumerate(rows[:restart - 1], 1) if row["prompt"].strip()}
        candidate = apply_prompt_edits(candidate, {"source": data.prompt_source_id, "enabled": True, "edits": overrides}, 0)
    return candidate, restart, False
