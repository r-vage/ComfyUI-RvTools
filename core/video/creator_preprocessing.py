"""Foreground and motion derivatives of the original, trimmed Creator footage."""
from contextlib import ExitStack, closing
from functools import lru_cache
import hashlib
from itertools import islice
import json
from pathlib import Path
import tempfile
from threading import RLock

import folder_paths
import numpy as np
from PIL import Image
import torch

from ..image import birefnet_weights
from ..runtime.devices import DEVICE_OPTIONS
from ..runtime.logger import log
from . import prepared_media
from .guide_processors import process_native, process_video, processor_settings, processor_spec
from .video_loader import file_version
from .video_source_guidance import GUIDED_FPS, GUIDED_MODELS, MOTION_OUTLINES, SCAIL
from .video_stream import encode_processed_video, video_frame_source
from .video_timing import check_media_interrupt, media_progress

MASK = {"model": "General", "max_resolution": 2048, "mask_threshold": 0.0, "frames_per_batch": 1,
        "device": "default", "precision": "float32"}
DEFAULTS = {**MASK, "remove_background": False, "analyze_foreground": True, "prepare_guide": False,
            "motion_source": "Automatic", "processor": "Automatic", "processors": {}, "guide_batch": 8}
PREVIEWS = ("preview", "preview_video", "preview_foreground", "preview_guide", "preview_matched")


def preprocessing_spec():
    return {"defaults": DEFAULTS, "models": list(birefnet_weights.MODEL_REPOS), "devices": DEVICE_OPTIONS,
            "processors": processor_spec()}


def preprocessing_settings(raw):
    if not isinstance(raw, dict):
        raise ValueError("Invalid video preprocessing settings.")
    p = {key: raw.get(key, default) for key, default in DEFAULTS.items()}
    if (any(type(p[k]) is not bool for k in ("remove_background", "analyze_foreground", "prepare_guide"))
            or p["motion_source"] not in ("Automatic", "Original", "Foreground")
            or p["device"] not in DEVICE_OPTIONS or p["precision"] not in ("float32", "float16")
            or not isinstance(p["model"], str) or p["model"] not in birefnet_weights.MODEL_REPOS
            or not isinstance(p["processor"], str) or not isinstance(p["processors"], dict)
            or type(p["mask_threshold"]) not in (float, int) or not 0 <= p["mask_threshold"] <= 1):
        raise ValueError("Check the background and motion options in Video preprocessing.")
    for key, low, high in (("max_resolution", 0, 16384), ("frames_per_batch", 1, 64), ("guide_batch", 1, 64)):
        if type(p[key]) is not int or not low <= p[key] <= high:
            raise ValueError(f"{key} must be between {low} and {high}.")
    p["processors"] = dict(p["processors"])
    p["mask_threshold"] = float(p["mask_threshold"])
    return p


def working_fps(state):
    """Only Studio's RGB inputs have a project working copy."""
    plan = state.get("planning", {})
    family = plan.get("model")
    motion = plan.get("motion", {}).get(family, {})
    if "prepared" in state and motion.get("match_fps") and motion.get("guide") != "Prepared control video":
        return GUIDED_FPS.get(family)
    return None


def analysis_mask(state):
    p = state.get("preprocess", DEFAULTS)
    if p["remove_background"] and p["analyze_foreground"]:
        return _mask_recipe(state)
    return None


def _mask_recipe(state):
    slot = state.get("prepared", {}).get("foreground")
    if slot and not slot.get("key"):
        return {"file": slot["file"], "stamp": slot.get("stamp")}
    recipe = {k: state["preprocess"][k] for k in MASK}
    if fps := working_fps(state):
        recipe.update(fps=fps, joins=state.get("motion_joins", []))
    return recipe


def _uses_foreground(p):
    return p["motion_source"] == "Foreground" or (
        p["motion_source"] == "Automatic" and p["remove_background"])


def motion_upload(state, mode):
    """Find the input whose timestamps govern a prepared guide, including before preparation."""
    p = state.get("preprocess", {})
    if state.get("run") or not p.get("prepare_guide"):
        return None, False
    slots = state.get("prepared", {})
    guide = slots.get("guide")
    if guide and not guide.get("key") and not guide.get("missing"):
        return prepared_media.upload_timing(guide), True
    foreground = slots.get("foreground")
    if (mode != "Prepared control video" and _uses_foreground(p)
            and foreground and not foreground.get("key") and not foreground.get("missing")):
        return prepared_media.upload_timing(foreground), False
    return None, False


def alignment_targets(state):
    """Only inputs which affect the camera solve and its source intervals."""
    pictures = {m["id"]: m.get("resolved") for m in state["media"] if m["kind"] == "image"}
    return {"targets": [(s.get("image"), pictures.get(s.get("image")), float(s["duration"])) for s in state["shots"]],
            "fit": state.get("image_fit"), "canvas": state.get("scail_canvas"), "trim": state.get("tail_trim")}


def _guide_recipe(state, family, mode):
    p = state["preprocess"]
    processor = "Automatic" if family == SCAIL or mode == "Reference footage" else p["processor"]
    recipe = {"family": family, "mode": mode, "processor": processor, "options": p["processors"].get(processor, {}),
              "batch": p["guide_batch"], "foreground": _mask_recipe(state) if _uses_foreground(p) else None}
    if family == SCAIL and mode == "Pose":
        pose = state["planning"]["motion"][family].get("scail_pose", "NLF only")
        if pose != "NLF only":
            recipe["scail_pose"] = pose
        if pose == "Align to reference":
            recipe.update(alignment_targets(state))
    if processor == "Automatic" and mode in ("Canny edges", MOTION_OUTLINES):
        from .video_guided_conditioning import AUTOMATIC_CANNY

        recipe["thresholds"] = AUTOMATIC_CANNY
    if state["planning"]["motion"].get(family, {}).get("match_fps"):
        recipe["motion_fps"] = GUIDED_FPS[family]
        if state.get("motion_joins"):
            recipe["joins"] = state["motion_joins"]
    return recipe


def prepared_key(state, role, slot):
    planning = state["planning"]
    family = planning["model"]
    if role in prepared_media.RATE_SLOTS:
        kind, fps = prepared_media.RATE_SLOTS[role]
        recipe = {"rgb": kind, "fps": fps, "joins": state.get("motion_joins", [])}
        if kind == "foreground":
            recipe["mask"] = _mask_recipe(state)
        if kind == "reference":
            guide = state["prepared"].get("guide", {})
            recipe["reference"] = [guide.get("file"), guide.get("stamp")]
    elif role == "foreground":
        recipe = _mask_recipe(state)
    else:
        mode = planning["motion"].get(family, {}).get("guide")
        recipe = _guide_recipe(state, family, slot.get("mode") if mode == "Automatic" else mode)
    return prepared_media.key(state, recipe)


def refresh_prepared(state, warnings):
    prepared_media.refresh(state, warnings)
    if state.get("run"):
        return
    for role, slot in list(state["prepared"].items()):
        if slot.get("key") and slot["key"] != prepared_key(state, role, slot):
            del state["prepared"][role]


class _Derivatives:
    """Keep only one foreground and one guide per recent source. No media in the workflow."""
    def __init__(self):
        self.lock = RLock()
        self.foreground = self.guide = self.samples = None
        self.mask_key = self.guide_key = None

    @staticmethod
    def valid(video):
        return video is not None and Path(video.get_stream_source()).is_file()

    def mask_source(self, p):
        if not p["remove_background"]:
            raise ValueError("Enable Remove background to use foreground video.")
        path = birefnet_weights.resolve_checkpoint(p["model"])
        key = (str(path), file_version(path), tuple(p[k] for k in MASK))
        if key != self.mask_key:
            self.foreground = self.samples = None
            if self.guide_key and self.guide_key[-1] is not None:
                self.guide = self.guide_key = None
            self.mask_key = key
        return path

    @torch.inference_mode()
    def masked(self, frames, source, p, path, *, save_samples):
        from ..image.birefnet_model import inference_dimensions, load_model, remove_background_batch

        size = inference_dimensions(source.width, source.height, p["max_resolution"])
        batch = min(p["frames_per_batch"], len(source.timing))
        if save_samples and (not self.samples or not Path(self.samples.name).is_dir()):
            self.samples = tempfile.TemporaryDirectory(prefix="rvtools-subject-", dir=folder_paths.get_temp_directory())
        network = None
        with ExitStack() as stack:
            while chunk := list(islice(frames, batch)):
                check_media_interrupt()
                found, missing = {}, {}
                for index, frame in chunk:
                    file = self.samples and Path(self.samples.name) / f"{index}.png"
                    if file and file.is_file():
                        with Image.open(file) as cached:
                            found[index] = torch.from_numpy(np.array(cached)).float().div_(255)
                    else:
                        missing[index] = frame
                if missing:
                    if network is None:
                        network = stack.enter_context(load_model(path, p["device"], p["precision"], *size, batch))
                    results = remove_background_batch(
                        missing.values(), network, np.zeros(3, dtype=np.float32), (90, 6), p["mask_threshold"],
                        inference_size=size, return_original_resolution=True)
                    for index, (rgb, _) in zip(missing, results, strict=True):
                        pixels = (rgb * 255).round_().clamp_(0, 255).byte()
                        if save_samples:
                            file = Path(self.samples.name) / f"{index}.png"
                            partial = file.with_suffix(".part")
                            Image.fromarray(pixels.numpy()).save(partial, format="PNG", compress_level=1)
                            partial.replace(file)
                        found[index] = pixels.float().div_(255)
                for index, _ in chunk:
                    yield index, found.pop(index)
                del chunk, missing

    def complete(self, video, p, path):
        if not self.valid(self.foreground):
            source = video_frame_source(video, preserve_audio_format=True)
            log.info("Video", f"Removing reference background from {len(source.timing)} frames")

            def pixels():
                total = len(source.timing)
                stage = "Removing reference background"
                progress = media_progress(total, stage=stage)
                prepared_media.progress(stage, 0, total)
                with ExitStack() as stack:
                    frames = iter(source.frames())
                    if close := getattr(frames, "close", None):
                        stack.callback(close)
                    results = self.masked(enumerate(frames), source, p, path, save_samples=False)
                    with closing(results):
                        for index, rgb in results:
                            yield rgb
                            if progress:
                                progress.update_absolute(index + 1)
                            prepared_media.progress(stage, index + 1, total)

            self.foreground = encode_processed_video(video, source, pixels(), "RvToolsForeground_")
            self.samples = None
        return self.foreground


@lru_cache(maxsize=2)
def _cached(temp, source):
    return _Derivatives()


def _media(state, video):
    if video is None:
        raise ValueError("Add a reference video before preparing footage.")
    rows = [m for m in state["media"] if m["kind"] == "video" and not m.get("missing")]
    if not rows or any(not m.get("resolved") for m in rows):
        return _Derivatives()
    inputs = [rows, state.get("motion_joins"), working_fps(state)]
    key = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).digest()
    return _cached(folder_paths.get_temp_directory(), key)


def analysis_source(state, video, sample):
    """Do the expensive work only after the writer has selected unlocked shots."""
    if not analysis_mask(state):
        return sample(matched_video(state, video), None)
    p = state["preprocess"]
    stored = stored_foreground(state, video)
    if stored is not None:
        return sample(matched_video(state, stored, "foreground"), None)
    video = matched_video(state, video)
    media = _media(state, video)
    with media.lock:
        path = media.mask_source(p)
        planning = state.get("planning", {})
        model = planning.get("model")
        needs_full = (model in GUIDED_MODELS and p["prepare_guide"] and _uses_foreground(p)
                      and not state.get("run") and not state.get("prepared", {}).get("guide")
                      and planning["motion"][model]["guide"] != "Prepared control video")
        if needs_full or media.valid(media.foreground):
            return sample(_complete_foreground(state, media, video, path), None)
        return sample(video, lambda frames, source: media.masked(frames, source, p, path, save_samples=True))


def stored_foreground(state, video):
    if not state.get("prepared", {}).get("foreground"):
        return None
    return prepared_media.read(state, "foreground", video, prepared_media.key(state, _mask_recipe(state)))


def _complete_foreground(state, media, video, path):
    result = media.complete(video, state["preprocess"], path)
    if "prepared" in state:
        prepared_media.store(state, "foreground", result, prepared_media.key(state, _mask_recipe(state)),
                             "BiRefNet " + state["preprocess"]["model"])
    return result


def foreground_video(state, video):
    p = state.get("preprocess", DEFAULTS)
    stored = stored_foreground(state, video)
    if stored is not None:
        return stored
    video = matched_video(state, video)
    media = _media(state, video)
    with media.lock:
        return _complete_foreground(state, media, video, media.mask_source(p))


def matched_video(state, video, kind="footage"):
    """Match only RGB inputs, never a saved render, pose skeleton or edge map."""
    fps = working_fps(state)
    if video is None or not fps:
        return video
    if state.get("run") and any(m.get("binding") == "saved-motion" for m in state["media"]):
        return video
    if kind == "footage" and (standalone := prepared_media.standalone(state)):
        plan = state["planning"]
        if standalone == "guide" and plan["motion"][plan["model"]]["guide"] != "Reference footage":
            return video
        kind = "reference" if standalone == "guide" else "foreground"
    role = f"{kind}_{fps}"
    return prepared_media.rate_copy(state, role, video, prepared_key(state, role, None))


def motion_video(state, video, family, mode, *, pictures=None):
    p = state.get("preprocess", DEFAULTS)
    if family not in GUIDED_MODELS or not p["prepare_guide"]:
        raise ValueError("Select a guided render family and enable Prepare motion guide.")
    recipe = _guide_recipe(state, family, mode)
    signature = prepared_media.key(state, recipe)
    stored = prepared_media.read(state, "guide", video, signature, mode)
    if stored is not None:
        if mode == "Reference footage":
            stored = matched_video(state, stored, "reference")
        return stored, state["prepared"]["guide"].get("label") or f"Supplied · {mode}"
    media = _media(state, video)
    if mode == "Prepared control video":
        return video, "Prepared control video"
    name = recipe["processor"]
    settings = None if name == "Automatic" else processor_settings(name, p["processors"].get(name, {}))
    with media.lock:
        foreground = _uses_foreground(p)
        if foreground:
            source = matched_video(state, foreground_video(state, video), "foreground")
        else:
            source = matched_video(state, video)
        if mode == "Reference footage":
            return source, "Foreground footage" if foreground else "Reference footage"
        fps = recipe.get("motion_fps")
        key = (signature, settings, recipe["foreground"])
        if key != media.guide_key or not media.valid(media.guide):
            check_media_interrupt()
            log.info("Video", f"Preparing {mode} with {name}")
            options = {}
            if fps:
                options["motion_fps"] = fps
            if settings:
                guide = process_video(source, settings, p["guide_batch"], **options)
            else:
                if recipe.get("scail_pose"):
                    from .scail_pose import PoseRenderer

                    options["pose_renderer"] = PoseRenderer(state, pictures, recipe["scail_pose"])
                guide = process_native(source, mode, family, p["guide_batch"], **options)
            media.guide, media.guide_key = guide, key
        label = getattr(media.guide, "rvtools_preprocessor", mode)
        label = f"{label} · {'foreground' if foreground else 'original'}"
        prepared_media.store(state, "guide", media.guide, signature, label, mode)
        return media.guide, label
