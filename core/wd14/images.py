"""Pixel preprocessing shared by Smart LM and the standalone trainer."""

import numpy as np
from PIL import Image


def prepare_image(image: Image.Image, target_size: int) -> np.ndarray:
    """Fit on a white square and return contiguous float32 BGR pixels for ONNX."""
    if image.mode != "RGB":
        image = image.convert("RGB")
    ratio = target_size / max(image.size)
    size = tuple(max(1, int(side * ratio)) for side in image.size)
    resized = image.resize(size, Image.Resampling.LANCZOS)
    square = Image.new("RGB", (target_size, target_size), "white")
    square.paste(resized, tuple((target_size - side) // 2 for side in size))
    return np.ascontiguousarray(np.asarray(square)[:, :, ::-1], dtype=np.float32)[None]
