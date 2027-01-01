"""Video Timeline Studio actions. An editable project can reference a separate render checkpoint."""
from collections import Counter
from dataclasses import replace
from fractions import Fraction
import json
from pathlib import Path
import re
import shutil
from types import SimpleNamespace
from uuid import uuid4

from ..runtime.loop import LoopControl
from ..storage.json_store import read_json_object
from . import prepared_media, studio_clips, studio_project, studio_takes as takes, wan_native
from .creator import prepare
from .creator_media import connected_sources, fit_audio, fit_frame_clock, resolve_media
from .creator_planner import creator_clock, project
from .creator_runs import first_change, metadata, open_run, revised_inputs, revision_start, sync_saved_footage
from .creator_settings import saved_planning
from .creator_state import edges, parse_state, transitions
from .creator_writer import WRITING
from .frame_timeline import check_interrupted
from .ltx_timeline import is_ltx
from .minimax_h3_prompts import no_generated_sound, opening_guide
from .studio_preview import progress_clip
from .studio_render import DEFAULT_SAMPLER, render_resources, settings_for
from .video_checkpoint import caption_context, load_checkpoint, render_inputs
from .video_part_prompts import _part_rows
from .video_preview import VideoPreview
from .video_resume import part_seed, plan_ranges
from .video_run import NO_SAVED_RUNS, available_video_runs, load_manifest, run_revision
from .video_scene_transitions import picture_context, resolve_transitions
from .video_source_guidance import H3_VIDEO, MODEL_AUDIO, is_guided
from .video_timeline import NATIVE_MODES, model_path
from .video_transitions import render_scene_transitions

RENDERS = ("resume", "retake")
REMOVALS = ("remove_take", "clear_takes")
DEFAULTS = {"name": "Untitled", "path": "", "sampler": DEFAULT_SAMPLER, "seeds": {}, "overrides": {}}


def _seed(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,20}", value) or int(value) >= 2**64:
        raise ValueError("Use a decimal seed between 0 and 18446744073709551615.")
    return int(value)


def parse(raw):
    state = parse_state(raw, studio=True)
    action = state.pop("action", "output")
    options = state.pop("operation", {})
    studio = {**DEFAULTS, **state.pop("studio", {})}
    sampler = {**DEFAULT_SAMPLER, **studio["sampler"]}
    if sampler.keys() != DEFAULT_SAMPLER.keys() or any(type(sampler[k]) is not bool for k in ("pipe", "preview", "increment")):
        raise ValueError("Invalid Studio sampler settings.")
    studio["sampler"] = sampler
    _seed(sampler["seed"])
    for key in ("seeds", "overrides"):
        if not isinstance(studio[key], dict):
            raise ValueError("Invalid part seed or prompt.")
        studio[key] = studio[key].copy()
        for number, value in studio[key].items():
            if not re.fullmatch(r"[1-9][0-9]{0,5}", number) or not isinstance(value, str) or len(value) > 65536:
                raise ValueError("Invalid part seed or prompt.")
            if key == "seeds":
                _seed(value)
    if "override_groups" in studio:
        groups = studio["override_groups"]
        if not isinstance(groups, dict) or any(
            not isinstance(key, list) or len(key) != 2 or not isinstance(key[0], list)
            or not all(isinstance(s, str) for s in key[0]) or type(key[1]) is not int or key[1] < 1
            for key in groups.values()
        ):
            raise ValueError("Invalid shot groups for part prompts.")
    if not isinstance(studio["name"], str) or len(studio["name"]) > 80 or not isinstance(options, dict):
        raise ValueError("Invalid project settings.")
    if "input_size" in studio:
        size = studio["input_size"]
        if (not isinstance(size, list) or len(size) != 2 or
                any(n is not None and (type(n) is not int or n < 1) for n in size)):
            raise ValueError("Invalid saved input size.")
    state["writer_mode"] = "creator"
    state["stop"] = True
    return state, studio, action, options


def _planned(timeline):
    kind, fps, _ = plan_ranges(timeline.plan)
    return [p["prompt"] for p in _part_rows(kind, timeline.plan, fps,
            [scene.prompt for scene in timeline.scenes], "")]


def _progress(control, request, **fields):
    from server import PromptServer

    server = getattr(PromptServer, "instance", None)
    if server and control.prompt_id:
        server.send_sync("rvtools.video-studio", {
            "request": request, "token": control.token, "prompt_id": control.prompt_id, **fields,
        }, server.client_id)


def _structural(before, state):
    # Prompt edits can produce candidates without changing the saved frame plan.
    old = {s["id"]: s["prompt"] for s in before["shots"]}
    shots = [{**s, "prompt": old.get(s["id"], "")} for s in state["shots"]]
    return first_change(before, {**state, "shots": shots, "direction": before["direction"], "sound": before["sound"]})


def _part_keys(parts):
    # A timing edit may move a shot to a different part number. Distinguish
    # successive technical splits of the same shot without using frame offsets.
    seen = Counter()
    for part in parts:
        shots = tuple(part["shots"])
        seen[shots] += 1
        yield shots, seen[shots]


def _reviewed_parts(saved, protected, before, after):
    """Map reviewed checkpoint prompts by shot group and split."""
    positions = {key: n for n, key in enumerate(_part_keys(after), 1)}
    mapped, missing = {}, []
    for old, key in enumerate(_part_keys(before), 1):
        if old not in protected:
            continue
        number = positions.get(key)
        if number is None:
            missing.append(str(old))
        else:
            mapped[number] = saved[old - 1]
    return mapped, missing


def _bind_overrides(studio, keys):
    # Pending edits can belong to a newer plan than the checkpoint.
    edited = studio["overrides"].keys() | studio["seeds"].keys()
    studio.pop("override_groups", None)
    if edited:
        studio["override_groups"] = {str(n): [list(shots), split]
                                     for n, (shots, split) in enumerate(keys, 1)
                                     if str(n) in edited}


def _remap_edits(studio, keys):
    groups = studio.pop("override_groups", {})
    if not groups:
        return []
    positions = {key: str(n) for n, key in enumerate(keys, 1)}
    missing = set()
    for edits in (studio["overrides"], studio["seeds"]):
        # Remove every old number before assigning new ones, including swaps.
        pending = {key: edits.pop(key) for key in groups if key in edits}
        for key, value in pending.items():
            shots, split = groups[key]
            number = positions.get((tuple(shots), split))
            if number is None:
                missing.add(key)
            else:
                edits.setdefault(number, value)
    return sorted(missing, key=int)


def _resolve(data, timeline, state, studio, baseline, action, ui):
    built = _planned(timeline)
    saved = takes.prompts(data) if data else built
    first = _structural(baseline, state) if baseline else 0
    if data and plan_ranges(data.plan) != plan_ranges(timeline.plan) and not first:
        first = 1
    if first:
        if state["run"]["restart"]:
            first = revision_start(data, timeline, state["run"]["completed"])
        ui["warnings"].append(f"Timing or inputs changed. Resume creates a separate run from part {first}.")
        if action == "retake":
            raise ValueError("This edit needs a new plan. Use Resume unfinished to branch the run.")
    resolved = built.copy()
    ui["protected"] = []
    if baseline and "override_groups" not in studio:
        _bind_overrides(studio, _part_keys(baseline["parts"]))
    keys = list(_part_keys(state["parts"]))
    missing = _remap_edits(studio, keys)
    if missing:
        message = f"Shot grouping changed. Draft edits for parts {', '.join(missing)} no longer match."
        if action in RENDERS:
            raise ValueError(f"{message} Use Calculate parts to review the new grouping before rendering.")
        ui["warnings"].append(f"{message} Undo the timing change to recover them.")
    if data:
        state["run"]["restart"] = first
        previous = {s["id"]: s for s in baseline["shots"]}
        fields = ("prompt", "duration", "image") if first else ("prompt",)
        changed = {s["id"] for s in state["shots"]
                   if any(s.get(k) != previous.get(s["id"], {}).get(k) for k in fields)}
        old_keys = list(_part_keys(baseline["parts"]))
        by_split = dict(zip(old_keys, saved, strict=True))
        if first and model_path(data.plan) == "H3 lip-sync":
            # The same shot can change from previous-frame continuity to a
            # fresh picture, or acquire a timing cue after the run is opened.
            old_guides = {key: opening_guide(data.plan, task)
                          for key, task in zip(old_keys, data.plan["tasks"], strict=True)}
            for key, task in zip(keys, timeline.plan["tasks"], strict=True):
                if key in by_split and old_guides[key] != opening_guide(timeline.plan, task):
                    del by_split[key]
        global_edit = any(state[k] != baseline[k] for k in ("direction", "sound"))
        protected = takes.protected_parts(data, ui["takes"], baseline)
        reviewed, missing = _reviewed_parts(saved, protected, baseline["parts"], state["parts"])
        if missing:
            numbers = ", ".join(missing)
            ui["warnings"].append(f"Shot grouping changed. Reviewed prompts for parts {numbers} remain in the original run.")
        for number, part in enumerate(state["parts"], 1):
            shots = part["shots"]
            edited = global_edit or not changed.isdisjoint(shots)
            if number in reviewed:
                ui["protected"].append(number)
                resolved[number - 1] = reviewed[number]
                if (first or edited) and str(number) not in studio["overrides"]:
                    ui["warnings"].append(f"Part {number} keeps its reviewed prompt. Rebuild from shots to apply your edit.")
            elif not edited:
                # Picking a take can give its continuations a different direction
                # from the global draft. Retiming another shot may renumber them.
                index = number - 1
                resolved[index] = by_split.get(keys[index], built[index])
    _bind_overrides(studio, keys)
    for number in studio["overrides"].keys() | studio["seeds"].keys():
        if int(number) > len(resolved):
            raise ValueError(f"Part {number} is outside this plan. Reset part edits under Grouped prompt.")
    for number, text in studio["overrides"].items():
        index = int(number) - 1
        resolved[index] = text if text.strip() else built[index]
    ui.update(grouped=built, effective=resolved)
    return first


def _soundtrack_only(state):
    family = state["planning"]["model"]
    return family in (*NATIVE_MODES, H3_VIDEO) and no_generated_sound(state["sound"])


def _prompt_warning(numbers):
    listed = ", ".join(str(n) for n in numbers[:12])
    if len(numbers) > 12:
        listed += f" and {len(numbers) - 12} more"
    subject = f"Shot {listed} needs" if len(numbers) == 1 else f"Shots {listed} need"
    return (f"{subject} a prompt or reference image before rendering. "
            "Enter a shot prompt or accept a Smart LM draft.")


def _missing_prompts(state, timeline, ui, start=0, end=None):
    # A video-driven edit can use its guide throughout without shot prompts.
    # A video used only for timing or audio doesn't provide that guidance.
    if is_guided(timeline.plan) and not any(row["prompt"].strip() for row in state["shots"]):
        return []
    # Inspect the shots that actually feed each requested part. A text-only
    # model can ignore an assigned image, and template text can mask an empty shot.
    missing = {row["id"]: i for i, (row, scene) in enumerate(
        zip(state["shots"], timeline.description_scenes, strict=True), 1)
        if not row["prompt"].strip() and scene.image is None}
    if not missing:
        return []
    protected = set(ui["protected"])
    gaps = set()
    for i, part in enumerate(state["parts"][start:end], start):
        prompt = ui["effective"][i]
        if prompt.strip() and (i + 1 in protected or prompt != ui["grouped"][i]):
            continue
        gaps.update(missing[key] for key in part["shots"] if key in missing)
    return sorted(gaps)


def _render(state, studio, action, options, inputs, timeline, data, path, first, ui, owner, *, originals):
    resolved = ui["effective"]
    revision = state.get("run", {}).get("revision", "")
    previous = load_manifest(takes.checked(path, revision))[0] if path else None
    completed = state.get("run", {}).get("completed", 0)
    directory = None
    if path and first and len(Path(takes.relative(path)).parts) >= 3 and (path.parent / "studio_takes.json").is_file():
        # An automatic timing branch belongs beside the original run in the same project.
        directory = path.parent.parent
    if data and first and metadata(timeline.plan)["creator"]["restart"]:
        data, restart, _ = revised_inputs(data, timeline, revision, completed, 0)
        completed = min(completed, max(0, restart - 1))
        path = None
    elif data and first:
        # A reconstructed legacy edit can project to different ranges even with unchanged shots.
        data, path, completed = None, None, 0
    total = len(resolved)
    if action == "retake":
        part = options.get("part")
        if type(part) is not int or not 1 <= part <= min(completed + 1, total):
            raise ValueError("Choose a completed part or the next unfinished part.")
        start = part - 1
        end = max(part, completed) if options.get("following") else part
    else:
        start, end = completed, total
    if start >= end:
        raise ValueError("The cut is complete. Select a part to retake.")
    if gaps := _missing_prompts(state, timeline, ui, start, end):
        raise ValueError(_prompt_warning(gaps))
    resources, loader = render_resources(inputs)
    if originals is not None:
        # Only archive after validating this render. The checkpoint's motion
        # file may contain only silent control maps, so keep connected sources.
        directory, pipe = originals
        studio_project.archive(metadata(timeline.plan)["creator"], directory, pipe, connected_only=True)
    if not data:
        data = render_inputs(timeline, ui["width"], ui["height"], caption_audio=inputs.get("caption_audio"),
                             caption_start=inputs.get("caption_start", 0.), caption_review=inputs.get("caption_review") or None)
    family = model_path(data.plan)
    settings = settings_for(studio["sampler"], resources, family, data.plan)
    if _soundtrack_only(state):
        settings["decode_audio"] = False
    data = replace(data, video_loader=loader or data.video_loader)
    # Appending to the cut checkpoints all unfinished drafts. An alternate
    # take only owns the parts selected for that retake.
    prompt_end = total if start == completed else end
    changes = {str(i + 1): resolved[i] for i in range(start, prompt_end)}
    # A picked continuation may carry a different direction from the current
    # shot builder. Only reviewed text and explicit edits can be overrides.
    reviewed = set(ui["protected"])
    automatic = [ui["grouped"][i] if i + 1 in reviewed or str(i + 1) in studio["overrides"] else prompt
                 for i, prompt in enumerate(resolved)]
    manual = reviewed.difference(range(start + 1, prompt_end + 1))
    manual.update(i + 1 for i in range(start, prompt_end) if resolved[i] != automatic[i])
    data = takes.with_prompts(data, changes, manual, seeds=studio["seeds"])
    if start == completed and path:
        # A stop can make the very next checkpoint the one that gets reopened.
        # Save the pending shot text alongside its already resolved part prompts.
        pending = {key for part in state["parts"][start:] for key in part["shots"]}
        drafts = [s for s in state["shots"] if s["id"] in pending]
        data = takes.with_drafts(data, drafts, direction=state["direction"], sound=state["sound"])
    new_run = not path
    if new_run:
        path = takes.start(data, directory or studio_project.destination(inputs, studio, reserve=True),
                           previous, completed, ui.get("takes", ()))
        revision = run_revision(path) if completed else ""
        if completed:
            previous = load_manifest(path)[0]
    control = LoopControl(str(getattr(owner, "unique_id", "")))
    batch = uuid4().hex
    playback = []
    ranges = plan_ranges(data.plan)[2]
    monitor = action == "resume" and options.get("monitor") and settings["preview"]
    try:
        monitor_audio = data.audio
        if monitor and not new_run and start + 1 < end:
            _, monitor_audio = _delivery(state, path, data)
        for i in range(start, end):
            check_interrupted()
            seed = part_seed(_seed(settings["seed"]), i, settings["increment"])
            if number := studio["seeds"].get(str(i + 1)):
                seed = _seed(number)
            _progress(control, ui["request"], part=i + 1, end=end, seed=str(seed))
            drafts = takes.draft_shots(data, i, state)
            if action == "retake":
                data = takes.with_drafts(data, drafts)
            previous, revision, record = takes.render_part(
                path, revision, data, i, previous, resources, settings, seed, batch, drafts, automatic)
            _progress(control, ui["request"], part=i + 1, end=end, path=takes.relative(path),
                      revision=revision, take=record["id"], completed=max(completed, i + 1))
            if control.stop.is_set():
                break
            if monitor and i + 1 < end:
                # Keep the files alive only while the browser is waiting for this render.
                frame, count = ranges[i]
                try:
                    movie, clip = progress_clip(previous, frame if playback else 0, frame + count, data.fps, monitor_audio)
                except (OSError, ValueError, ImportError) as error:
                    ui["warnings"].append(f"Playback during sampling unavailable. {error}")
                    monitor = False
                else:
                    playback.append(movie)
                    _progress(control, ui["request"], part=i + 1, end=end, clip=clip)
                if control.stop.is_set():
                    break
    finally:
        control.active = False
        # Before the first append only the newly copied inputs exist.
        if new_run and not revision and not path.exists():
            shutil.rmtree(path.parent, ignore_errors=True)
    studio["path"] = takes.relative(path)
    ui.update(rendered={"part": start + 1, "batch": batch}, stopped=control.stop.is_set())
    return path


def _delivery(state, path, data, *, frame_count=None):
    """Apply mix and picture edits on the picked clock, without re-running a model or editing the checkpoint."""
    info = metadata(data.plan)
    audio = data.audio
    if not state.get("run") or not state["shots"]:
        return info, audio
    planned_frames = sum(n for _, n in plan_ranges(data.plan)[2])
    if frame_count is None:
        frame_count = planned_frames
    elif type(frame_count) is not int or not 0 < frame_count <= planned_frames:
        raise ValueError("Saved cut frame count is outside its render plan.")
    route = state["audio"]["soundtrack"]
    # Inherit and Automatic still supply the edit preview. A model-audio cut
    # keeps its embedded sound unless the editor selects a replacement track.
    model_audio = state["run"].get("source_guidance", {}).get("audio_mode") == MODEL_AUDIO
    soundtrack_only = _soundtrack_only(state)
    if route == "mute" or (model_audio and not soundtrack_only and route in ("inherit", "auto")):
        audio = None
    elif route != "saved-soundtrack" or any(
        m["id"] == route and (m.get("file") or m.get("start") or m.get("end")) for m in state["media"]
    ):
        baseline, bindings, _ = open_run(str(path))
        sync_saved_footage(state, baseline)
        tracks = resolve_media(state, {}, bindings, False)[3]
        # A prefix ends on a rendered frame boundary. Only a finished edit
        # can end partway through the final frame and need silence padding.
        duration = Fraction(frame_count, data.fps) if frame_count < planned_frames else edges(baseline["shots"])[-1]
        audio = fit_audio(tracks["soundtrack"], duration, state["audio"]["fit"])
        audio = fit_frame_clock(audio, frame_count, data.fps)
    if soundtrack_only and audio is None:
        # Older takes can contain embedded model sound. None would play it again.
        import torch

        samples = round(Fraction(frame_count * 48000, data.fps))
        audio = {"sample_rate": 48000, "waveform": torch.zeros(1, 1, 1).expand(1, 1, samples)}
    try:
        scenes, _ = creator_clock((state, {}), data.fps, None)
        saved_boundaries = info.get("scene_boundaries")
        # Older plain-cut runs omitted the boundary list. Only use the
        # checkpoint's shot clock as evidence that the draft still matches.
        if saved_boundaries is None and (saved_shots := info.get("creator", {}).get("shots")):
            saved_frames = project(saved_shots, data.fps)
            if saved_frames[-1] == planned_frames:
                saved_boundaries = saved_frames[1:-1]
    except ValueError:
        # Planning validates the draft. An unprojectable shot cannot replace
        # the transitions already committed to the picked cut.
        return info, audio
    boundaries = [scene.start for scene in scenes[1:]]
    # A timing draft belongs to a future branch. Keep the saved joins until that branch is rendered.
    if boundaries == saved_boundaries and scenes[-1].end == planned_frames:
        effects = resolve_transitions(scenes, transitions(state), h3=False, protect_source_edits=False)
        info = {**info, "scene_boundaries": boundaries, "scene_transitions": list(effects.values())}
    return info, audio


def _assembled(path, manifest, audio):
    source, _, fps, width, height, count, report = load_manifest(path, manifest)
    if audio is not None:
        audio = {**audio, "waveform": audio["waveform"][..., :round(count * audio["sample_rate"] / fps)]}
    if hasattr(source, "complete_audio"):
        source.complete_audio = audio
    return source, audio, fps, width, height, count, report


def _view(path, data, manifest, ui, owners, options):
    selected, _ = takes.select(path, data, options) if options.get("take") else (manifest, data)
    info, mix = _delivery(ui["state"], path, data, frame_count=manifest["frame_count"])
    for name, value in (("cut", manifest), ("candidate", selected)):
        if name == "candidate" and selected == manifest:
            continue
        source, audio, fps, *_ = _assembled(path, value, mix)
        viewer = VideoPreview(SimpleNamespace(unique_id=name, extra_pnginfo=None, prompt=None))
        result = viewer.execute(source, fps, audio, transition_plan={"source_metadata": info})
        ui[name] = result.ui["rvtools_video"][0]
        owners.append(source)


def _unlock_edit(state, studio, path, *, reset):
    """Keep the saved cut available while the project returns to an editable draft."""
    if not reset:
        data = load_checkpoint(str(path))
        groups = takes.catalog(path, data, read_json_object(path))
        baseline = metadata(data.plan).get("creator") or {}
        if not baseline.get("parts"):
            baseline = open_run(str(path))[0]
        before = baseline["parts"]
        parts = state.get("parts") or before
        overrides = studio["overrides"]
        keys = list(_part_keys(parts))
        if not state.get("parts") and studio.get("override_groups"):
            # The editor invalidated the current plan. Keep any new splits
            # alongside the saved ones until the next calculation maps both.
            pending = ((tuple(shots), split) for shots, split in studio["override_groups"].values())
            keys = list(dict.fromkeys([*keys, *pending]))
        _remap_edits(studio, keys)
        reviewed, _ = _reviewed_parts(takes.prompts(data), takes.protected_parts(data, groups, baseline), before, parts)
        for number, text in reviewed.items():
            # A pending edit (including Rebuild from shots) takes precedence.
            overrides.setdefault(str(number), text)
        _bind_overrides(studio, keys)
    run = state.pop("run")
    state.pop("parts", None)
    if "directory" not in studio and (path.parent / "studio_takes.json").is_file() and path.parent.parent != studio_project.root():
        # Open run can arrive without a loaded project document. Keep new runs
        # beside it without assuming ownership of a saved project revision.
        studio["directory"] = takes.relative(path.parent.parent)
    studio.update(source=studio["path"], path="")
    if any(m.get("binding") == "saved-motion" for m in state["media"]):
        originals = [m for m in state.get("original_media", ()) if m["kind"] == "video"]
        usable = [m for m in originals if m.get("file") or m.get("binding") == "video:0"]
        if run.get("source_guidance", {}).get("prepared_guide") or (originals and usable == originals):
            # A checkpoint can contain just the control frames. Use the original
            # playlist with its trims and audio when processing becomes editable.
            state["media"] = [m for m in state["media"] if m.get("binding") != "saved-motion"]
            state["media"].extend(usable)
            state.pop("original_media", None)
    if reset:
        state.update(shots=[], automatic=True)
        state.pop("tail_trim", None)
        studio.pop("override_groups", None)
        studio.update(seeds={}, overrides={})


def _sync_picked_drafts(state, previous, current, groups):
    """Only take over the shots belonging to a changed pick. Keep other edits and part overrides."""
    drafts = {}
    for old, new, group in zip(previous, current, groups):
        if old != new:
            picked = next(t for t in group if t["picked"])
            drafts.update((s["id"], s["prompt"]) for s in picked.get("shots", ()))
    for shot in state["shots"]:
        if shot["id"] in drafts:
            shot["prompt"] = drafts[shot["id"]]


def operate(state, studio, action, options, inputs, owner):
    request = state.get("request", "")
    if action == "list":
        return {"action": action, "request": request, "projects": studio_project.available(),
                "runs": [p for p in available_video_runs() if p != NO_SAVED_RUNS]}, []
    if action == "load_project":
        state, studio, _, _ = parse(studio_project.load(options.get("path")))
        state["request"] = request
    planning = action == "parts" or action in RENDERS
    recovering = action == "open" and options.get("recover") is True
    changes_plan = planning or recovering or action in (*REMOVALS, "build", "detect", "retime", "assign_images")
    if state.get("parts") and changes_plan:
        _bind_overrides(studio, _part_keys(state["parts"]))
    path = studio["path"]
    changed_cut = False
    if action == "open":
        path = takes.checked(options.get("path") or path)
        studio.pop("source", None)
        if not recovering:
            studio.pop("override_groups", None)
            studio.update(seeds={}, overrides={})
        if studio.get("directory") != takes.relative(path.parent.parent):
            studio.pop("project_revision", None)
            studio.pop("directory", None)
            studio.pop("input_size", None)
        studio.update(path=takes.relative(path), name=path.parent.parent.name)
    elif action == "load_project" and path:
        path = takes.checked(path)
        if path.parent.parent != studio_project.checked(studio["directory"]):
            raise ValueError("The saved run belongs to a different project.")
        revision = run_revision(path)
        changed_cut = state["run"]["revision"] != revision
        state["run"]["revision"] = revision
    elif path:
        path = takes.checked(path, state.get("run", {}).get("revision", ""))
    if action == "project_folder":
        directory = studio_project.upload_destination(inputs, studio, path)
        return {"action": action, "request": request, "directory": takes.relative(directory), "name": directory.name}, []
    previous_picks = None
    if action in (*REMOVALS, "pick", "restore"):
        if not path:
            raise ValueError("Select a saved run before editing takes.")
        if action != "clear_takes":
            previous_picks = read_json_object(path)["chunks"]
        rev = state["run"]["revision"]
        if action == "pick":
            takes.pick(path, load_checkpoint(str(path)), rev, options, draft=state.get("parts"))
        elif action == "restore":
            takes.restore(path, rev)
        elif action == "clear_takes" or not takes.remove_take(path, rev, options, draft=state.get("parts")):
            _unlock_edit(state, studio, path, reset=action == "clear_takes" and options.get("reset_timeline") is True)
            path = None
        if path:
            state["run"]["revision"] = run_revision(path)
    pipe = {**(inputs.get("folder_pipe") or {}), **inputs}
    if path:
        pipe["run_path"] = str(path)
        if action in REMOVALS:
            # Removing an alternate can leave the saved motion guide in use.
            pipe.pop("reference_video", None)
    elif studio.get("input_size"):
        for field, value in zip(("width", "height"), studio["input_size"], strict=True):
            if value:
                pipe.setdefault(field, value)
    if studio.get("source") and not path:
        source, bindings, _ = open_run(str(takes.checked(studio["source"])))
        if (source["run"].get("source_guidance", {}).get("prepared_guide")
                or "saved-motion" in bindings and not any(m.get("binding") == "saved-motion" for m in state["media"])):
            # A branch edits the original footage. The checkpoint's motion.mp4
            # already contains control frames and must never be processed again.
            bindings.pop("saved-motion", None)
        else:
            sync_saved_footage(state, source)
        if "saved-motion" not in bindings:
            # The next run's originals come from this draft's current media,
            # including any footage first connected after the old cut.
            state.pop("original_media", None)
        # Let resolve_media discover new connections and enforce removed slots.
        # Existing checkpoint pixels and tracks still own their binding IDs.
        pipe["creator_bindings"] = {**connected_sources(pipe), **bindings}
        pipe.setdefault("width", source["run"]["width"])
        pipe.setdefault("height", source["run"]["height"])
    captures = ("pick", "restore", "watch", "refresh", "save_project", "load_project", *REMOVALS)
    task = "continue" if action in RENDERS else "capture" if action in captures else action
    directory = studio_project.destination(inputs, studio, path, reserve=action == "save_project" or action in RENDERS)
    with prepared_media.project(directory, request):
        result, ui = prepare({**state, "action": task}, pipe, studio=True)
        owners = result["creator_previews"]
        state = ui["state"]
        ui["action"] = action
        if action in ("build", "detect") and (state.get("storyboard", "").strip() and state["mode"] == "story"
                                               or pipe.get("scene_prompts")):
            family = state["planning"]["model"]
            pictures = set(result.get("picture_ids", ()))
            if family in studio_clips.FPS and state["planning"][studio_clips.mode_key(family)] == wan_native.TEXT:
                pictures.clear()
            gaps = [i for i, row in enumerate(state["shots"], 1)
                    if not row["prompt"].strip() and row.get("image") not in pictures]
            if gaps:
                ui["warnings"].append(_prompt_warning(gaps))
        if changed_cut:
            ui["warnings"].append("The run advanced since this save. Review the current takes with your saved edits.")
        if action in WRITING:
            writer = result.get("creator_writer")
            if writer:
                skipped = writer.write_drafts(owner)
                if skipped:
                    ui["targets"] = [s for index, s in zip(writer.selected, writer.ids, strict=True) if index not in skipped]
                    ui["warnings"].append("No usable draft for shots " + ", ".join(str(i + 1) for i in skipped))
            ui["drafts_ready"] = True
        # Analysis can be the first consumer to materialize the working footage.
        if not path and (directory / "prepared").is_dir() and not studio.get("directory"):
            studio.update(directory=takes.relative(directory), name=directory.name)
    if planning:
        timeline = result.get("creator_timeline")
        if timeline is None:
            raise ValueError("Build the timeline before planning or rendering. Apply pending source changes first.")
        if _soundtrack_only(state) and timeline.soundtrack is None and result.get("soundtrack") is not None:
            # Keep even a connected recording in the checkpoint when N/A overrides model audio.
            mix = fit_audio(result["soundtrack"], Fraction(ui["frames"], ui["fps"]), "pad")
            timeline = replace(timeline, soundtrack=mix)
        data = load_checkpoint(str(path)) if path else None
        baseline = open_run(str(path))[0] if path else None
        if data:
            ui["takes"] = takes.catalog(path, data, read_json_object(path))
        first = _resolve(data, timeline, state, studio, baseline, action, ui)
        if action == "parts" and (gaps := _missing_prompts(state, timeline, ui)):
            ui["warnings"].append(_prompt_warning(gaps))
        if action in RENDERS:
            path = _render(state, studio, action, options, inputs, timeline, data, path, first, ui, owner,
                           originals=None if path else (directory, pipe))
            # Replace transient links with the new checkpoint's own sources on first render.
            if not baseline or first:
                saved, _, _ = open_run(str(path))
                saved["planning"] = saved_planning(saved, saved["run"])
                state = ui["state"] = saved
                ui["saved_parts"] = saved["parts"]
                studio.pop("source", None)
    if path:
        manifest = read_json_object(path)
        data = load_checkpoint(str(path))
        state["run"].update(completed=len(manifest["chunks"]), revision=run_revision(path, manifest))
        ui["takes"] = takes.catalog(path, data, manifest)
        state["run"]["total"] = len(ui["takes"])
        if previous_picks is not None:
            _sync_picked_drafts(state, previous_picks, manifest["chunks"], ui["takes"])
        ui["canRestore"] = bool(manifest.get("history", {}).get("backup"))
        saved = takes.prompts(data)
        ui.setdefault("effective", saved)
        ui.setdefault("grouped", saved)
        if recovering:
            # An interrupted timing branch has a new plan. The browser still
            # holds the original draft with its previous part numbers.
            keys = list(_part_keys(state["parts"]))
            _remap_edits(studio, keys)
            _bind_overrides(studio, keys)
        elif action == "open":
            # Unfinished parts have no catalog record to recover their explicit seeds from.
            for number, seed in metadata(data.plan).get("studio_seeds", {}).items():
                if state["run"]["completed"] < int(number) <= len(ui["takes"]):
                    _seed(seed)
                    studio["seeds"][number] = seed
            # Resume with the last picked take's editable controls. Its derived
            # schedule stays in the catalog and is rebuilt by the active family.
            settings = next((t["settings"] for group in reversed(ui["takes"]) for t in group
                             if t["picked"] and t.get("settings")), None)
            if settings:
                family = model_path(data.plan)
                keys = DEFAULT_SAMPLER
                if is_ltx(data.plan):
                    keys = ("seed", "increment", "preview")
                elif family in wan_native.FPS:
                    keys = wan_native.sampler_keys(family)
                studio["sampler"] = {**DEFAULT_SAMPLER, **{k: settings[k] for k in keys if k in settings}}
        if action == "watch":
            _view(path, data, manifest, ui, owners, options)
    state["studio"] = studio
    if action == "save_project":
        if not path and any(ui["input_size"]):
            studio["input_size"] = ui["input_size"]
        studio_project.archive(state, directory, pipe)
        if not path:
            # The saved branch now owns the pictures and audio it inherited.
            studio.pop("source", None)
        studio_project.save(state, directory)
    return ui, owners


def output(state, studio):
    if not studio["path"]:
        return None
    path = takes.checked(studio["path"], state.get("run", {}).get("revision", ""))
    manifest = read_json_object(path)
    if manifest["status"] != "complete" and not studio.get("partial"):
        raise ValueError("Finish the missing parts or enable Output completed prefix in Review & output.")
    data = load_checkpoint(str(path))
    info, mix = _delivery(state, path, data, frame_count=manifest["frame_count"])
    source, audio, fps, width, height, count, report = _assembled(path, manifest, mix)
    context = caption_context(data)
    context.pop("video_transitions", None)
    context.update(picture_context(info))
    picked = [t for group in takes.catalog(path, data, manifest) for t in group if t["picked"]]
    generation = {**context, "width": width, "height": height, "fps": fps, "video_parts": picked,
                  "model_family": model_path(data.plan), "run_path": str(path)}
    if picked:
        generation.update(picked[0]["settings"])
        loader = picked[0].get("loader") or {}
        for field, name in (("model", "model_name"), ("vae", "vae_name"), ("loras", "lora_names")):
            if loader.get(field):
                generation[name] = loader[field]
        if picked[0]["seed"]:
            generation["seed"] = int(picked[0]["seed"])
    return (render_scene_transitions(source, context, audio), audio, fps, width, height, count, count / fps,
            context, str(path), generation, json.dumps(picked, ensure_ascii=False), report)
