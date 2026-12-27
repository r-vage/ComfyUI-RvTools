"""Qwen3-VL temporal patches and measured timestamp spans for both local runtimes."""

import math
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

import torch

_current = ContextVar("rvtools_llm_native_video", default=None)


def supported(entry):
    if not entry.get("has_vision"):
        return False
    if entry.get("backend") == "comfyui":
        return entry.get("architecture") in ("QWEN3VL_4B", "QWEN3VL_8B") and not entry.get(
            "filename", ""
        ).lower().endswith(".gguf")
    return entry.get("backend") == "transformers" and bool(
        re.search(r"(?i)\bqwen3[-_]vl[-_](?:4|8)b\b", entry.get("repo_id", ""))
    )


class VideoBudget(ValueError):
    """Raised before allocating a vision embedding or starting generation."""


@dataclass
class TemporalInput:
    frames: torch.Tensor
    seconds: tuple
    context_size: int
    max_tokens: int
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def tokens_per_pair(self):
        return self.frames.shape[1] * self.frames.shape[2] // 1024

    def check(self, length):
        self.input_tokens = length
        if length + self.max_tokens > self.context_size:
            raise VideoBudget(
                f"Native Video needs {length} input + {self.max_tokens} generation tokens, "
                f"exceeding context {self.context_size}. Reduce Longest side or Max tokens."
            )

    def timestamps(self, pad):
        spans = []
        for i in range(0, len(self.seconds), 2):
            pair = self.seconds[i : i + 2]
            spans.append(f"<{sum(pair) / len(pair):.3f} seconds><|vision_start|>{pad}<|vision_end|>")
        return "".join(spans)


def current():
    return _current.get()


@contextmanager
def temporal_request(frames, seconds, context_size, max_tokens):
    seconds = tuple(seconds)
    if (
        len(seconds) != len(frames)
        or not seconds
        or any(t is None or not math.isfinite(t) or t < 0 or i and t <= seconds[i - 1] for i, t in enumerate(seconds))
    ):
        raise ValueError("Native Video requires ordered frame timestamps from Video or Frame Source.")
    request = TemporalInput(frames, seconds, context_size, max_tokens)
    request.check(math.ceil(len(frames) / 2) * request.tokens_per_pair)
    token = _current.set(request)
    try:
        yield request
    finally:
        _current.reset(token)


def patches(frames):
    """Two RGB frames per temporal patch, 16 px spatial patches, 2x2 spatial merge."""
    count, height, width, channels = frames.shape
    if not count or channels != 3 or height % 32 or width % 32:
        raise ValueError("Qwen3-VL video requires RGB frames aligned to 32 pixels.")
    if count % 2:
        frames = torch.cat((frames, frames[-1:]))
    pairs = len(frames) // 2
    pixels = frames.float().mul(2).sub_(1)
    blocks = pixels.reshape(pairs, 2, height // 32, 2, 16, width // 32, 2, 16, 3)
    flat = blocks.permute(0, 2, 5, 3, 6, 8, 1, 4, 7).reshape(-1, 1536)
    return flat, torch.tensor([[pairs, height // 16, width // 16]], dtype=torch.long)


def chat(prompt, system, spans):
    header = f"<|im_start|>system\n{system}<|im_end|>\n" if system else ""
    return f"{header}<|im_start|>user\n{spans}{prompt}<|im_end|>\n<|im_start|>assistant\n"


def comfy_tokens(clip, prompt, system, request):
    text = chat(prompt, system, request.timestamps("<|image_pad|>"))
    pairs = [request.frames[i : i + 2] for i in range(0, len(request.frames), 2)]
    tokens = clip.tokenize(text, skip_template=True, images=pairs, min_length=1)
    rows = next(iter(tokens.values()))
    if len(rows) != 1 or sum(isinstance(t[0], dict) for t in rows[0]) != len(pairs):
        raise ValueError("The ComfyUI tokenizer could not preserve every temporal patch.")
    request.check(len(rows[0]) + len(pairs) * (request.tokens_per_pair - 1))
    return tokens


@contextmanager
def comfy_vision(clip, request):
    """Under this encoder's generation lock, feed temporal patches into its DeepStack vision tower."""
    if request is None:
        yield
        return
    stage = clip.cond_stage_model
    decoder = getattr(stage, stage.clip).transformer
    previous = vars(decoder).get("preprocess_embed")

    def encode(embed, device):
        pixels, grid = patches(embed["data"])
        merged, features = decoder.visual(pixels.to(device), grid)
        return merged, {"grid": grid, "deepstack": features}

    decoder.preprocess_embed = encode
    try:
        yield
    finally:
        if previous is None:
            del decoder.preprocess_embed
        else:
            decoder.preprocess_embed = previous


def transformers_inputs(instance, messages, request):
    config = instance.model.config
    if config.model_type != "qwen3_vl":
        raise ValueError("Native Video needs a Qwen3-VL Transformers checkpoint.")
    prompt = "\n".join(part["text"] for part in messages[-1]["content"] if part["type"] == "text")
    system = next((msg["content"] for msg in messages if msg["role"] == "system"), "")
    spans = request.timestamps("<|video_pad|>" * request.tokens_per_pair)
    inputs = instance.processor.tokenizer(chat(prompt, system, spans), add_special_tokens=False, return_tensors="pt")
    request.check(inputs["input_ids"].shape[-1])
    mask = inputs["input_ids"] == config.video_token_id
    if mask.sum().item() != math.ceil(len(request.frames) / 2) * request.tokens_per_pair:
        raise ValueError("Qwen3-VL tokenizer did not preserve the timed video positions.")
    inputs["mm_token_type_ids"] = mask.long() * 2
    inputs["pixel_values_videos"], inputs["video_grid_thw"] = patches(request.frames)
    return inputs


def source_times(source, prompt):
    import json

    times = getattr(source, "frame_seconds", None)
    if times is None:
        try:
            context, _ = json.JSONDecoder().raw_decode(prompt.lstrip())
            times = context.get("frame_seconds") if isinstance(context, dict) else None
        except ValueError:
            times = None
    if (
        not isinstance(times, (list, tuple))
        or len(times) != len(source)
        or any(type(value) not in (int, float) for value in times)
    ):
        raise ValueError("Supply the measured Frame Source times or its matching scene context.")
    return times
