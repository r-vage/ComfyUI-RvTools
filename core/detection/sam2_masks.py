"""Local SAM 2 box refinement for Smart Detection. No model or image cache."""

import re
from contextlib import contextmanager
from functools import partial
from pathlib import Path

import numpy as np
import torch

from .detection_matting import local_model
from ..llm.text_encoders import file_signature

DEFAULT = "sam2.1_hiera_base_plus-fp16.safetensors"
_HIERA = re.compile(
    r"sam2(?:\.0|\.1)?_hiera_(tiny|small|base_plus|large|t|s|b\+|l)(?:[-_](?:bf16|fp16|fp32))?\.(?:safetensors|pt|pth)",
    re.IGNORECASE,
)


def _roots():
    import folder_paths

    roots = [Path(folder_paths.models_dir) / "sam2"] if getattr(folder_paths, "models_dir", None) else []
    if "sam2" in getattr(folder_paths, "folder_names_and_paths", {}):
        roots.extend(map(Path, folder_paths.get_folder_paths("sam2")))
    return tuple(dict.fromkeys(root.resolve() for root in roots))


def checkpoints():
    # Allow subfolders but never use a workflow-supplied path or YAML file.
    names = set()
    for root in _roots():
        for path in root.rglob("*"):
            if not _HIERA.fullmatch(path.name) or not path.is_file():
                continue
            resolved = path.resolve()
            if resolved.is_relative_to(root) and resolved.suffix.lower() == path.suffix.lower():
                names.add(path.relative_to(root).as_posix())
    return sorted(names, key=lambda n: (n != DEFAULT, n.casefold()))


def resolve(name):
    if (
        not isinstance(name, str)
        or len(name) > 1024
        or any(c in name for c in "\\:\0")
        or any(part in {"", ".", ".."} for part in name.split("/"))
        or not _HIERA.fullmatch(Path(name).name)
    ):
        raise ValueError("Choose a local SAM2 Hiera checkpoint from models/sam2.")
    for root in _roots():
        path = (root / name).resolve()
        if path.is_relative_to(root) and path.is_file() and path.suffix.lower() == Path(name).suffix.lower():
            return path
    raise FileNotFoundError(f"SAM2 checkpoint {name!r} is unavailable. Choose a file in models/sam2.")


def signature(name):
    try:
        return file_signature(resolve(name))
    except FileNotFoundError:
        # Empty detections do not need a model. Re-evaluate when it appears.
        return ("missing", name)


def _config(name):
    filename = Path(name).name.lower()
    size = _HIERA.fullmatch(filename)[1]
    code = {"tiny": "t", "small": "s", "base_plus": "b+", "large": "l"}.get(size, size)
    version = "sam2.1" if filename.startswith("sam2.1_") else "sam2"
    return f"configs/{version}/{version}_hiera_{code}.yaml"


def _load(name):
    path = resolve(name)
    try:
        import sam2
        from hydra.utils import instantiate
        from omegaconf import OmegaConf
        from sam2.sam2_image_predictor import SAM2ImagePredictor
    except ImportError as exc:
        raise RuntimeError(
            "SAM2 segmentation requires Meta SAM 2. Install requirements.txt in the ComfyUI environment."
        ) from exc
    # Use only the installed package's architecture, without global Hydra changes.
    config = OmegaConf.load(Path(sam2.__file__).parent / _config(name))
    model = instantiate(config.model, _recursive_=True)
    if path.suffix.lower() == ".safetensors":
        from safetensors.torch import load_file

        weights = load_file(str(path), device="cpu")
    else:
        weights = torch.load(path, map_location="cpu", weights_only=True)
        if isinstance(weights, dict) and "model" in weights:
            weights = weights["model"]
    model.load_state_dict(weights, strict=True)
    return model.eval(), SAM2ImagePredictor


def _predict(predictor, box, center):
    coords = np.asarray(box, dtype=np.float32)
    points = {}
    if center:
        points = {
            "point_coords": coords.reshape(2, 2).mean(axis=0, keepdims=True),
            "point_labels": np.ones(1, dtype=np.int32),
        }
    masks, scores, _ = predictor.predict(box=coords, multimask_output=True, **points)
    return masks[np.argmax(scores)]


def _masks(predictor, frame, boxes, center):
    import comfy.model_management as mm

    pixels = frame[0, ..., :3].detach().cpu().clamp(0, 1).mul(255).byte().numpy()
    try:
        predictor.set_image(pixels)
        for box in boxes:
            mm.throw_exception_if_processing_interrupted()
            yield _predict(predictor, box, center)
    finally:
        predictor.reset_predictor()


@contextmanager
def predictor(name, device):
    with local_model(lambda: _load(name), device) as (model, factory, _):
        yield partial(_masks, factory(model))
