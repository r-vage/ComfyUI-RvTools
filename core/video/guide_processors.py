"""Adapt ComfyUI's installed image preprocessors to a timed VIDEO."""

from itertools import islice
import math

import torch
from comfy_api.latest import io
from comfy_extras.nodes_canny import Canny

from . import prepared_media
from .motion_timing import match_motion_rate
from .video_stream import encode_processed_video, video_frame_source
from .video_timing import check_media_interrupt


def processor_catalog():
    from nodes import NODE_CLASS_MAPPINGS

    catalog = {"Canny": Canny}
    aio = NODE_CLASS_MAPPINGS.get("AIO_Preprocessor")
    if aio is not None:
        schema = aio.INPUT_TYPES()
        names = {**schema.get("required", {}), **schema.get("optional", {})}["preprocessor"][0]
        for name in sorted(names):
            node = NODE_CLASS_MAPPINGS.get(name)
            if name != "none" and node is not None and "IMAGE" in node.RETURN_TYPES:
                catalog[name] = node
    return catalog


def processor_widgets(node):
    types = node.INPUT_TYPES()
    fields = {**types.get("required", {}), **types.get("optional", {})}
    widgets = []
    for name, spec in fields.items():
        if name == "image":
            continue
        kind = spec[0]
        options = spec[1] if len(spec) > 1 else {}
        if isinstance(kind, (list, tuple)) or kind == "COMBO":
            choices = list(kind) if isinstance(kind, (list, tuple)) else options.get("options", [])
            if choices:
                widgets.append(io.Combo.Input(name, options=choices, default=options.get("default", choices[0])))
                continue
        elif kind in ("INT", "FLOAT", "BOOLEAN", "STRING"):
            widget, keys = {
                "INT": (io.Int, ("min", "max", "step")),
                "FLOAT": (io.Float, ("min", "max", "step", "round")),
                "BOOLEAN": (io.Boolean, ("label_on", "label_off")),
                "STRING": (io.String, ("multiline",)),
            }[kind]
            widgets.append(widget.Input(name, **{k: options[k] for k in ("default", "tooltip", *keys) if k in options}))
            continue
        if name in types.get("required", {}):
            return None
    return widgets


@torch.inference_mode()
def _processed_frames(source, process, image_slot, settings, batch_size):
    frames = iter(source.frames())
    total = len(source.timing)
    prepared_media.progress("Preparing motion guide", 0, total)
    done = 0
    try:
        while chunk := list(islice(frames, batch_size)):
            check_media_interrupt()
            batch = torch.stack([torch.as_tensor(frame).reshape(source.height, source.width, 3) for frame in chunk])
            del chunk
            if batch.dtype == torch.uint8:
                batch = batch.float().div_(255)
            result = process(image=batch, **settings)
            if isinstance(result, dict):
                result = result["result"]
            if isinstance(result, io.NodeOutput):
                result = result.result
            images = result[image_slot]
            if (
                not isinstance(images, torch.Tensor)
                or images.ndim != 4
                or len(images) != len(batch)
                or images.shape[-1] != 3
            ):
                raise ValueError("The selected preprocessor must return one RGB image per input frame.")
            for frame in images.detach().cpu():
                yield frame
                done += 1
                prepared_media.progress("Preparing motion guide", done, total)
            del batch, images, result
    finally:
        if close := getattr(frames, "close", None):
            close()


def processor_spec():
    """Expose the same scalar settings as Video AIO. Skip processors with required sockets."""
    catalog = {}
    for name, node in processor_catalog().items():
        widgets = processor_widgets(node)
        if widgets is not None:
            catalog[name] = {w.id: {"type": w.io_type, **{
                k: value for k in ("default", "options", "min", "max", "step", "tooltip")
                if (value := getattr(w, k, None)) is not None}} for w in widgets}
    return catalog


def processor_settings(name, values):
    """Creator stores JSON, so validate against the installed processor before calling it."""
    node = processor_catalog().get(name)
    if node is None or (widgets := processor_widgets(node)) is None:
        raise ValueError(f"{name} is unavailable. Select an installed motion processor in Creator.")
    if not isinstance(values, dict) or values.keys() - {w.id for w in widgets}:
        raise ValueError(f"Check the saved settings for {name}.")
    settings = {"processor": name}
    for widget in widgets:
        kind = widget.io_type
        value = values.get(widget.id, widget.default)
        if kind == "COMBO":
            valid = value in widget.options
        elif kind in ("INT", "FLOAT"):
            valid = (type(value) in ((int,) if kind == "INT" else (int, float)) and math.isfinite(value)
                     and (widget.min is None or value >= widget.min) and (widget.max is None or value <= widget.max))
        else:
            valid = isinstance(value, bool if kind == "BOOLEAN" else str)
        if not valid:
            raise ValueError(f"Invalid {widget.id} for {name}. Check the motion processor settings.")
        settings[widget.id] = value
    return settings


def process_video(video, processor, frames_per_batch=8, *, motion_fps=None, joins=()):
    name = processor["processor"]
    if name == "none":
        return video
    node = processor_catalog().get(name)
    if node is None or (widgets := processor_widgets(node)) is None:
        raise ValueError(f"{name} is unavailable. Select an installed processor in Video AIO Preprocessor.")
    if not 1 <= frames_per_batch <= 64:
        raise ValueError("Frames per batch must be between 1 and 64.")
    settings = {w.id: processor.get(w.id, w.default) for w in widgets}
    if name in ("Canny", "CannyEdgePreprocessor") and settings["low_threshold"] > settings["high_threshold"]:
        raise ValueError("Canny low threshold must be at most the high threshold.")
    process = node.execute if node is Canny else getattr(node(), node.FUNCTION)
    source = match_motion_rate(video_frame_source(video, preserve_audio_format=True), motion_fps, joins=joins)
    frames = _processed_frames(source, process, node.RETURN_TYPES.index("IMAGE"), settings, frames_per_batch)
    result = encode_processed_video(video, source, frames, "RvToolsPreprocessor_")
    values = ", ".join(f"{key}={value}" for key, value in settings.items())
    result.rvtools_preprocessor = f"{name} ({values})" if values else name
    return result


def process_native(video, mode, family, batch_size, *, motion_fps=None, joins=(), pose_renderer=None):
    from .video_guided_conditioning import _control_frames

    def control(image):
        if pose_renderer is not None:
            return (pose_renderer(image, source.timing),)
        return (_control_frames(mode, family, image),)

    source = match_motion_rate(video_frame_source(video, preserve_audio_format=True), motion_fps, joins=joins)
    frames = _processed_frames(source, control, 0, {}, batch_size)
    return encode_processed_video(video, source, frames, "RvToolsGuide_")
