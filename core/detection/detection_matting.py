"""Local, per-execution mask models and edge refinement for Smart Detection."""

from contextlib import contextmanager, nullcontext
from pathlib import Path
from threading import Lock

import numpy as np
import torch

from ..llm.device import resolve_requested_device
from ..llm.text_encoders import file_signature

_LOCK = Lock()
_VIT_FILES = ("model.safetensors", "config.json", "preprocessor_config.json")


@contextmanager
def model_session(device):
    """Run one segmentation or matting model at a time."""
    import comfy.model_management as mm

    target = resolve_requested_device(device)
    with _LOCK, torch.inference_mode():
        mm.throw_exception_if_processing_interrupted()
        yield target


@contextmanager
def local_model(load, device):
    """Keep SAM2 and matting in separate passes with no resident model cache."""
    import comfy.model_management as mm

    with model_session(device) as target:
        model, helper = load()
        try:
            if target.type != "cpu":
                weight_bytes = sum(p.numel() * p.element_size() for p in model.parameters())
                mm.free_memory(weight_bytes + 512 * 1024**2, target)
            model.to(device=target, dtype=torch.float32)
            with torch.autocast("cuda", dtype=torch.float16) if target.type == "cuda" else nullcontext():
                yield model, helper, target
        finally:
            model.to("cpu")


def _vit_directory():
    import folder_paths

    for folder in ("vitmatte", "vitmatte-base-composition-1k"):
        directory = Path(folder_paths.models_dir) / folder
        if all((directory / fn).is_file() for fn in _VIT_FILES):
            return directory
    raise FileNotFoundError(
        "ViTMatte requires model.safetensors, config.json and preprocessor_config.json "
        "in models/vitmatte or models/vitmatte-base-composition-1k."
    )


def vit_signature():
    try:
        folder = _vit_directory()
        return tuple(file_signature(folder / name) for name in _VIT_FILES)
    except FileNotFoundError:
        return ("missing", "ViTMatte")


def _load_vit():
    from transformers import VitMatteForImageMatting, VitMatteImageProcessor

    directory = str(_vit_directory())
    processor = VitMatteImageProcessor.from_pretrained(directory, local_files_only=True)
    model = VitMatteForImageMatting.from_pretrained(directory, local_files_only=True, use_safetensors=True)
    return model.eval(), processor


def _trimap(mask, options):
    import cv2

    foreground = envelope = (mask > 0.5).astype(np.uint8)
    if size := options["detail_erode"]:
        foreground = cv2.erode(foreground, np.ones((size, size), np.uint8), iterations=5)
    if size := options["detail_dilate"]:
        envelope = cv2.dilate(envelope, np.ones((size, size), np.uint8), iterations=5)
    trimap = np.full(mask.shape, 128, np.uint8)
    trimap[envelope == 0] = 0
    trimap[foreground > 0] = 255
    return trimap


def _guided(image, mask, radius):
    import cv2

    guide = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)

    def mean(value):
        return cv2.boxFilter(value, -1, (2 * radius + 1,) * 2)

    gray, alpha = mean(guide), mean(mask)
    slope = (mean(guide * mask) - gray * alpha) / (mean(guide * guide) - gray * gray + 0.01)
    return mean(slope) * guide + mean(alpha - slope * gray)


def _matte(image, mask, options, models):
    import cv2

    height, width = mask.shape
    scale = min(1.0, (options["max_megapixels"] * 1024**2 / mask.size) ** 0.5)
    size = max(1, round(width * scale)), max(1, round(height * scale))
    trimap = cv2.resize(_trimap(mask, options), size, interpolation=cv2.INTER_NEAREST)
    # Thin or tiny objects can lose their entire foreground under erosion.
    if not np.any(trimap == 255) or not np.any(trimap == 0) or not np.any(trimap == 128):
        return mask
    if options["detail_method"] == "PyMatting":
        try:
            from pymatting import estimate_alpha_cf
        except ImportError as exc:
            raise RuntimeError("Install PyMatting from requirements.txt to use this edge method.") from exc
        alpha = estimate_alpha_cf(cv2.resize(image, size).astype(np.float64), trimap.astype(np.float64) / 255)
    else:
        from PIL import Image

        model, processor, device = models()
        resized = Image.fromarray((image * 255).astype(np.uint8)).resize(size, Image.Resampling.BILINEAR)
        inputs = processor(images=resized, trimaps=Image.fromarray(trimap), return_tensors="pt")
        outputs = model(**{key: tensor.to(device) for key, tensor in inputs.items()})
        alpha = outputs.alphas[0, 0, : size[1], : size[0]].float().cpu().numpy()
    return cv2.resize(alpha.astype(np.float32), (width, height), interpolation=cv2.INTER_LINEAR)


def refine(image, mask, options, models):
    if options["detail_method"] == "Guided filter":
        radius = (options["detail_erode"] + options["detail_dilate"]) // 6 + 1
        alpha = _guided(image, mask, radius)
    else:
        alpha = _matte(image, mask, options, models)
    lo, hi = options["black_point"], options["white_point"]
    return np.clip((alpha - lo) / (hi - lo), 0, 1)


@contextmanager
def refiner(options, device):
    """Load ViTMatte on the first usable trimap only, once for the whole batch."""
    from contextlib import ExitStack

    models = None
    with ExitStack() as stack:

        def get_models():
            nonlocal models
            if models is None:
                models = stack.enter_context(local_model(_load_vit, device))
            return models

        yield lambda image, mask: refine(image, mask, options, get_models)
