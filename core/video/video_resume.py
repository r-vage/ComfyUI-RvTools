# Resume at a completed part boundary without mutating the original saved run.
import os
import shutil
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import uuid4

from . import studio_clips
from .frame_timeline import FrameChunk, FrameTimeline
from ..image.image_helpers import unwrap_value
from .minimax_h3_clips import H3ClipPlan
from .minimax_h3_segment_plan import validate_segment_plan
from .video_run import (
    StoredDirectory,
    VideoStorage,
    create_run_directory,
    load_video_run,
    memory_source,
    save_frame_run,
    save_run,
)
from .video_source_guidance import GUIDED_FPS, H3_VIDEO, guided_render_length, is_guided


@dataclass(frozen=True)
class PartReplacement:
    source: object
    part: int
    completed: int
    target: str | None = None
    revision: str | None = None


def part_seed(seed, index, increment=True):
    if type(seed) is not int or not 0 <= seed < 2**64:
        raise ValueError("Seed must be an unsigned 64-bit integer.")
    if type(index) is not int or index < 0:
        raise ValueError("Part index must be a nonnegative integer.")
    return (seed + index if increment else seed) % 2**64


def run_index(index, start_index):
    if any(type(value) is not int or value < 0 for value in (index, start_index)):
        raise ValueError("Loop index and start index must be nonnegative integers.")
    return start_index + index


def plan_ranges(plan):
    plan = unwrap_value(plan)
    if isinstance(plan, H3ClipPlan):
        ranges = [(clip.start, clip.keep) for clip in plan.clips]
        kind, fps = "clips", 24
    elif studio_clips.is_studio_clip(plan):
        ranges = studio_clips.ranges(plan)
        kind, fps = "clips", plan["fps"]
    elif is_guided(plan):
        family = plan.get("family")
        fps = GUIDED_FPS.get(family)
        if fps != plan.get("fps") or not fps:
            raise ValueError("Invalid source-guided model clock.")
        limit = 362 if family == H3_VIDEO else 60 * fps
        ranges = []
        for part in plan["clips"]:
            start, keep = part["start"], part["keep"]
            crop = part.get("crop_start", 0)
            preroll = part.get("source_preroll", 0)
            if (type(start) is not int or start < 0 or type(crop) is not int or crop < 0 or (crop and family != H3_VIDEO)
                    or type(preroll) is not int or not 0 <= preroll <= min(crop, start)
                    or type(keep) is not int or not 1 <= keep <= limit - crop or type(part["render"]) is not int
                    or part["render"] != guided_render_length(family, crop + keep)):
                raise ValueError("Invalid retained or padded frame count in a source-guided part.")
            ranges.append((start, keep))
        kind = "clips"
    elif isinstance(plan, dict) and plan.get("kind") == "WAN_LIPSYNC_PLAN":
        from .wan_timeline import wan_parts

        if plan["fps"] != 25:
            raise ValueError("InfiniteTalk saved runs require 25 FPS.")
        ranges = [(task["start_frame"], task["keep_frames"]) for task in wan_parts(plan)]
        kind, fps = "frames", 25
    else:
        plan, tasks = validate_segment_plan(plan)
        ranges = [(task["output_start_frame"], task["keep_frames"]) for task in tasks]
        kind, fps = "frames", plan["fps"]
    cursor = 0
    for start, count in ranges:
        if start != cursor or type(count) is not int or count < 1:
            raise ValueError("Render plan must contain contiguous, nonempty parts.")
        cursor += count
    if not ranges:
        raise ValueError("Render plan contains no parts.")
    return kind, fps, ranges


def _copy_media(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.samefile(source):
        return
    staging = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        try:
            os.link(source, staging)
        except OSError:
            shutil.copy2(source, staging)
        staging.replace(target)
    finally:
        staging.unlink(missing_ok=True)


def _prefix(source, count, storage, revised=None, *, share=False):
    from comfy_api.latest import InputImpl

    from .video_clip_append import GeneratedClipVideo, MemoryClipVideo

    if not count:
        return None
    if isinstance(source, FrameTimeline):
        prefix = replace(source, chunks=source.chunks[:count])
        if storage.mode == "memory":
            return prefix if prefix.storage == "memory" else memory_source(prefix)
        if storage.mode == "temporary":
            # Borrow immutable saved chunks. New chunks use temporary ownership.
            return replace(prefix, storage="temporary", run_directory=None)
    elif isinstance(source, MemoryClipVideo):
        if storage.mode != "memory":
            raise ValueError("Load the saved run in Disk mode before resuming to disk.")
        return MemoryClipVideo(source.chunks[:count], source.fps, source.soundtrack if revised is None else revised.audio)
    else:
        audio = source.complete_audio if revised is None else revised.audio
        prefix = InputImpl.VideoFromList(source.videos[:count], complete_audio=audio)
        if storage.mode == "memory":
            return memory_source(prefix)
        if storage.mode == "temporary":
            return prefix

    root = Path(create_run_directory(storage))
    try:
        if share:
            # Only writes go into the take. History reads use the original
            # immutable chunks, even on filesystems without hard links.
            if isinstance(source, FrameTimeline):
                return replace(prefix, run_directory=str(root))
            prefix._rvtools_run_directory = str(root)
            prefix._rvtools_run_entries = source._rvtools_run_entries[:count]
            return prefix
        if isinstance(source, FrameTimeline):
            chunks = []
            for index, chunk in enumerate(source.chunks[:count]):
                path = root / f"retained_{index:05d}" / "frames.npy"
                _copy_media(chunk.path, path)
                chunks.append(FrameChunk(StoredDirectory(str(path.parent)), chunk.start, chunk.count, chunk.seed))
            result = replace(source, chunks=tuple(chunks), storage="persistent", run_directory=str(root))
            audio = revised.audio if revised is not None else (
                load_video_run(source.run_directory)[1] if source.run_directory else None)
            save_frame_run(result, audio)
        else:
            entries = []
            videos = []
            for index, entry in enumerate(source._rvtools_run_entries[:count]):
                original = Path(source.videos[index].get_stream_source())
                file = f"retained_{index:05d}{original.suffix}"
                _copy_media(original, root / file)
                entries.append({**entry, "file": file})
                videos.append(GeneratedClipVideo(str(root / file)))
            width, height = source.get_dimensions()
            save_run(root, kind="clips", fps=float(source.get_frame_rate()), width=width, height=height,
                     entries=entries, audio=audio)
            result = InputImpl.VideoFromList(videos, complete_audio=audio)
            result._rvtools_run_directory = str(root)
            result._rvtools_run_entries = tuple(entries)
        return result
    except BaseException:
        shutil.rmtree(root)
        raise


def prepare_resume(plan, resume=False, restart_part=0, previous=None, storage=None, width=0, height=0,
                   allow_complete=False, keep_following=False, revised=None, copy_complete=False):
    from .video_clip_append import MemoryClipVideo

    kind, fps, ranges = plan_ranges(plan)
    if not resume:
        return None, 0, len(ranges), f"New run: {len(ranges)} parts."
    if previous is None:
        raise ValueError("Resume requires a source from Load Video Run. Select the run to continue.")
    if type(restart_part) is not int or restart_part < 0:
        raise ValueError("Restart part must be 0 (continue) or a one-based part number.")
    if isinstance(previous, FrameTimeline):
        source_kind, source_fps = "frames", previous.fps
        dimensions = (previous.width, previous.height)
        counts = [chunk.count for chunk in previous.chunks]
    elif isinstance(previous, MemoryClipVideo):
        source_kind, source_fps = "clips", previous.fps
        dimensions = previous.get_dimensions()
        counts = [len(images) for images, _ in previous.chunks]
    elif getattr(previous, "_rvtools_run_entries", None):
        source_kind, source_fps = "clips", float(previous.get_frame_rate())
        dimensions = previous.get_dimensions()
        counts = [entry["count"] for entry in previous._rvtools_run_entries]
    else:
        raise ValueError("Resume requires saved part boundaries; a finished MP4 alone cannot supply them.")
    if source_kind != kind or source_fps != fps:
        raise ValueError("Saved run mode/FPS differs from the current render plan. Restore the original mode and timings.")
    if (width and width != dimensions[0]) or (height and height != dimensions[1]):
        raise ValueError("Saved run dimensions differ from the current canvas. Restore its width and height before resuming.")
    start = len(counts) if restart_part == 0 else restart_part - 1
    if keep_following and (restart_part == 0 or start >= len(counts)):
        raise ValueError("Update selected run requires Restart part to select an already saved part, starting at 1.")
    if start > len(counts) or start > len(ranges):
        raise ValueError("Restart part is beyond the completed parts or the current plan.")
    checked = len(counts) if keep_following else start
    if counts[:checked] != [count for _, count in ranges[:checked]]:
        raise ValueError("Saved part boundaries differ from the current plan. Restore the original cut timings before resuming.")
    if start == len(ranges):
        if allow_complete:
            if copy_complete:
                prefix = _prefix(previous, start, storage or VideoStorage(), revised)
                return prefix, start, 0, "Keep all completed parts and apply the revised soundtrack or transitions."
            return previous, start, 0, "Saved run is complete; no parts require generation."
        raise ValueError("This run is already complete. Use Load saved run, or choose a restart part to regenerate.")
    prefix = _prefix(previous, start, storage or VideoStorage(), revised, share=keep_following)
    report = (f"Keep {start} completed parts ({sum(counts[:start])} frames). "
              f"Generate parts {start + 1}–{len(ranges)}. "
              "The original run is unchanged.")
    if keep_following:
        report = (f"Replace part {restart_part} only; keep {start} earlier and "
                  f"{len(counts) - restart_part} later saved parts. The original run is unchanged.")
        if kind == "frames" and restart_part < len(counts) and (
            plan.get("kind") == "WAN_LIPSYNC_PLAN" or plan["tasks"][restart_part]["has_continuity"]
        ):
            report += " The following part used the old part's generated frames; review that join."
    return prefix, start, len(ranges) - start, report


def attach_saved_ending(source, replacement, storage, audio=None):
    from comfy_api.latest import InputImpl

    from .video_clip_append import MemoryClipVideo

    original, part = replacement.source, replacement.part
    if part == replacement.completed:
        return source
    if isinstance(source, FrameTimeline):
        tail = original.chunks[part:]
        if storage.mode != "persistent":
            if storage.mode == "memory" and original.storage != "memory":
                tail = memory_source(replace(original, chunks=tail)).chunks
            return replace(source, chunks=source.chunks + tail)
        result = replace(source, chunks=source.chunks + tail)
        save_frame_run(result, audio)
        return result
    if isinstance(source, MemoryClipVideo):
        tail = (original.chunks[part:] if isinstance(original, MemoryClipVideo) else memory_source(
            InputImpl.VideoFromList(original.videos[part:], complete_audio=source.soundtrack)).chunks)
        return MemoryClipVideo(source.chunks + tail, source.fps, source.soundtrack)

    result = InputImpl.VideoFromList([*source.videos, *original.videos[part:]], complete_audio=source.complete_audio)
    if storage.mode == "persistent":
        result._rvtools_run_directory = source._rvtools_run_directory
        result._rvtools_run_entries = source._rvtools_run_entries + original._rvtools_run_entries[part:]
        width, height = result.get_dimensions()
        save_run(result._rvtools_run_directory, kind="clips", fps=float(result.get_frame_rate()),
                 width=width, height=height, entries=result._rvtools_run_entries, audio=source.complete_audio)
    return result
