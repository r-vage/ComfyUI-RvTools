"""Resolve the edit on original media before optional analysis and motion processing."""
import hashlib
import json

from .creator_media import audio_key, audio_length, connected_sources, dimensions, fit_audio, original_uploads, resolve_media
from .creator_planner import attach_motion_video, integrated_plan, needs_motion_video
from .creator_preprocessing import PREVIEWS, analysis_mask, foreground_video, motion_video
from .creator_preview import review_video
from .creator_settings import saved_planning
from .creator_state import (
    ROLES, VIDEO_DESCRIPTION, apply_image_sources, assignment_images, build_shots, edges, parse_state, transitions,
)
from .creator_writer import LIP_SYNC, writer_request
from .minimax_h3_prompts import native_sound_direction
from .video_source_guidance import GUIDED_MODELS, H3_VIDEO, guide_settings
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
        state.get("guide_opening", False), state.get("remove_opening_flash", True),
        [(s["id"], float(s["duration"]), s.get("image"), s["prompt"]) for s in state["shots"]],
    ]
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def prepare(configuration, pipe=None):
    pipe = dict(pipe or {})
    state = parse_state(configuration)
    action = state.pop("action", "")
    preview = action in PREVIEWS or (not action and state["stop"])
    footage = action in ("preview_video", "preview_foreground", "preview_guide")
    token = state.pop("request", "")
    reviewed = state.pop("reviewed", None)
    selected = state.pop("selected", "")
    bindings = connected_sources(pipe)
    warnings = []
    baseline = None
    if pipe.get("run_path"):
        from .creator_runs import open_run

        baseline, saved, warnings = open_run(pipe["run_path"])
        if action == "open" or state.get("run", {}).get("revision") != baseline["run"]["revision"]:
            if state.get("run") and action != "open":
                raise ValueError("The selected run changed. Use Open run to load the new revision.")
            state = _loaded_edit(baseline, state)
            state["stop"] = True
            action = "open"
        state["run"] = dict(baseline["run"])
        # A browser round trip loses precision in the original file's nanosecond timestamp.
        state["original_media"] = baseline["original_media"]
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
        elif action != "capture" and (not state["shots"] or action in ("", "continue", "parts")):
            warnings.append("Use Build timeline to apply the pending images first.")
            action = "capture"
    pictures, video, length, tracks, files, owners = resolve_media(state, pipe, bindings, True)
    width, height = dimensions(state, pipe, baseline)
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
        return {"creator_previews": owners}, ui
    for name, key in (("direction", "global_prompt"), ("sound", "sound_description")):
        if key in pipe and not state.get("run") and not state.get(f"edited_{name}"):
            state[name] = pipe[key]
    saved_guide = state.get("run", {}).get("source_guidance", {}).get("prepared_guide")
    videos = [m for m in state["media"] if m["kind"] == "video"]
    analyze_video = action in ("analyze", "changed", "inspect") and state["video"]["describe"]
    if saved_guide:
        videos = [m for m in state["original_media"] if m["kind"] == "video"]
        if analyze_video or action in ("preview_foreground", "preview_video"):
            videos, video = original_uploads(state)
            length = video_frame_source(video).timing.duration
    if not state["shots"] and length and state["mode"] == "manual" and not state.get("explicit_mode"):
        state["mode"] = "video"
    build_shots(state, pipe, previous_images, video, length, audio_length(tracks["timing_audio"]), action,
                activity_audio=tracks["activity_audio"], updating_images=updating_images)
    shots = state["shots"]
    if not shots:
        ui["action"] = "capture"
        return {"creator_previews": owners}, ui
    times = edges(shots)
    total = times[-1]
    if not 0 < total <= 86400:
        raise ValueError("The timeline must span a positive duration up to 24 hours.")
    for name in ROLES:
        span = audio_length(tracks[name])
        if span and abs(total - span) > 0.001:
            warnings.append(f"{name.replace('_', ' ')} {float(span):.3f}s · edit {float(total):.3f}s")
    preprocessing = state.get("preprocess", {})
    internal = family in GUIDED_MODELS and preprocessing.get("prepare_guide")
    analysis = dict(state.get("analysis_lm", {}))
    task = state.get("analysis_task", VIDEO_DESCRIPTION)
    if video is not None and state["video"]["describe"]:
        if task != VIDEO_DESCRIPTION:
            analysis["task"] = task
            if task in ("builtin.scene-motion-analysis", "builtin.scene-motion-with-target-appearance"):
                analysis["motion_revision"] = 2
                analysis["lip_sync"] = family in LIP_SYNC
        if mask := analysis_mask(state):
            analysis["foreground"] = mask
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
        if changed:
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
    review = video
    if action == "preview_foreground":
        review = foreground_video(source_state, video)
    if action == "preview_guide" and not saved_guide:
        if not internal:
            raise ValueError("Enable Prepare motion guide with a guided render family to preview its controls.")
        motion = state["planning"]["motion"][family]
        target = family == H3_VIDEO and (any(s.get("image") in pictures for s in shots) or any(
            native_sound_direction(text, "")[0].strip() for text in (state["direction"], *result["scene_prompts"])))
        mode = guide_settings(family, motion, has_target=target)["guide"]
        review, ui["guide"] = motion_video(state, video, family, mode)
    if preview and (pictures or review is not None or audio is not None):
        try:
            owner, ui["preview"] = review_video(state, pictures, review, audio, width, height, fps, footage=footage,
                                               control=action == "preview_guide")
            ui["preview"]["source"] = action or "preview"
            owners.append(owner)
        except ValueError as error:
            # Keep the editor usable when a cut is shorter than one model frame.
            warnings.append(f"Preview unavailable. {error}")
    if action in ("continue", "parts") or not state["stop"] and not action:
        policy = state["audio"]["fit"]
        result["soundtrack"] = fit_audio(tracks["soundtrack"], total, policy)
        if state["audio"]["conditioning_audio"] == "isolate_vocals":
            from .creator_vocals import isolate_vocals

            mix = result["soundtrack"]
            result["conditioning_audio"] = mix if action == "parts" else isolate_vocals(mix)
        else:
            result["conditioning_audio"] = fit_audio(tracks["conditioning_audio"], total, policy)
        timeline = integrated_plan(result)
        if needs_motion_video(timeline) and not baseline:
            if internal:
                if action != "parts":
                    guide, label = motion_video(state, video, family, timeline.plan["settings"]["guide"])
                    timeline = attach_motion_video(timeline, guide, creator_label=label)
            else:
                result["prepare_guides"] = True
        result["creator_timeline"] = timeline
        from .creator_runs import metadata

        parts = metadata(timeline.plan)["creator"]["parts"]
        state.update(parts=parts, fps=fps)
        ui.update(report=timeline.report, frames=sum(p["count"] for p in parts))
    return result, ui
