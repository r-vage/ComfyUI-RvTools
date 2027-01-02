"""Immutable takes with reversible picks and removals in the saved run manifest."""
import hashlib
import json
import shutil
import tempfile
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import folder_paths

from ..storage.json_store import locked_path, read_json_object, write_json_object
from . import h3_anti_drift
from .creator_runs import metadata
from .ltx_timeline import is_ltx
from .video_checkpoint import _opening_reference, load_checkpoint, save_checkpoint, verify_part
from .video_part_prompts import _part_rows, apply_prompt_edits
from .video_resume import PartReplacement, _prefix, plan_ranges
from .video_run import VideoStorage, create_run_directory, load_manifest, run_revision
from .video_run_history import _read_backup, _snapshot, _sync_saved_files, restore_backup, selected_run_path, update_directory
from .video_source_guidance import H3_VIDEO, continuation_frames, is_guided
from .video_timeline import model_path


def relative(path):
    return Path(path).resolve().relative_to(Path(folder_paths.get_output_directory()).resolve()).as_posix()


def checked(path, revision=None):
    path = selected_run_path(str(path))
    if any(p in (".versions", ".backups") for p in path.parts) or path.is_symlink():
        raise ValueError("Select the active run, not a backup or a staged take.")
    if revision is not None and (not revision or revision != run_revision(path)):
        raise ValueError("The selected cut changed. Reopen this run to review the latest picks.")
    return path


def prompts(data):
    kind, fps, _ = plan_ranges(data.plan)
    return [row["prompt"] for row in _part_rows(kind, data.plan, fps, data.prompts, data.first_part_prompt)]


def _with_metadata(data, info):
    if isinstance(data.plan, dict):
        return replace(data, plan={**data.plan, "source_metadata": info})
    return replace(data, plan=replace(data.plan, source_metadata=info))


def with_prompts(data, changes, manual, *, seeds=None):
    if not changes:
        return data
    data = apply_prompt_edits(data, {"enabled": True, "source": data.prompt_source_id, "edits": changes}, 0)
    # A stopped queue has no take records yet for its remaining parts.
    # Keep manual overrides distinct from automatically rebuilt shot text.
    info = {**metadata(data.plan), "studio_overrides": sorted(manual)}
    if seeds is not None:
        info["studio_seeds"] = dict(seeds)
    return _with_metadata(data, info)


def _checkpoint_overrides(data):
    plan = data.plan
    info = metadata(plan)
    if "studio_overrides" in info:
        return set(info["studio_overrides"])

    # Earlier frame checkpoints use a task override. Clip plans store the
    # final text in each clip and the original text once per shot group.
    tasks = plan.get("tasks", []) if isinstance(plan, dict) else []
    if model_path(plan) == "WAN InfiniteTalk":
        tasks = [plan.get("base_prompt") or {}, *tasks]
    if tasks:
        return {i for i, task in enumerate(tasks, 1) if task.get("prompt_override")}
    if isinstance(plan, dict):
        clips = ((c["part"], c["prompt"]) for c in plan["clips"])
        original = plan.get("reviewed_prompts")
    else:
        clips = ((c.part, c.prompt) for c in plan.clips)
        original = info.get("reviewed_prompts")
    return {i for i, (part, text) in enumerate(clips, 1) if original and part < len(original) and text != original[part]}


def protected_parts(data, groups, baseline):
    # A resumed legacy cut may still list the parent's reviewed prompts. If
    # the archived story reproduces every clip, its lines are editable shots.
    recovered = baseline.get("run", {}).get("recovered_ordered")
    protected = set() if recovered and "studio_overrides" not in metadata(data.plan) else _checkpoint_overrides(data)
    for number, group in enumerate(groups, 1):
        picked = next((t for t in group if t["picked"]), {})
        if picked.get("override"):
            protected.add(number)
        elif "override" in picked:
            protected.discard(number)
    return protected


def with_drafts(data, drafts, *, direction=None, sound=None):
    """Keep the original shot text distinct from a reviewed, timed part prompt."""
    info = metadata(data.plan)
    if not drafts or not info.get("creator"):
        return data
    edits = {d["id"]: d["prompt"] for d in drafts}
    creator = info["creator"].copy()
    creator["shots"] = [{**s, "prompt": edits.get(s["id"], s["prompt"])} for s in creator["shots"]]
    if direction is not None:
        creator["direction"] = direction
    if sound is not None:
        creator["sound"] = sound
    return _with_metadata(data, {**info, "creator": creator})


def _identity(data):
    # Each new run/branch has its own library. Picks retain the source key, including on legacy checkpoints.
    identity = (data.prompt_source_id, model_path(data.plan), data.width, data.height, plan_ranges(data.plan))
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def _id(chunk):
    return hashlib.sha256(chunk["file"].encode()).hexdigest()[:24] if chunk else ""


def _library(path, data, manifest):
    library = path.parent / "studio_takes.json"
    if library.is_symlink():
        raise ValueError("The take catalog must belong to this run.")
    key = _identity(data)
    saved = read_json_object(library) if library.exists() else {}
    records = saved.get("records", {}) if saved.get("plan") == key else {}
    old = prompts(data)
    previous = ""
    for i, entry in enumerate(manifest["chunks"]):
        take = _id(entry)
        records.setdefault(take, {"id": take, "part": i + 1, "entry": entry, "seed": entry.get("seed", ""),
                                  "settings": {}, "prompt": old[i], "previous": previous, "batch": "",
                                  "loader": data.video_loader or {}})
        previous = take
    return library, {"version": 1, "plan": key, "records": records}


def _active_records(library, manifest):
    # Keep the catalog and media intact for Restore cut. A batch pick must
    # respect the same selection of available takes as the preview strip.
    removed = set(manifest.get("removed_takes", ()))
    return {key: record for key, record in library["records"].items()
            if key not in removed and record["part"] <= len(manifest["chunks"])}


def catalog(path, data, manifest):
    groups = [[] for _ in prompts(data)]
    _, library = _library(path, data, manifest)
    for take in _active_records(library, manifest).values():
        index = take["part"] - 1
        if not 0 <= index < len(groups):
            raise ValueError("A saved take belongs to an invalid part.")
        chunks = manifest["chunks"]
        picked = index < len(chunks) and take["id"] == _id(chunks[index])
        entry = take["entry"]
        groups[index].append({**{k: v for k, v in take.items() if k not in ("entry", "continuation")}, "picked": picked,
                              "start": entry["timeline_start"], "count": entry["count"]})
    return groups


def _staging(path):
    return Path(tempfile.mkdtemp(prefix="studio_", dir=update_directory(str(path))))


def _checkpoint(folder, path, data, part, revision):
    replacement = PartReplacement(None, part, 0, str(path), revision)
    save_checkpoint(folder, replace(data, replacement=replacement))


def select(path, data, options):
    manifest = read_json_object(path)
    _, library = _library(path, data, manifest)
    available = _active_records(library, manifest)
    part = options.get("part")
    record = available.get(options.get("take"))
    if not record or type(part) is not int or not 1 <= part <= len(manifest["chunks"]) or record["part"] != part:
        raise ValueError("Select a saved take for a completed part.")
    records = [record]
    batch = record.get("batch")
    if options.get("following") and batch:
        records.extend(item for item in available.values()
                       if item.get("batch") == batch and item["part"] > part)
    return _selection(manifest, data, records)


def _selection(manifest, data, records):
    chunks = list(manifest["chunks"])
    changes = {}
    drafts = []
    ranges = plan_ranges(data.plan)[2]
    parts = metadata(data.plan).get("creator", {}).get("parts", ())
    manual = _checkpoint_overrides(data)
    for item in records:
        number = item["part"]
        entry = item["entry"]
        if (not 1 <= number <= len(chunks) or _id(entry) != item["id"]
                or (entry["timeline_start"], entry["count"]) != ranges[number - 1]):
            raise ValueError("This take no longer fits the selected plan.")
        chunks[number - 1] = entry
        changes[str(number)] = item["prompt"]
        if item.get("override"):
            manual.add(number)
        elif "override" in item:
            manual.discard(number)
        if "continuation" in item and number <= len(parts):
            for index in range(len(chunks), len(parts)):
                if parts[index]["shots"] != parts[number - 1]["shots"]:
                    break
                if index + 1 not in manual:
                    changes[str(index + 1)] = item["continuation"]
        drafts.extend(item.get("shots", ()))
    return {**manifest, "chunks": chunks}, with_drafts(with_prompts(data, changes, manual), drafts)


def _check_draft_part(data, options, draft):
    """Reject a stale editor's request before it can modify a different shot."""
    saved = (metadata(data.plan).get("creator") or {}).get("parts")
    if not saved or draft is None:
        return
    number = options.get("part")
    if type(number) is not int or not 1 <= number <= len(saved):
        raise ValueError("Select a saved part.")
    end = len(saved) if options.get("following") else number
    if not isinstance(draft, list) or len(draft) < end:
        raise ValueError("The draft does not contain the selected saved part.")
    for index in range(number - 1, end):
        part = draft[index]
        if not isinstance(part, dict) or any(part.get(k) != saved[index][k] for k in ("shots", "start", "count")):
            raise ValueError("This draft no longer matches the saved part. Open the saved run to edit its takes.")


def pick(path, data, revision, options, *, draft=None):
    _check_draft_part(data, options, draft)
    updated, selected = select(path, data, options)
    _commit_selection(path, revision, updated, selected, options["part"], "replace")


def remove_take(path, revision, options, *, draft=None):
    """Return False when the editor should detach from the last saved cut."""
    with locked_path(path.parent / ".history-transaction"):
        checked(path, revision)
        current = read_json_object(path)
        data = load_checkpoint(str(path))
        _check_draft_part(data, options, draft)
        _, library = _library(path, data, current)
        records = _active_records(library, current)
        part, take = options.get("part"), options.get("take")
        chunks = current["chunks"]
        if (type(part) is not int or not 1 <= part <= len(chunks) or not isinstance(take, str)
                or take not in records or records[take]["part"] != part):
            raise ValueError("Select an available take for this part.")
        removed = {take}
        updated, selected = current.copy(), None
        if _id(chunks[part - 1]) == take:
            others = {key: item for key, item in records.items() if item["part"] == part and key != take}
            if others:
                replacement = options.get("replacement")
                if not isinstance(replacement, str) or replacement not in others:
                    raise ValueError("Choose a replacement take for this part.")
                updated, selected = _selection(current, data, [others[replacement]])
            else:
                # The run format requires a contiguous, nonempty prefix.
                if part < len(chunks) and options.get("through") != len(chunks):
                    raise ValueError("Confirm removal of the following parts to avoid a gap in the cut.")
                if part == 1:
                    return False
                removed.update(key for key, item in records.items() if item["part"] > part)
                updated.update(chunks=chunks[:part - 1], frame_count=chunks[part - 1]["timeline_start"], status="partial")
        updated["removed_takes"] = sorted(removed.union(current.get("removed_takes", ())))
        _publish(path, current, updated, selected, part, "remove", revision)
        return True


def restore(path, revision):
    current = read_json_object(path)
    backup = current.get("history", {}).get("backup")
    _, previous, info = _read_backup(path.parent, backup)
    later = current["chunks"][len(previous["chunks"]):]
    removed = set(previous.get("removed_takes", ()))
    # A shorter backup can be a deliberate removal. Restoring it must shorten
    # the cut too, unless the user has since rendered new parts to keep.
    if not previous.pop("shared_media", False) or not later or all(_id(entry) in removed for entry in later):
        return restore_backup(str(path), backup, revision)

    # A pick made on a partial run only covers the then-completed prefix.
    # Keep everything rendered since, including its prompts and shot drafts.
    if run_revision(path, previous) != info.get("revision"):
        raise ValueError("The selected backup changed since it was saved.")
    data = load_checkpoint(str(path))
    _, library = _library(path, data, current)
    records = []
    for part, entry in enumerate(previous["chunks"], 1):
        if entry == current["chunks"][part - 1]:
            continue
        record = library["records"].get(_id(entry))
        if not record or record["part"] != part or record["entry"] != entry:
            raise ValueError("The previous take is missing from this run's catalog.")
        records.append(record)
    updated, selected = _selection(current, data, records) if records else (current.copy(), None)
    removed.difference_update(_id(entry) for entry in later)
    if removed:
        updated["removed_takes"] = sorted(removed)
    else:
        updated.pop("removed_takes", None)
    _commit_selection(path, revision, updated, selected, records[0]["part"] if records else info["part"], "restore")


def _commit_selection(path, revision, updated, selected, part, operation):
    with locked_path(path.parent / ".history-transaction"):
        checked(path, revision)
        current = read_json_object(path)
        if current == updated:
            return
        _publish(path, current, updated, selected, part, operation, revision)


def _publish(path, current, updated, selected, part, operation, revision):
    """Caller owns the history lock. Only a replacement needs a new checkpoint."""
    if selected is not None:
        stage = _staging(path)
        _checkpoint(stage, path, selected, part, revision)
        updated["checkpoint"] = (stage / "checkpoint.json").relative_to(path.parent).as_posix()
        _sync_saved_files(stage)
    load_manifest(path, updated)
    action = {"operation": operation, "part": part, "created_at": datetime.now(timezone.utc).isoformat()}
    backup = _snapshot(path.parent, current, action, revision)
    updated["history"] = {**action, "id": uuid4().hex, "backup": backup}
    write_json_object(path, updated)


def start(data, directory, source=None, count=0, retained=()):
    """Create a fresh run, optionally copying just the compatible prefix of an edited plan."""
    root = Path(create_run_directory(VideoStorage("persistent", str(directory))))
    path = root / "run.json"
    try:
        if count:
            storage = VideoStorage("persistent", run_directory=str(root))
            prefix = _prefix(source, count, storage, data)
            if h3_anti_drift.enabled(data.plan):
                h3_anti_drift.copy_prefix(source, prefix, count)
        save_checkpoint(root, data)
    except BaseException:
        # This folder was allocated above. A copied prefix still belongs to the source run.
        shutil.rmtree(root, ignore_errors=True)
        raise
    if count:
        existing = read_json_object(path)
        ranges = plan_ranges(data.plan)[2]
        existing.update(checkpoint="checkpoint.json", total_parts=len(ranges), total_frames=sum(n for _, n in ranges),
                        status="complete" if count == len(ranges) else "partial")
        write_json_object(path, existing)
        library, saved = _library(path, data, existing)
        copied = {}
        for group, entry in zip(retained, existing["chunks"]):
            picked = next((t for t in group if t["picked"]), None)
            if picked:
                # Translate only takes copied into the branch. A different
                # predecessor stays unavailable, so its join still needs review.
                new = saved["records"][_id(entry)]
                new["previous"] = copied.get(picked.get("previous"), "")
                if "motion_takes" in picked:
                    new["motion_takes"] = [copied.get(key, "") for key in picked["motion_takes"]]
                copied[picked["id"]] = new["id"]
                for key in ("settings", "loader", "family", "shots", "override"):
                    if key in picked:
                        new[key] = picked[key]
        write_json_object(library, saved)
    return path


def _take_settings(data, settings):
    if not is_ltx(data.plan):
        return settings
    from .ltx_render import BASE_SIGMAS, REFINE_SEED, REFINE_SIGMAS

    native = data.plan["settings"]
    steps = len(BASE_SIGMAS) - 1
    record = {**settings, **native, "sampler_name": "euler_ancestral", "steps": steps,
              "cfg": 1., "scheduler": "manual", "sigmas": list(BASE_SIGMAS)}
    if native["upscaler"]:
        record.update(steps=steps + len(REFINE_SIGMAS) - 1, refine_seed=REFINE_SEED,
                      refine_sigmas=list(REFINE_SIGMAS))
    return record


def render_part(path, revision, data, index, previous, resources, settings, seed, batch, drafts, grouped):
    from .studio_render import append_part

    if revision:
        checked(path, revision)
    root = _staging(path) if revision else path.parent
    try:
        if revision:
            _checkpoint(root, path, data, index + 1, revision)
        storage = VideoStorage("persistent", run_directory=str(root),
                               opening_reference=_opening_reference(data) if not index else None)
        prefix = _prefix(previous, index, storage, data, share=True) if index else None
        source = append_part(data, index, prefix, resources, settings, seed, storage)
        staged = Path(verify_part(data, [source], index + 1, storage))
        value = read_json_object(staged)
    except BaseException:
        # A staged take is private until it enters the catalog below.
        if revision:
            shutil.rmtree(root, ignore_errors=True)
        raise
    # A subsequent clip inherits paths relative to the root, including staged predecessors.
    if value["kind"] == "clips":
        source._rvtools_run_entries = tuple(value["chunks"])
    entry = value["chunks"][index]
    record = {"id": _id(entry), "part": index + 1, "entry": entry, "seed": str(seed),
              "settings": _take_settings(data, settings), "prompt": prompts(data)[index], "loader": data.video_loader or {},
              "previous": _id(value["chunks"][index - 1]) if index else "", "batch": batch,
              "shots": drafts, "family": model_path(data.plan)}
    remaining = 0
    if h3_anti_drift.enabled(data.plan):
        first = h3_anti_drift.anchor_index(data.plan, index)
        if first == index and h3_anti_drift.history_frames(data.plan, index):
            first -= 1  # A shorter ordinary guide depends only on the preceding take.
        record["motion_takes"] = [_id(chunk) for chunk in value["chunks"][first:index]]
    elif is_guided(data.plan) and data.plan["family"] == H3_VIDEO:
        remaining = continuation_frames(data.plan["clips"][index])
    elif index and record["family"] == "WAN InfiniteTalk" and data.plan.get("overlap_in_warmup"):
        remaining = data.plan["tasks"][index - 1]["history_frames"]
        if not remaining:
            record["motion_takes"] = []  # A fresh shot has no dependency on the outgoing take.
    if remaining:
        # A visual guide or InfiniteTalk overlap can span several short parts.
        first = index
        while remaining > 0 and first:
            first -= 1
            remaining -= value["chunks"][first]["count"]
        if first < index - 1:
            record["motion_takes"] = [_id(chunk) for chunk in value["chunks"][first:index]]
    record["override"] = record["prompt"] != grouped[index]
    parts = metadata(data.plan).get("creator", {}).get("parts", ())
    if index + 1 < len(parts) and parts[index]["shots"] == parts[index + 1]["shots"]:
        # A continuation omits opening-only instructions and part overrides.
        record["continuation"] = grouped[index + 1]
    with locked_path(path.parent / ".history-transaction"):
        if revision:
            checked(path, revision)
        current = read_json_object(path)
        # A legacy run has no catalog yet. It needs its original prompts before adding a replacement.
        original = load_checkpoint(str(path)) if revision and not (path.parent / "studio_takes.json").exists() else data
        library, saved = _library(path, original, current)
        saved["records"][record["id"]] = record
        if revision:
            _sync_saved_files(root)
        write_json_object(library, saved)
        if index == len(current["chunks"]):
            # Appending is auto-picked. A replacement always remains a candidate.
            candidate = {**current, "chunks": current["chunks"] + [entry], "checkpoint": value["checkpoint"],
                         "frame_count": value["frame_count"], "status": value["status"]}
            load_manifest(path, candidate)
            write_json_object(path, candidate)
        revision = run_revision(path)
    return source, revision, record


def draft_shots(data, index, state):
    creator = metadata(data.plan).get("creator", {})
    parts = creator.get("parts") or state["parts"]
    ids = set(parts[index]["shots"])
    return [{"id": shot["id"], "prompt": shot["prompt"]} for shot in state["shots"] if shot["id"] in ids]
