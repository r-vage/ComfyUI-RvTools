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
from .guide_processors import process_native, process_video, processor_settings, processor_spec
from .video_loader import file_version
from .video_source_guidance import GUIDED_MODELS, SCAIL
from .video_stream import encode_processed_video, video_frame_source
from .video_timing import check_media_interrupt, media_progress

MASK = {"model": "General", "max_resolution": 2048, "mask_threshold": 0.0, "frames_per_batch": 1,
        "device": "default", "precision": "float32"}
DEFAULTS = {**MASK, "remove_background": False, "analyze_foreground": True, "prepare_guide": False,
            "motion_source": "Automatic", "processor": "Automatic", "processors": {}, "guide_batch": 8}
PREVIEWS = ("preview", "preview_video", "preview_foreground", "preview_guide")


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
    return p


def analysis_mask(state):
    p = state.get("preprocess", DEFAULTS)
    if p["remove_background"] and p["analyze_foreground"]:
        return {k: p[k] for k in MASK}
    return None


def _uses_foreground(p):
    return p["motion_source"] == "Foreground" or (
        p["motion_source"] == "Automatic" and p["remove_background"])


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

            def pixels():
                progress = media_progress(len(source.timing), stage="Removing reference background")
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
    key = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).digest()
    return _cached(folder_paths.get_temp_directory(), key)


def analysis_source(state, video, sample):
    """Do the expensive work only after the writer has selected unlocked shots."""
    if not analysis_mask(state):
        return sample(video, None)
    p = state["preprocess"]
    media = _media(state, video)
    with media.lock:
        path = media.mask_source(p)
        if media.valid(media.foreground):
            return sample(media.foreground, None)
        planning = state.get("planning", {})
        model = planning.get("model")
        if (model in GUIDED_MODELS and p["prepare_guide"] and _uses_foreground(p)
                and not state.get("run") and planning["motion"][model]["guide"] != "Prepared control video"):
            return sample(media.complete(video, p, path), None)
        return sample(video, lambda frames, source: media.masked(frames, source, p, path, save_samples=True))


def foreground_video(state, video):
    p = state.get("preprocess", DEFAULTS)
    media = _media(state, video)
    with media.lock:
        return media.complete(video, p, media.mask_source(p))


def motion_video(state, video, family, mode):
    p = state.get("preprocess", DEFAULTS)
    if family not in GUIDED_MODELS or not p["prepare_guide"]:
        raise ValueError("Select a guided render family and enable Prepare motion guide.")
    media = _media(state, video)
    if mode == "Prepared control video":
        return video, "Prepared control video"
    name = p["processor"] if family != SCAIL and mode != "Reference footage" else "Automatic"
    settings = None if name == "Automatic" else processor_settings(name, p["processors"].get(name, {}))
    with media.lock:
        foreground = _uses_foreground(p)
        source = media.complete(video, p, media.mask_source(p)) if foreground else video
        if mode == "Reference footage":
            return source, "Foreground footage" if foreground else "Reference footage"
        key = (family, mode, settings, p["guide_batch"], media.mask_key if foreground else None)
        if key != media.guide_key or not media.valid(media.guide):
            check_media_interrupt()
            if settings:
                guide = process_video(source, settings, p["guide_batch"])
            else:
                guide = process_native(source, mode, family, p["guide_batch"])
            media.guide, media.guide_key = guide, key
        label = getattr(media.guide, "rvtools_preprocessor", mode)
        return media.guide, f"{label} · {'foreground' if foreground else 'original'}"
