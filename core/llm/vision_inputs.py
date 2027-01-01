"""Bounded CPU preparation shared by Smart LM and Smart Detection."""

import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from ..detection.vlm_detection import (
    VLM_MAX_PIXELS_DOCKER,
    VLM_MAX_PIXELS_GENERIC,
    get_max_pixels_for_model_type,
    smart_resize_for_vlm,
    tensor_to_pil,
)
from .generation_control import check_cancelled
from .image_inputs import image_preparer, iter_source_frames
from .media_inputs import check_interrupt


def ordered_images(images, prepare, *, overlap):
    """Keep the caller in charge of iteration, GPU tensors, interrupts and inference."""
    with ExitStack() as stack:
        source = iter(images)
        if hasattr(source, "close"):
            stack.callback(source.close)
        worker = None
        end = object()
        check_cancelled()
        check_interrupt()
        current = next(source, end)
        if current is end:
            return
        ready = prepare(current)
        while True:
            check_cancelled()
            check_interrupt()
            if overlap:
                following = next(source, end)
                pending = None
                if following is not end and following is not current and following.device.type == "cpu":
                    if worker is None:
                        worker = stack.enter_context(ThreadPoolExecutor(max_workers=1, thread_name_prefix="RvToolsVision"))
                    pending = worker.submit(prepare, following)
            yield current, ready
            check_cancelled()
            check_interrupt()
            if not overlap:
                following, pending = next(source, end), None
            if following is end:
                return
            if following is not current:
                ready = pending.result() if pending is not None else prepare(following)
            current = following


def disk_images(source, instance, max_side, prompt_count):
    """Align independent disk frames with prompts, repeating only the final image."""
    with closing(iter_source_frames(source, instance, max_side)) as frames:
        for frame in frames:
            last = frame.unsqueeze(0)
            yield last
        for _ in range(len(source), prompt_count):
            yield last


@dataclass(frozen=True)
class EncodedImage:
    # Backends can log the list of inputs. Never include the contents in its representation.
    data: str = field(repr=False)


def image_base64(item):
    """Accept an in-memory JPEG or a path from an existing backend caller."""
    if isinstance(item, EncodedImage):
        return item.data
    return base64.b64encode(Path(item).read_bytes()).decode("ascii")


def jpeg_message(item):
    return {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image_base64(item)}}


class PreparedImage:
    """Cache only the representation requested for this tensor in this execution."""

    def __init__(self, tensor):
        self.tensor = tensor
        self.original_size = tuple(reversed(tensor.shape[-3:-1]))
        self._key = self._value = None

    def _picture(self, limit, **options):
        image = self.tensor.detach() if self.tensor.requires_grad else self.tensor
        picture = tensor_to_pil(image)
        if limit:
            picture, _ = smart_resize_for_vlm(picture, max_pixels=limit, **options)
        return picture

    def pil(self, limit=0):
        if self._key != ("pil", limit):
            self._key, self._value = ("pil", limit), self._picture(limit, factor=1)
        return self._value

    def encoded(self, format, limit=0, *, native=False):
        key = (format, limit, native)
        if key != self._key:
            picture = self._picture(limit)
            with BytesIO() as buffer:
                if format == "JPEG":
                    picture.save(buffer, format, quality=95)
                else:
                    # GGUF decodes the PNG locally. Prefer fast, lossless encoding.
                    picture.save(buffer, format, compress_level=1)
                data = buffer.getvalue() if native else EncodedImage(base64.b64encode(buffer.getbuffer()).decode("ascii"))
            self._key, self._value = key, (data, picture.size)
        return self._value


_active = ContextVar("rvtools_prepared_image", default=None)


def prepared(image):
    """A cropped, sampled or otherwise changed tensor must get its own pixels."""
    current = _active.get()
    return current if current is not None and current.tensor is image else PreparedImage(image)


def _server(instance):
    return any(getattr(instance, key, False) for key in ("is_vllm", "is_sglang", "is_ollama", "is_llamacpp_docker"))


def vision_batches(images, instance, family, *, count, max_side=0, detection=False):
    """Bind the prepared image while its prompts, retries and grounding queries run."""
    native_encoder = getattr(instance, "is_comfyui", False)
    gguf = getattr(instance, "is_gguf", False)
    limit = get_max_pixels_for_model_type(getattr(instance, "model_type", None))
    server = _server(instance)
    native_server = getattr(instance, "is_vllm_native", False)
    resize = image_preparer(instance, max_side)

    def convert(image):
        item = PreparedImage(resize(image))
        if family == "YOLO":
            item.pil()
        elif server:
            item.encoded("JPEG", VLM_MAX_PIXELS_DOCKER if detection else limit, native=native_server)
        elif gguf:
            item.encoded("PNG")
        elif not native_encoder:
            item.pil(VLM_MAX_PIXELS_GENERIC if family == "Florence" else limit)
        return item

    overlap = count > 1 and (not native_encoder or bool(max_side))
    with closing(ordered_images(images, convert, overlap=overlap)) as batches:
        for raw, item in batches:
            token = _active.set(item)
            try:
                yield raw, item.tensor
            finally:
                _active.reset(token)


def _pictures(image, count):
    """Keep the requested tail without unpacking earlier frames or replacing single-image tensors."""
    batches = image if isinstance(image, (tuple, list)) else (image,)
    sizes = [len(batch) if batch.ndim == 4 else 1 for batch in batches]
    skip = max(0, sum(sizes) - count) if count > 0 else 0
    for batch, size in zip(batches, sizes):
        if skip >= size:
            skip -= size
            continue
        if size == 1:
            yield prepared(batch)
        else:
            for index in range(skip, size):
                yield PreparedImage(batch[index])
        skip = 0


def png_urls(image, count):
    return ["data:image/png;base64," + item.encoded("PNG")[0].data for item in _pictures(image, count)]


@contextmanager
def server_images(instance, image, frame_count=0, *, max_pixels=None):
    """Only native vLLM consumes file URLs. Clean its files even if encoding fails."""
    if image is None or not _server(instance):
        yield None, None, None
        return
    if max_pixels is None:
        max_pixels = get_max_pixels_for_model_type(getattr(instance, "model_type", None))
    native = getattr(instance, "is_vllm_native", False)
    with ExitStack() as stack:
        if native:
            import folder_paths

            directory = stack.enter_context(TemporaryDirectory(prefix="rvtools-vllm-", dir=folder_paths.get_temp_directory()))
        inputs = []
        original = resized = None
        for item in _pictures(image, frame_count):
            data, size = item.encoded("JPEG", max_pixels, native=native)
            if native:
                path = Path(directory) / f"{len(inputs)}.jpg"
                path.write_bytes(data)
                data = str(path)
            inputs.append(data)
            if original is None:
                original, resized = item.original_size, size
        yield inputs, original, resized
