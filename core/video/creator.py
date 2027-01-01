"""Resolve the edit on original media before optional analysis and motion processing."""
from copy import deepcopy
from dataclasses import replace
import hashlib
import json

from ..llm.task_library import get_task
from . import prepared_media, studio_clips
from .creator_media import audio_key, audio_length, connected_sources, dimensions, fit_audio, original_uploads, resolve_media
from .creator_planner import attach_motion_video, integrated_plan, needs_motion_video
from .creator_preprocessing import (
    PREVIEWS, alignment_targets, analysis_mask, foreground_video, matched_video, motion_video, refresh_prepared,
    stored_foreground, working_fps,
)
from .creator_preview import review_video
from .creator_settings import saved_planning
from .creator_state import (
    ROLES, VIDEO_DESCRIPTION, apply_image_sources, assignment_images, build_shots, edges, parse_state, tail_duration, transitions,
)
from .creator_writer import IMAGE_DESCRIPTION, LIP_SYNC, writer_request
from .minimax_h3_prompts import native_sound_direction
from .video_source_guidance import GUIDED_MODELS, H3_VIDEO, SCAIL, guide_settings
from .video_stream import video_frame_source
from .video_timeline import timeline_fps


def _loaded_edit(document, current):
    state = parse_state(document)
    # The writer belongs to the current workflow and may have no external branch.
    if "writer_mode" in current:
        for key in ("writer_mode", "writer_keep_loaded", "analysis_task", "draft_task", "analysis_lm", "draft_lm"):
            if key in current:
                state[key] = current[key]
            else:
                state.pop(key, None)
    return state


def _review_key(state, tracks, family, width, height):
    """Recheck resolved inputs that can change without any edit in the browser."""
    # Several audio roles usually share the same recording.
    recordings = {id(track): track for track in tracks.values()}
    keys = {key: audio_key(track) for key, track in recordings.items()}
    inputs = [
        family, width, height, state["direction"], state["sound"], state.get("run", {}).get("revision"),
        [(m["id"], m.get("resolved"), m.get("missing", False)) for m in state["media"]],
        [keys[id(tracks[role])] for role in ROLES],
        state["audio"]["conditioning_audio"], state.get("image_fit", "legacy"),
        state.get("guide_opening", False), state.get("remove_opening_flash", True), state.get("tail_trim"),
        [(s["id"], float(s["duration"]), s.get("image"), s.get("h3_end"), s["prompt"]) for s in state["shots"]],
    ]
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def _guide_mode(state, pictures):
    family = state["planning"]["model"]
    motion = state["planning"]["motion"].get(family)
    shots = state["shots"]
    # Before the first build, a staged reference already counts as an H3 target.
    has_image = (any(s.get("image") in pictures for s in shots) if shots
                 else bool(state.get("pending_images", pictures)))
    target = family == H3_VIDEO and (has_image or any(
        native_sound_direction(text, "")[0].strip() for text in (state["direction"], *(s["prompt"] for s in shots))))
    return guide_settings(family, motion, has_target=target)["guide"]


def _check_automatic_guide(state, pictures):
    # Text can switch Automatic between RGB and outlines after Build timeline.
    # Leave supplied videos and the saved run's guide under user control.
    slot = state.get("prepared", {}).get("guide")
    if not slot or not slot.get("key") or state.get("run"):
        return
    plan = state["planning"]
    if (plan["model"] == H3_VIDEO and plan["motion"][H3_VIDEO]["guide"] == "Automatic"
            and slot.get("mode") != _guide_mode(state, pictures)):
        del state["prepared"]["guide"]


def _preview(state, action, pictures, video, audio, ui, owners, *, footage):
    review = video
    if action == "preview_foreground":
        review = foreground_video(state, video)
    elif action == "preview_matched":
        if state.get("run"):
            raise ValueError("Branch the project to prepare footage on a new clock.")
        if video is None or not any(m["kind"] == "video" and not m.get("missing") for m in state["media"]):
            raise ValueError("Add a video to Footage before matching its frame rate.")
        if not working_fps(state):
            raise ValueError("Enable Match motion fps with RGB footage to prepare a working copy.")
        # Scene detection and the Footage card share the original trimmed playlist.
        review = matched_video(state, video)
    elif action == "preview_guide" and not state.get("run", {}).get("source_guidance", {}).get("prepared_guide"):
        family = state["planning"]["model"]
        if family not in GUIDED_MODELS or not state.get("preprocess", {}).get("prepare_guide"):
            raise ValueError("Enable Prepare motion guide with a guided render family to preview its controls.")
        mode = _guide_mode(state, pictures)
        review, ui["guide"] = motion_video(state, video, family, mode, pictures=pictures)
    elif not footage and any(s.get("image") not in pictures for s in state["shots"]):
        review = matched_video(state, video)
    if not pictures and review is None and audio is None:
        return
    if not state["shots"]:
        # Project the trimmed source as a single span only for the player.
        state = {**state, "shots": [{"duration": ui["video_duration"]}]}
    try:
        owner, ui["preview"] = review_video(state, pictures, review, audio, ui["width"], ui["height"], ui["fps"],
                                           footage=footage, control=action in ("preview_guide", "preview_matched"))
        ui["preview"]["source"] = action or "preview"
        owners.append(owner)
    except ValueError as error:
        # Keep the editor usable when a cut is shorter than one model frame.
        ui["warnings"].append(f"Preview unavailable. {error}")


def prepare(configuration, pipe=None, *, studio=False):
    pipe = dict(pipe or {})
    state = parse_state(configuration, studio=studio)
    action = state.pop("action", "")
    preview = action in PREVIEWS or (not action and state["stop"])
    footage = action in ("preview_video", "preview_foreground", "preview_guide", "preview_matched")
    source_preview = studio and footage
    token = state.pop("request", "")
    reviewed = state.pop("reviewed", None)
    selected = state.pop("selected", "")
    bindings = connected_sources(pipe)
    warnings = []
    baseline = None
    if pipe.get("run_path"):
        from .creator_runs import open_run, sync_saved_footage

        baseline, saved, warnings = open_run(pipe["run_path"])
        if action == "open" or state.get("run", {}).get("revision") != baseline["run"]["revision"]:
            if state.get("run") and action != "open":
                raise ValueError("The selected run changed. Use Open run to load the new revision.")
            state = _loaded_edit(baseline, state)
            state["stop"] = True
            action = "open"
        state["run"] = dict(baseline["run"])
        sync_saved_footage(state, baseline)
        state["planning"] = saved_planning(baseline, state["run"])
        bindings.update(saved)
    elif action == "open":
        raise ValueError("Select Resume saved run and connect run_path from Load Video Run.")
    elif state.get("run"):
        raise ValueError("Reconnect the saved run or choose New project before rendering.")
    elif (pipe.get("timeline_state") and not state["shots"] and not state["media"]
          and "pending_images" not in state and action != "capture"):
        planning = state["planning"]
        state = _loaded_edit(pipe["timeline_state"], state)
        state["planning"] = planning
    family = state["planning"]["model"]
    state["video"]["motion"] = family in GUIDED_MODELS
    previous_images = assignment_images(state)
    updating_images = "pending_images" in state
    if updating_images:
        # Detect scenes builds the first edit. On an existing edit it only refreshes cuts.
        if action in ("build", "assign_images") or (action == "detect" and not state["shots"]):
            apply_image_sources(state)
        elif not source_preview and action != "capture" and (not state["shots"] or action in ("", "continue", "parts")):
            warnings.append("Use Build timeline to apply the pending images first.")
            action = "capture"
    pictures, video, length, tracks, files, owners = resolve_media(state, pipe, bindings, True)
    width, height = dimensions(state, pipe, baseline)
    if studio:
        if family == SCAIL and state["planning"]["motion"][family].get("scail_pose") == "Align to reference":
            state["scail_canvas"] = [width, height]
        else:
            state.pop("scail_canvas", None)
        refresh_prepared(state, warnings)
    fps = timeline_fps(family)
    ui = {"state": state, "files": files, "request": token, "action": action, "warnings": warnings, "fps": fps,
          "width": width, "height": height, "targets": [], "input_size": [pipe.get("width"), pipe.get("height")],
          "video_duration": float(length or 0)}
    if baseline:
        ui["saved_parts"] = baseline["parts"]
    audio = tracks["soundtrack"]
    if audio is not None:
        ui["peaks"] = [float(x.abs().max()) for x in audio["waveform"].chunk(768, dim=-1)]
        ui["soundtrack_duration"] = float(audio_length(audio))
    missing = [row for row in state["media"] if row.get("missing")]
    if missing:
        warnings.append(f"{len(missing)} missing original source(s). Replace or remove unavailable slots.")
    if action == "capture":
        # Source metadata and thumbnails are useful before the first shot exists.
        _check_automatic_guide(state, pictures)
        return {"creator_previews": owners}, ui
    for name, key in (("direction", "global_prompt"), ("sound", "sound_description")):
        if key in pipe and not state.get("run") and not state.get(f"edited_{name}"):
            state[name] = pipe[key]
    saved_guide = state.get("run", {}).get("source_guidance", {}).get("prepared_guide")
    videos = [m for m in state["media"] if m["kind"] == "video"]
    analyze_video = action in ("analyze", "changed", "inspect") and state["video"]["describe"]
    if not videos and prepared_media.standalone(state) == "guide" and (analyze_video or action == "preview_foreground"):
        raise ValueError("Add footage or a foreground video to analyze the subject. A motion guide only supplies controls.")
    if saved_guide:
        videos = [m for m in state["original_media"] if m["kind"] == "video"]
        if analyze_video or action in ("preview_foreground", "preview_video"):
            use_foreground = action == "preview_foreground" or (analyze_video and analysis_mask(state))
            video = stored_foreground(state, None) if use_foreground else None
            if video is None:
                videos, video = original_uploads(state)
            length = video_frame_source(video).timing.duration
    if source_preview and not state["shots"]:
        if not length:
            raise ValueError("Add footage to the Media library before preparing a video.")
        _preview(state, action, pictures, video, audio, ui, owners, footage=True)
        return {"creator_previews": owners}, ui
    if not state["shots"] and length and state["mode"] == "manual" and not state.get("explicit_mode"):
        state["mode"] = "video"
    build_shots(state, pipe, previous_images, video, length, audio_length(tracks["timing_audio"]), action,
                activity_audio=tracks["activity_audio"], updating_images=updating_images, studio=studio, warnings=warnings)
    _check_automatic_guide(state, pictures)
    shots = state["shots"]
    if not shots:
        ui["action"] = "capture"
        return {"creator_previews": owners}, ui
    times = edges(shots)
    total = times[-1]
    if not 0 < total <= 86400:
        raise ValueError("The timeline must span a positive duration up to 24 hours.")
    saved_frames = sum(p["count"] for p in baseline["parts"]) if baseline else 0
    untrimmed = total + tail_duration(state)
    for name in ROLES:
        span = audio_length(tracks[name])
        if span and abs(total - span) > 0.001 and abs(untrimmed - span) > 0.001:
            # Saved audio covers the final partial output frame. The edit retains
            # exact source seconds, which may come from a different frame rate.
            if 0 < saved_frames - total * fps < 1:
                rate = tracks[name]["sample_rate"]
                if span * rate == round(saved_frames * rate / fps):
                    continue
            warnings.append(f"{name.replace('_', ' ')} {float(span):.3f}s · edit {float(total):.3f}s")
    preprocessing = state.get("preprocess", {})
    internal = family in GUIDED_MODELS and preprocessing.get("prepare_guide")
    analysis = dict(state.get("analysis_lm", {}))
    describe_video = video is not None and state["video"]["describe"]
    task = state.get("analysis_task", VIDEO_DESCRIPTION) if describe_video else IMAGE_DESCRIPTION
    definition = get_task(task) if describe_video or pictures else None
    if definition:
        analysis["task_revision"] = definition.revision
    if describe_video:
        # The writer projects every shot onto the whole trimmed source. An
        # edit to the last shot can change the frames seen in the first one.
        analysis["edit_duration"] = str(total)
        if rate := working_fps(state):
            analysis.update(working_fps=rate, joins=state.get("motion_joins", []))
        if state.get("tail_trim"):
            analysis["tail_trim"] = state["tail_trim"]
        if definition and definition.raw_output:
            analysis["brief"] = state.get("brief", "")
        if task != VIDEO_DESCRIPTION:
            analysis["task"] = task
            if definition and not definition.raw_output and definition.handler in ("scene_motion", "scene_transfer"):
                analysis["motion_revision"] = 4
                analysis["lip_sync"] = family in LIP_SYNC
        if mask := analysis_mask(state):
            analysis["foreground"] = mask
        elif not videos and prepared_media.standalone(state) == "foreground":
            # With no footage the upload supplies the frames even when the
            # optional foreground processing for analysis is turned off.
            slot = state["prepared"]["foreground"]
            analysis["foreground"] = {"file": slot["file"], "stamp": slot.get("stamp")}
    keys = {m["id"]: m.get("resolved") for m in state["media"]}
    for i, row in enumerate(shots):
        row.setdefault("origin", "manual")
        row.setdefault("original", row["prompt"])
        payload = [keys.get(row.get("image")), videos if state["video"]["describe"] else [],
                   float(times[i]), row["duration"], state["detection"]["samples"], state["detection"]["sample_fps"]]
        if analysis:
            payload.append(analysis)
        row["source_key"] = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    source_state = {**state, "media": videos} if saved_guide else state
    writer = writer_request(source_state, action, selected, pictures, video, family)
    if baseline:
        from .creator_runs import first_change

        changed = first_change(baseline, state)
        state["run"]["restart"] = changed
        if changed and not studio:
            warnings.append(f"Regenerate from part {changed}. Earlier compatible parts can be retained.")
    ui.update(targets=writer.ids if writer else [], video_duration=float(length or 0))
    if state["stop"] and (preview or action == "continue"):
        ui["review_key"] = _review_key(state, tracks, family, width, height)
        # A regular requeue is conditional. The explicit Continue button has no key.
        if action == "continue" and reviewed is not None and reviewed != ui["review_key"]:
            action = ui["action"] = "preview"
            preview = True
    # Keep raw selected tracks until the planner projects the last partial frame.
    result = {**pipe, **tracks, "timeline_state": state, "images": list(pictures.values()), "picture_ids": list(pictures),
              "reference_video": video, "global_prompt": state["direction"], "sound_description": state["sound"],
              "cut_times": ",".join(str(float(t)) for t in times[1:-1]), "scene_prompts": [s["prompt"] for s in shots],
              "width": width, "height": height, "duration": float(total), "transitions": transitions(state),
              "creator_writer": writer, "creator_previews": owners, "creator_bindings": bindings}
    result.pop("creator_timeline", None)
    result["prepare_guides"] = False
    if preview:
        preview_state = source_state if action in ("preview_foreground", "preview_video") else state
        _preview(preview_state, action, pictures, video, audio, ui, owners, footage=footage)
    if action in ("continue", "parts") or not state["stop"] and not action:
        policy = state["audio"]["fit"]
        result["soundtrack"] = fit_audio(tracks["soundtrack"], total, policy)
        if family in studio_clips.FPS:
            result["conditioning_audio"] = None
        elif state["audio"]["conditioning_audio"] == "isolate_vocals":
            from .creator_vocals import isolate_vocals

            mix = result["soundtrack"]
            result["conditioning_audio"] = mix if action == "parts" else isolate_vocals(mix)
        else:
            result["conditioning_audio"] = fit_audio(tracks["conditioning_audio"], total, policy)
        # A saved aligned pose movie already contains the old camera solve.
        # Retiming or changing a target requires a new solve from original RGB.
        realign = (baseline and family == SCAIL and saved_guide
                   and baseline.get("prepared", {}).get("guide", {}).get("key")
                   and state["planning"]["motion"][family].get("scail_pose") == "Align to reference"
                   and alignment_targets(baseline) != alignment_targets(state))
        guide_state = state
        if realign:
            guide_state = deepcopy(state)
            run = guide_state.pop("run")
            run["source_guidance"].pop("prepared_guide", None)
            guide_state["media"] = [m for m in guide_state["media"] if m["kind"] != "video"]
            guide_state["prepared"].pop("guide", None)
            if not videos and prepared_media.standalone(guide_state) == "foreground":
                video = stored_foreground(guide_state, None)
            else:
                originals, video = original_uploads(state)
                guide_state["media"].extend(originals)
            timeline = integrated_plan({**result, "reference_video": video, "timeline_state": {**guide_state, "run": run}},
                                       studio=studio)
        else:
            timeline = integrated_plan(result, studio=studio)
        if needs_motion_video(timeline) and (not baseline or realign):
            result["prepare_guides"] = not internal
            if action != "parts":
                if internal:
                    guide, label = motion_video(guide_state, video, family, timeline.plan["settings"]["guide"], pictures=pictures)
                    timeline = attach_motion_video(timeline, guide, creator_label=label)
                elif studio:
                    timeline = replace(timeline, source_video=matched_video(state, video))
                if studio:
                    # The planner took its snapshot before the full-length clips were prepared.
                    timeline.plan["source_metadata"]["creator"]["prepared"] = deepcopy(guide_state["prepared"])
        result["creator_timeline"] = timeline
        from .creator_runs import metadata

        parts = metadata(timeline.plan)["creator"]["parts"]
        state.update(parts=parts, fps=fps)
        ui.update(report=timeline.report, frames=sum(p["count"] for p in parts))
    return result, ui
