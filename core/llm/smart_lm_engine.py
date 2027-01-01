"""Shared Smart LM registry dispatch, task execution and model lifecycle."""

import gc
import json
import re
import time
from functools import partial

import torch  # type: ignore
from comfy_api.latest import io  # type: ignore

from .. import CATEGORY
from ..image.image_helpers import unwrap_value as _unwrap_scalar
from ..runtime.logger import log
from . import appearance, image_story, lora, magic_prompt, native_video, photo_references
from .config_templates import TemplateContext
from .creative_inputs import (
    observing,
    requests_story,
    supported_prompt,
    uses_visual_support,
    visual_support_request,
)
from .generation_control import cancellable, check_cancelled, set_generation_backend, with_generation_control
from .h3_completion import complete as complete_h3
from .h3_story import StoryClipPrompt, story_visual, video_chain_prompt, write_story, write_video_paragraph
from .image_inputs import (
    group_images,
    iter_source_frames,
    materialize_source,
    passthrough_images,
    prepare_images,
    sampled_positions,
    sequence_context,
    sequence_frame_count,
    sequence_request,
    validate_source,
)
from .lifecycle import register_execution_cleanup, with_execution_cleanup
from .vision_inputs import disk_images, ordered_images, server_images, vision_batches
from .lm_io import RESULT_TYPE, LMResult, StoryboardTiming, effective_format
from .loader_base import load_model_with_backend
from .lyric_storyboard import write_lyric_storyboard
from .media_inputs import grid_capacity, image_frames, measured_video, video_frames, video_inputs
from .model_acquisition import BACKEND_TO_METHOD as _BACKEND_TO_METHOD
from .model_acquisition import FAMILY_TO_EXEC as _FAMILY_TO_EXEC
from .model_acquisition import GGUF_BACKENDS as _GGUF_BACKENDS
from .model_acquisition import acquire_registered_model as _ensure_downloaded
from .model_acquisition import download_registered_model
from .model_acquisition import resolve_registered_mmproj_path as _resolve_mmproj_path
from .model_acquisition import resolve_registered_model_path as _resolve_model_path
from .model_registry import get_model_entry, get_model_list, load_defaults, save_defaults
from .music3 import resolve_source as resolve_music3_source
from .panel_configuration import LanguagePanel
from .result_formats import DEFAULT, MODES, as_text, resolve
from .result_review import review, unusable
from .scene_camera import framing_sessions, reconcile_camera_response
from .scene_motion import (
    SCENE_TASK_MODES,
    attach_input_evidence,
    black_scene_observation,
    clean_motion_fields,
    complete_scene_draft,
    filter_scene_images,
    observation_request,
    parse_scene_response,
    recover_scene_paragraph,
    scene_caption_response,
    scene_context_ids,
    scene_contract_issue,
    scene_request_prompt,
    tag_scene_description,
)
from .sequence_analysis import analyze_sequence, attach_sequence_evidence, direct_scene_camera, framing_prompt
from .settings_controls import settings_fields
from .song import active_source, generate_song, normalize_lyric_sheet
from .tag_output import clean_tag_output
from .tasks import (
    TASK_BY_NAME,
    get_h3_mode,
    get_h3_sequence_system_prompt,
    get_h3_story_system_prompt,
    get_system_prompt,
    get_task_names,
    is_h3_scene_task,
    push_system_prompt_override,
    reset_system_prompt_override,
    resolve_h3_input_mode,
)
from .yue2 import resolve_source as resolve_yue2_source

_LOG_PREFIX = "Smart LM Loader"

# Transformers family → generate_transformers model_family param
_FAMILY_TF_MAP = {
    "Qwen": "QwenVL",
    "Mistral": "Mistral3",
    "LLM (Text-Only)": "LLM",
    "LLaVA": "LLaVA",
    "VLM": "LLaVA",
}

from .prompt_flow import raw_answer, user_message, with_prompt_flow
from .task_library import get_task, handler, task_references, task_scope, validate_plan
from .task_operations import IMAGE_PROMPT_HANDLERS
from .task_stages import render as render_stage

_H3_REQUIRED_FIELDS = (
    "integrated_multimodal_description",
    "overall_soundscape",
    "non_diegetic_music",
)
_H3_FIELD_PATTERN = re.compile(
    r"(?im)^[ \t]*(integrated_multimodal_description|overall_soundscape|"
    r"non_diegetic_music):[ \t]*"
)


def _should_use_h3_story_mode(task_name, user_prompt, system_prompt):
    return is_h3_scene_task(task_name) and not str(user_prompt or "").strip() and not str(system_prompt or "").strip()


# ============================================================================
# Image Utilities
# ============================================================================


def _flatten_image_frames(input_image):
    # Preserve the encounter order of individual ComfyUI IMAGE frames.
    frames = []

    def _collect(item):
        if isinstance(item, (list, tuple)):
            for child in item:
                _collect(child)
        elif isinstance(item, torch.Tensor):
            if item.dim() == 3:
                frames.append(item)
            elif item.dim() == 4:
                frames.extend(item[index] for index in range(item.shape[0]))
            else:
                raise ValueError("MiniMax H3 reference images must be 3D images or 4D batches.")
        elif item is not None:
            raise ValueError("MiniMax H3 reference images must be ComfyUI IMAGE tensors.")

    _collect(input_image)
    return frames


def _image_frame_count(input_image) -> int:
    if input_image is None:
        return 0
    if isinstance(input_image, (list, tuple)):
        return sum(_image_frame_count(item) for item in input_image)
    if isinstance(input_image, torch.Tensor):
        if input_image.dim() == 3:
            return 1
        if input_image.dim() == 4:
            return int(input_image.shape[0])
    return 1


def _generation_frame_count(task_name: str, requested: int, image_count: int) -> int:
    # frame_count is a video sampling control, never permission to drop an H3
    # endpoint. Non-H3 behavior remains unchanged.
    if get_h3_mode(task_name) is not None:
        return max(requested, image_count)
    return requested


def _align_execution_inputs(user_prompts, flat_images):
    num_runs = max(len(user_prompts), len(flat_images))
    prompts_aligned = [user_prompts[index if index < len(user_prompts) else -1] for index in range(num_runs)]
    if not flat_images:
        images_aligned = [None] * num_runs
    elif len(flat_images) == 1:
        images_aligned = [flat_images[0]] * num_runs
    else:
        images_aligned = [flat_images[index if index < len(flat_images) else -1] for index in range(num_runs)]
    return prompts_aligned, images_aligned


# ============================================================================
# Prompt Building
# ============================================================================


def _build_vlm_prompt(task_name, user_prompt, input_image, *, family="Qwen"):
    task = get_task(task_name)
    if task is None:
        raise ValueError(f"Task is missing: {task_name}")
    logical_count = sequence_frame_count.get()
    if get_h3_mode(task_name) is not None:
        resolve_h3_input_mode(
            task_name, logical_count or _image_frame_count(input_image), frame_sequence=sequence_request.get()
        )
    is_text_only = input_image is None
    if task.needs_image and is_text_only and logical_count is None:
        raise ValueError(f"{task.name} requires images or disk frames.")
    system = get_system_prompt(task_name)
    # Sequence windows already measured their original first image before grid packing.
    if (
        task.handler == "chat" and task.measure_framing and not observing.get()
        and logical_count is None and isinstance(input_image, torch.Tensor) and len(input_image)
        and system == task.definition["instructions"]
    ):
        first = input_image[0] if input_image.ndim == 4 else input_image
        user_prompt = framing_prompt(user_prompt, first, task, opening=_image_frame_count(input_image) > 1)
    return system, user_prompt or "", is_text_only


def _h3_has_opening_text(visual):
    opening = visual.removeprefix("[Shot 1]")
    return bool(re.split(r"\[\s*shot\s+\d+\s*\]", opening, maxsplit=1, flags=re.IGNORECASE)[0].strip())


def _h3_output_contract_issue(task_name, output, image_count, *, story_mode=False):
    # Return a content-safe diagnostic when an H3 response is incomplete.
    if get_h3_mode(task_name) is None and handler(task_name) != "h3_story":
        return None

    text = str(output or "").strip()
    if not text:
        return "empty response"

    matches = list(_H3_FIELD_PATTERN.finditer(text))
    labels = tuple(match.group(1).lower() for match in matches)
    missing = [label for label in _H3_REQUIRED_FIELDS if label not in labels]
    if missing:
        return f"missing required field(s): {', '.join(missing)}"
    if labels != _H3_REQUIRED_FIELDS:
        return "required fields are duplicated or out of order"

    bodies = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        bodies.append(text[match.end() : end].strip())
    empty = [label for label, body in zip(_H3_REQUIRED_FIELDS, bodies, strict=True) if not body]
    if empty:
        return f"empty required field(s): {', '.join(empty)}"
    if not bodies[0].startswith("[Shot 1]"):
        return "integrated_multimodal_description must begin with [Shot 1]"
    if not _h3_has_opening_text(bodies[0]):
        return "the opening [Shot 1] needs a visual description"

    resolve_h3_input_mode(task_name, image_count, frame_sequence=sequence_request.get())
    first_line = text.splitlines()[0].strip()
    if not first_line.lower().startswith("integrated_multimodal_description:"):
        return "H3 output must begin with integrated_multimodal_description"
    if story_mode:
        music = bodies[2].strip().casefold().rstrip(".! ")
        if music in {
            "n/a",
            "na",
            "none",
            "no music",
            "no background music",
            "silence",
        }:
            return "non_diegetic_music must describe background music in story mode"
    return None


def _h3_field_bodies(output):
    text = str(output or "").strip()
    matches = list(_H3_FIELD_PATTERN.finditer(text))
    bodies = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        label = match.group(1).lower()
        body = text[match.end() : end].strip()
        if body and label not in bodies:
            bodies[label] = body
    return bodies


def _normalize_h3_output(task_name, output, image_count):
    # Reference-image placement is transport metadata, not part of the motion
    # prompt. Drop any leading preamble from older/custom prompts or model output.
    text = str(output or "").strip()
    is_story = handler(task_name) == "h3_story"
    if not is_story and get_h3_mode(task_name) is None:
        return text
    resolve_h3_input_mode(task_name, image_count, frame_sequence=sequence_request.get())
    visual_label = _H3_REQUIRED_FIELDS[0]
    first_field = _H3_FIELD_PATTERN.search(text)
    if first_field and first_field.group(1).lower() == visual_label:
        text = text[first_field.start() :].lstrip()
    elif text.startswith("[Shot 1]"):
        text = f"{visual_label}: {text}"
    elif not is_story:
        return text
    if is_story:
        fields = _h3_field_bodies(text)
        if len(_H3_FIELD_PATTERN.findall(text)) == len(_H3_REQUIRED_FIELDS) and len(fields) == len(_H3_REQUIRED_FIELDS):
            fields[visual_label] = story_visual(fields[visual_label])
            return "\n\n".join(f"{label}: {fields[label]}" for label in _H3_REQUIRED_FIELDS)
        return text
    return _H3_FIELD_PATTERN.sub(lambda match: match[0].lower(), text)


# ============================================================================
# Backend Generation Dispatch
# ============================================================================


@with_prompt_flow
@cancellable
def _dispatch_generate(
    instance,
    *,
    prompt,
    input_image=None,
    is_text_only_task=False,
    max_tokens,
    temperature,
    top_p,
    top_k,
    seed,
    repetition_penalty=1.0,
    num_beams=1,
    do_sample=True,
    model_family="",
    task_name="",
    context_size=8192,
    frame_count=1,
    llm_mode=None,
    use_few_shot=True,
    min_p=0.0,
    mirostat=0,
    mirostat_eta=0.1,
    mirostat_tau=5.0,
    repeat_last_n=64,
    stop_sequences=None,
    system_prompt=None,
    enable_thinking=False,
):
    # Route generation to the correct backend.
    # Returns (result, raw_output, data, original_size, resized_size).
    music_source = active_source.get()
    if handler(task_name) in {"music3", "yue2"} and music_source is not None and music_source.mode == "convert":
        llm_mode = music_source.training_key
    is_vision = input_image is not None and not is_text_only_task
    vision_task = task_name if is_vision and not llm_mode else None
    raw_output = None
    data = {}

    with server_images(instance, input_image if is_vision else None, frame_count) as (
        image_paths, original_size, resized_size
    ):
        if getattr(instance, "is_comfyui", False):
            from .backend_comfyui import generate_comfyui

            effective_image = input_image if is_vision else None
            if (
                effective_image is not None
                and not isinstance(effective_image, tuple)
                and effective_image.ndim == 4
                and frame_count > 0
            ):
                effective_image = effective_image[-frame_count:]
            result, raw_output = generate_comfyui(
                instance,
                prompt=prompt,
                image=effective_image,
                task_name=task_name,
                llm_mode=llm_mode,
                system_prompt=system_prompt,
                use_few_shot=use_few_shot,
                max_tokens=max_tokens,
                do_sample=do_sample,
                temperature=temperature,
                top_k=top_k,
                top_p=top_p,
                min_p=min_p,
                repetition_penalty=repetition_penalty,
                seed=seed,
                stop_sequences=stop_sequences,
                enable_thinking=enable_thinking,
            )
        # ── Docker / OpenAI-compatible backends ──
        elif hasattr(instance, "is_vllm") and instance.is_vllm:
            native = hasattr(instance, "is_vllm_native") and instance.is_vllm_native
            if native:
                from .backend_vllm_native import generate_vllm
            else:
                from .backend_vllm_docker import generate_vllm
            kw = dict(
                smart_lm_instance=instance,
                prompt=prompt,
                image_paths=image_paths,
                max_tokens=max_tokens,
                temperature=temperature,
                top_p=top_p,
                top_k=top_k,
                seed=seed,
                repetition_penalty=repetition_penalty,
                use_few_shot=use_few_shot,
                min_p=min_p,
                stop_sequences=stop_sequences,
                system_prompt=system_prompt,
                enable_thinking=enable_thinking,
            )
            if vision_task:
                kw["vision_task"] = vision_task
            if llm_mode:
                kw["llm_mode"] = llm_mode
            gen = generate_vllm(**kw)
            result, raw_output = gen if isinstance(gen, tuple) else (gen, None)

        elif hasattr(instance, "is_sglang") and instance.is_sglang:
            from .backend_sglang_docker import generate_sglang

            kw = dict(
                smart_lm_instance=instance,
                prompt=prompt,
                image_paths=image_paths,
                max_tokens=max_tokens,
                temperature=temperature,
                top_p=top_p,
                top_k=top_k,
                seed=seed,
                repetition_penalty=repetition_penalty,
                use_few_shot=use_few_shot,
                min_p=min_p,
                stop_sequences=stop_sequences,
                system_prompt=system_prompt,
                enable_thinking=enable_thinking,
            )
            if vision_task:
                kw["vision_task"] = vision_task
            if llm_mode:
                kw["llm_mode"] = llm_mode
            gen = generate_sglang(**kw)
            result, raw_output = gen if isinstance(gen, tuple) else (gen, None)

        elif hasattr(instance, "is_ollama") and instance.is_ollama:
            from .backend_ollama_docker import generate_ollama

            kw = dict(
                smart_lm_instance=instance,
                prompt=prompt,
                image_paths=image_paths,
                max_tokens=max_tokens,
                temperature=temperature,
                top_p=top_p,
                top_k=top_k,
                seed=seed,
                repetition_penalty=repetition_penalty,
                use_few_shot=use_few_shot,
                min_p=min_p,
                mirostat=mirostat,
                mirostat_eta=mirostat_eta,
                mirostat_tau=mirostat_tau,
                repeat_last_n=repeat_last_n,
                stop_sequences=stop_sequences,
                system_prompt=system_prompt,
                enable_thinking=enable_thinking,
            )
            if vision_task:
                kw["vision_task"] = vision_task
            if llm_mode:
                kw["llm_mode"] = llm_mode
            result, raw_output = generate_ollama(**kw)

        elif hasattr(instance, "is_llamacpp_docker") and instance.is_llamacpp_docker:
            from .backend_llamacpp_docker import generate_llamacpp

            kw = dict(
                smart_lm_instance=instance,
                prompt=prompt,
                image_paths=image_paths,
                max_tokens=max_tokens,
                temperature=temperature,
                top_p=top_p,
                top_k=top_k,
                seed=seed,
                repetition_penalty=repetition_penalty,
                use_few_shot=use_few_shot,
                min_p=min_p,
                mirostat=mirostat,
                mirostat_eta=mirostat_eta,
                mirostat_tau=mirostat_tau,
                repeat_last_n=repeat_last_n,
                stop_sequences=stop_sequences,
                system_prompt=system_prompt,
                enable_thinking=enable_thinking,
            )
            if vision_task:
                kw["vision_task"] = vision_task
            if llm_mode:
                kw["llm_mode"] = llm_mode
            result, raw_output = generate_llamacpp(**kw)

        # ── Local backends ──
        elif instance.is_gguf:
            from .backend_gguf import generate_gguf

            effective_image = input_image if is_vision else None
            is_text_family = model_family in ("LLM (Text-Only)",)
            kw = dict(
                smart_lm_instance=instance,
                model_type="text" if is_text_family else "vision",
                image=effective_image,
                prompt=prompt,
                max_tokens=max_tokens,
                temperature=temperature,
                top_p=top_p,
                top_k=top_k,
                seed=seed,
                repetition_penalty=repetition_penalty,
                use_few_shot=use_few_shot,
                min_p=min_p,
                mirostat=mirostat,
                mirostat_eta=mirostat_eta,
                mirostat_tau=mirostat_tau,
                repeat_last_n=repeat_last_n,
                stop_sequences=stop_sequences,
                system_prompt=system_prompt,
                enable_thinking=enable_thinking,
            )
            if not is_text_family:
                kw["frame_count"] = frame_count
            if vision_task:
                kw["vision_task"] = vision_task
            if llm_mode:
                kw["llm_mode"] = llm_mode
            result = generate_gguf(**kw)

        else:
            # Transformers
            from .backend_transformers import generate_transformers

            effective_image = input_image if is_vision else None
            tf_family = _FAMILY_TF_MAP.get(model_family, "LLM")
            kw = dict(
                smart_lm_instance=instance,
                model_family=tf_family,
                image=effective_image,
                prompt=prompt,
                max_tokens=max_tokens,
                temperature=temperature,
                top_p=top_p,
                top_k=top_k,
                seed=seed,
                repetition_penalty=repetition_penalty,
                context_size=context_size,
                use_few_shot=use_few_shot,
                system_prompt=system_prompt,
                enable_thinking=enable_thinking,
            )
            if handler(task_name) == "magic_prompt":
                kw["preserve_json"] = True
                kw["min_p"] = min_p
            if is_vision or kw.get("preserve_json"):
                kw["num_beams"] = num_beams
                kw["do_sample"] = do_sample
                kw["frame_count"] = frame_count
            if vision_task:
                kw["vision_task"] = vision_task
            if llm_mode:
                kw["llm_mode"] = llm_mode
                kw["instruction_template"] = ""
            result, data = generate_transformers(**kw)
            raw_output = data.get("raw_output", result) if data else result

    # Some backends return a separately formatted result and the original reply.
    if raw_answer.get() and isinstance(raw_output, str) and raw_output != result:
        from .common import final_answer

        result = raw_output = final_answer(raw_output)
        if data and "raw_output" in data:
            data = {**data, "raw_output": result}
    return result, raw_output, data, original_size, resized_size


# ============================================================================
# Per-Family Generation Router
# ============================================================================


def _generate_for_family(
    *,
    model_family,
    instance,
    task_name,
    user_prompt,
    input_image,
    max_tokens,
    temperature,
    top_p,
    top_k,
    num_beams,
    do_sample,
    seed,
    repetition_penalty,
    context_size,
    frame_count,
    use_few_shot=True,
    min_p=0.0,
    mirostat=0,
    mirostat_eta=0.1,
    mirostat_tau=5.0,
    repeat_last_n=64,
    stop_sequences=None,
    enable_thinking=False,
):
    # Dispatch to correct generation path based on model family.
    # Returns (result, data).
    result = ""
    data = {}

    if model_family == "Florence":
        from .backend_transformers import generate_transformers

        # Florence uses florence_id as prompt token
        task_obj = TASK_BY_NAME.get(task_name)
        if not task_obj or not task_obj.florence_id:
            raise ValueError(f"Task '{task_name}' is not supported by Florence-2 (no florence_id mapping)")
        florence_prompt = task_obj.florence_id

        # Florence text input: use user_prompt for detection-like tasks
        florence_text = user_message(task_obj, user_prompt) if task_obj.definition["input"]["text"] != "none" else ""

        if input_image is not None and input_image.dim() == 4 and input_image.shape[0] > 1:
            log.warning(
                "Florence-2",
                f"Video not supported ({input_image.shape[0]} frames), using first frame only",
                notify=True,
            )

        result, data = generate_transformers(
            smart_lm_instance=instance,
            model_family="Florence2",
            image=input_image,
            prompt=florence_prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p,
            top_k=top_k,
            num_beams=num_beams,
            do_sample=do_sample,
            seed=seed,
            repetition_penalty=repetition_penalty,
            text_input=florence_text,
            context_size=context_size,
            convert_to_bboxes=False,
        )

    elif model_family in ("Qwen", "Mistral", "LLaVA", "VLM"):
        sys_prompt, user_msg, is_text_only = _build_vlm_prompt(task_name, user_prompt, input_image, family=model_family)

        # For text-only tasks, pass llm_mode for proper few-shot + system prompt handling
        result, raw, data, _, _ = _dispatch_generate(
            instance,
            prompt=user_msg,
            input_image=input_image,
            is_text_only_task=is_text_only,
            system_prompt=sys_prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p,
            top_k=top_k,
            seed=seed,
            repetition_penalty=repetition_penalty,
            num_beams=num_beams,
            do_sample=do_sample,
            model_family=model_family,
            task_name=task_name,
            context_size=context_size,
            frame_count=frame_count,
            llm_mode=task_name.lower().replace(" ", "_") if is_text_only else None,
            enable_thinking=enable_thinking,
            use_few_shot=use_few_shot,
            min_p=min_p,
            mirostat=mirostat,
            mirostat_eta=mirostat_eta,
            mirostat_tau=mirostat_tau,
            repeat_last_n=repeat_last_n,
            stop_sequences=stop_sequences,
        )

    elif model_family == "LLM (Text-Only)":
        text_content = user_prompt or ""
        # Allow empty user_prompt when a system prompt is available (wired override
        # via ContextVar OR JSON-defined task system prompt) — the model will
        # respond to the system instruction alone. Required for Direct Chat with
        # connected system_prompt and no user input.
        if not text_content.strip() and not get_system_prompt(task_name):
            raise ValueError("LLM requires a prompt. Use Smart LM Prompt Pipe or type in the loader's Prompt field.")

        # Replace underscores for tag conversion tasks
        if handler(task_name) in {"tags_to_text", "text_to_tags"} and not get_task(task_name).raw_output:
            text_content = text_content.replace("_", " ")

        llm_mode = task_name.lower().replace(" ", "_")
        # Don't prepend system — backend handles it via llm_mode
        prompt = text_content

        result, raw, data, _, _ = _dispatch_generate(
            instance,
            prompt=prompt,
            input_image=None,
            is_text_only_task=True,
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p,
            top_k=top_k,
            seed=seed,
            repetition_penalty=repetition_penalty,
            model_family="LLM (Text-Only)",
            do_sample=do_sample,
            task_name=task_name,
            context_size=context_size,
            llm_mode=llm_mode,
            enable_thinking=enable_thinking,
            use_few_shot=use_few_shot,
            min_p=min_p,
            mirostat=mirostat,
            mirostat_eta=mirostat_eta,
            mirostat_tau=mirostat_tau,
            repeat_last_n=repeat_last_n,
            stop_sequences=stop_sequences,
        )
        if raw is not None and raw != result:
            data = {"raw_output": raw}

    else:
        raise ValueError(f"Unknown model family: {model_family}")

    return result, data


def _generate_with_task_contract(
    task_name,
    generate,
    user_prompt="",
    previous_task=None,
    source_prompt=None,
    *,
    story_clips=1,
    target_traits="",
    image_scenes=(),
    text_writer=None,
    has_reference=False,
    photo_profile=None,
):
    """Apply output contracts and cleanup to first and chained generations."""
    if get_task(task_name).raw_output:
        return generate()
    behavior = handler(task_name)
    if get_h3_mode(task_name) is not None:
        return _complete_h3_prompt(task_name, generate, user_prompt, 0)
    if behavior == "lyric_storyboard":
        return write_lyric_storyboard(user_prompt, generate, task=get_task(task_name))
    if behavior in IMAGE_PROMPT_HANDLERS:
        return image_story.write(
            get_task(task_name),
            user_prompt,
            story_clips,
            image_scenes,
            generate,
            text_writer or generate,
            has_reference=has_reference,
            profile=photo_profile,
        ), {}
    if behavior == "h3_story":
        previous = []

        def render_clip(request, fallback):
            text, _ = _complete_h3_prompt(
                task_name, lambda: generate(request), fallback, 0, previous=previous, direction=user_prompt
            )
            previous.append(text)
            return text

        return write_story(user_prompt, story_clips, generate, render_clip, task=get_task(task_name)), {}
    if behavior == "song_lyrics":
        result, data = generate()
        return normalize_lyric_sheet(result), data
    resolver = {"music3": resolve_music3_source, "yue2": resolve_yue2_source}.get(behavior)
    if task_name in SCENE_TASK_MODES:
        expected = scene_context_ids(user_prompt)
        base = get_system_prompt(task_name)
        motion_task = behavior in ("scene_motion", "scene_transfer")
        issue = None
        accepted = {}
        proposed = {}
        automatic_target = None
        partial = None

        def finish_draft(kept, *, edited=False, ignore=False, final=False):
            nonlocal automatic_target
            # Compare retries with the original model wording. A later reply
            # can supply the framing or copy a still unframed performance.
            draft = kept.copy()
            if (
                edited and automatic_target and draft.get("target_prompt") == automatic_target
                and draft.get("performance_prompt", "").strip()
            ):
                draft.pop("target_prompt")
                final = True
            generated = complete_scene_draft(
                draft, target_traits, ignore=ignore, final=final, edited=edited,
                motion_task=motion_task,
            )
            if not edited:
                automatic_target = generated
            return draft

        def assemble(raw, *, edited=False, ignore=False, final=False):
            try:
                fields = parse_scene_response(raw)
            except ValueError:
                return raw
            if not isinstance(fields, dict):
                return raw
            if any(
                key in fields and (type(fields[key]) is not int or fields[key] != value)
                for key, value in zip(("scene_id", "window_id"), expected, strict=True)
            ):
                return raw
            fields.update(scene_id=expected[0], window_id=expected[1])
            # Only the loader may bind a generated paragraph to a particular RGB picture.
            fields.pop("target_image_key", None)
            if not target_traits:
                fields.pop("target_prompt", None)
            if motion_task and not edited:
                clean_motion_fields(fields)
            kept = {} if edited else accepted
            # Keep the optional audit in its original form, including list replies flagged for review.
            if SCENE_TASK_MODES[task_name] == "full" and "appearance" in fields:
                notes = fields["appearance"]
                if (
                    isinstance(notes, str)
                    and not unusable(notes)
                    or (
                        isinstance(notes, list)
                        and notes
                        and all(isinstance(item, str) and not unusable(item) for item in notes)
                    )
                ):
                    kept.setdefault("appearance", notes)
            for key in ("framing", "camera_motion", "start_pose", "end_pose", "performance_prompt", "target_prompt"):
                if isinstance(fields.get(key), str) and (ignore or not unusable(fields[key])):
                    kept.setdefault(key, fields[key])
                else:
                    if not edited and isinstance(fields.get(key), str) and fields[key].strip():
                        proposed[key] = fields[key]
                    fields.pop(key, None)
            for key in ("actions", "gaze_expression", "uncertainties"):
                if isinstance(fields.get(key), list) and all(
                    isinstance(item, str) and (ignore or not unusable(item)) for item in fields[key]
                ):
                    kept.setdefault(key, fields[key])
                else:
                    if not edited and isinstance(fields.get(key), list) and all(isinstance(s, str) for s in fields[key]):
                        proposed[key] = fields[key]
                    fields.pop(key, None)
            fields.pop("target_prompt", None)
            draft = finish_draft(kept, edited=edited, ignore=ignore, final=final)
            return json.dumps({**fields, **draft}, ensure_ascii=False)

        def missing_fields(text):
            problem = scene_contract_issue(text, expected, task_name, check_content=False)
            if not problem and target_traits and not parse_scene_response(text).get("target_prompt", "").strip():
                return "target_prompt must describe the target performing this shot"
            return problem

        def ask():
            instruction = observation_request(task_name, accepted, issue, target_traits=target_traits)
            token = push_system_prompt_override(base + "\n\n" + instruction)
            try:
                return generate()
            finally:
                reset_system_prompt_override(token)

        for attempt in range(2):
            result, data = ask()
            result = assemble(result, final=attempt == 1)
            issue = missing_fields(result)
            if issue is None:
                review_issue = scene_contract_issue(result, expected, task_name)
                return tag_scene_description(result, task_name, review_issue=review_issue), data
            recovered = recover_scene_paragraph(result, expected, task_name, keep_fragment=partial is None)
            if recovered is not None and not target_traits:
                paragraph, looping = recovered
                record = json.loads(paragraph)
                if not unusable(record["performance_prompt"]):
                    if looping:
                        return paragraph, data
                    partial = paragraph, data

        if partial is not None:
            paragraph, metadata = partial
            if not any("unfinished" in item.lower() for item in json.loads(paragraph).get("review_warnings", [])):
                return paragraph, metadata
            result = paragraph
        elif accepted or proposed:
            result = json.dumps(
                {**proposed, **finish_draft(accepted, final=True), "scene_id": expected[0], "window_id": expected[1]},
                ensure_ascii=False,
            )

        def validate(draft, *, ignore=False):
            draft = assemble(draft, edited=True, ignore=ignore)
            error = missing_fields(draft)
            if error:
                raise ValueError(error)
            warning = scene_contract_issue(draft, expected, task_name)
            if ignore and not warning:
                warning = "Incomplete scene accepted with Ignore. Check the retained description."
            return tag_scene_description(draft, task_name, review_issue=warning)

        return review(
            result,
            f"Scene {expected[0]}, window {expected[1]} is incomplete. {issue}. "
            "Ignore keeps the paragraph and marks missing observations as unreported.",
            validate,
            lambda: assemble(ask()[0], final=True),
            ignore=lambda text: validate(text, ignore=True),
        ), data
    if resolver is None:
        result, data = generate()
        return clean_tag_output(task_name, result), data
    sheet = ((user_prompt if source_prompt is None else source_prompt) or "").partition(
        "\n\nAdditional user guidance:\n"
    )[0]
    source = resolver(sheet, previous_task)
    return generate_song(task_name, source, generate, log, brief=sheet)


def _generate_with_h3_recovery(**generation_kwargs):
    # H3 prompts have a machine-readable field contract. Retry one malformed
    # response with a stronger system instruction instead of silently returning
    # an audio-only or otherwise incomplete prompt to the downstream video model.
    story_mode = bool(generation_kwargs.pop("h3_story_mode", False))
    source_prompt = generation_kwargs.pop("source_prompt", None)
    story_clips = generation_kwargs.pop("story_clips", 1)
    image_scenes = generation_kwargs.pop("image_scenes", ())
    photo_profile = generation_kwargs.pop("photo_profile", None)
    target_traits = generation_kwargs.pop("target_traits", "")
    task_name = generation_kwargs["task_name"]
    generation_kwargs["task_name"] = task_name
    if observing.get() or get_task(task_name).raw_output:
        return _generate_for_family(**generation_kwargs)
    user_prompt = generation_kwargs.get("user_prompt")

    def generate(prompt=user_prompt):
        if target_traits and handler(task_name) == "scene_transfer":
            # Place the identity beside the visual request. Otherwise a model can
            # use the filmed subject for both paragraphs despite the system rules.
            prompt = (prompt or "") + (
                "\nUse these frames only for crop, pose and motion. In target_prompt replace the filmed subject "
                "with this target. After the framing, include its distinctive face or face covering if in view, "
                "then the observed action. Never animate hidden features. Target data: "
                + json.dumps(target_traits, ensure_ascii=False)
            )
        return _generate_for_family(**{**generation_kwargs, "user_prompt": prompt})

    def write_text(prompt):
        # The first call already read the reference. Reuse its description for each still.
        with sequence_context(False):
            return _generate_for_family(**{**generation_kwargs, "user_prompt": prompt, "input_image": None})

    if get_h3_mode(task_name) is None:
        return _generate_with_task_contract(
            task_name,
            generate,
            user_prompt=user_prompt,
            source_prompt=source_prompt,
            story_clips=story_clips,
            target_traits=target_traits,
            image_scenes=image_scenes,
            text_writer=write_text,
            has_reference=generation_kwargs.get("input_image") is not None,
            photo_profile=photo_profile,
        )

    image_count = sequence_frame_count.get() or _image_frame_count(generation_kwargs.get("input_image"))
    prompt_token = None
    if sequence_request.get() and image_count:
        story_mode = False
        prompt_token = push_system_prompt_override(
            get_h3_sequence_system_prompt(
                task_name,
                image_count,
                synthesis=generation_kwargs.get("input_image") is None,
            )
        )
    elif story_mode:
        prompt_token = push_system_prompt_override(get_h3_story_system_prompt(task_name))
    try:
        return _complete_h3_prompt(task_name, generate, user_prompt, image_count, story_mode=story_mode)
    finally:
        if prompt_token is not None:
            reset_system_prompt_override(prompt_token)


def _complete_h3_prompt(
    task_name, generate, fallback_prompt, image_count, *, story_mode=False, previous=(), direction=None
):
    return complete_h3(
        generate,
        fallback_prompt,
        lambda text: _normalize_h3_output(task_name, text, image_count),
        task_name=task_name,
        story_mode=story_mode,
        previous=previous,
        direction=direction,
    )


def _write_video_clips(task, count, guidance, source_result, image_count, frame_sequence, generation):
    """Compose the final clip list once, using the selected task's source-grounded result."""
    brief = (
        (f"User direction:\n{guidance}\n\n" if guidance else "")
        + f"Source scene:\n{source_result}\n\n"
        + render_stage(task, "clip_source")
    )

    def generate(request, *, apply_task_template=True):
        result, _, data, _, _ = _dispatch_generate(
            **generation,
            task_name=task.id,
            llm_mode=task.id,
            prompt=request,
            is_text_only_task=True,
            apply_task_template=apply_task_template,
        )
        return result, data

    previous = []

    def render(request, fallback):
        if task.output == "h3":
            text, _ = _complete_h3_prompt(
                task.id, partial(generate, request), fallback, image_count, previous=previous, direction=guidance
            )
            previous.append(text)
            return text
        return write_video_paragraph(task, request, generate)

    # Original images were read and validated by the source task. The writer works
    # from that result, including endpoint order, even after a multi-window analysis.
    instruction = "\n\n" + render_stage(task, "clip_writer")
    token = push_system_prompt_override(get_system_prompt(task.id) + instruction)
    try:
        with sequence_context(frame_sequence, image_count):
            return write_story(brief, count, partial(generate, apply_task_template=False), render, task=task)
    finally:
        reset_system_prompt_override(token)


# ============================================================================
# Multi-Task Chaining
# ============================================================================


def _run_multi_task_chain(
    *,
    tasks_to_run,
    first_result,
    first_data,
    instance,
    model_family,
    max_tokens,
    temperature,
    top_p,
    top_k,
    num_beams,
    do_sample,
    seed,
    repetition_penalty,
    context_size,
    frame_count,
    use_few_shot=True,
    min_p=0.0,
    mirostat=0,
    mirostat_eta=0.1,
    mirostat_tau=5.0,
    repeat_last_n=64,
    stop_sequences=None,
    enable_thinking=False,
    direct_system_prompt="",
    story_clips=1,
    image_scenes=(),
    original_prompt="",
    timing=None,
    photo_from_caption=None,
):
    # Run tasks 2..N sequentially, chaining output → input.
    # Returns (final_result, final_data).

    # Clear GGUF state after first task
    if hasattr(instance, "is_gguf") and instance.is_gguf:
        from .backend_gguf import clear_gguf_state_between_tasks

        clear_gguf_state_between_tasks(instance)

    all_results = [
        {
            "step": 1,
            "task": tasks_to_run[0],
            "result": first_result,
            "data": first_data or None,
        }
    ]
    current_text = first_result

    for idx in range(1, len(tasks_to_run)):
        task_name = tasks_to_run[idx]
        log.info(_LOG_PREFIX, f"Multi-task step {idx + 1}/{len(tasks_to_run)}: {task_name}")

        if hasattr(instance, "is_gguf") and instance.is_gguf:
            from .backend_gguf import clear_gguf_state_between_tasks

            clear_gguf_state_between_tasks(instance)

        # Let tasks with a required source explain an empty result from the previous step.
        requires_source = handler(task_name) in {"h3_story", *IMAGE_PROMPT_HANDLERS} or (
            handler(task_name) in {"music3", "yue2"} and handler(tasks_to_run[idx - 1]) == "song_lyrics"
        )
        if (not current_text or not current_text.strip()) and not requires_source:
            log.warning(_LOG_PREFIX, f"Task {idx} returned empty, stopping chain", notify=True)
            break

        chained_llm_mode = task_name.lower().replace(" ", "_")

        # Don't prepend system — backend handles system + few-shot via llm_mode
        stage = get_task(task_name)
        prompt = video_chain_prompt(original_prompt, current_text) if stage.story_clip_format and not stage.raw_output else current_text
        photo_profile = None
        if photo_from_caption is not None and handler(task_name) in IMAGE_PROMPT_HANDLERS:
            photo_profile = photo_from_caption(current_text)
            prompt = original_prompt

        if timing is not None and stage.handler == "lyric_storyboard" and not stage.raw_output:
            prompt = timing.prepare([prompt])

        dispatch_kwargs = {
            "prompt": prompt,
            "system_prompt": direct_system_prompt
            if handler(task_name) == "direct_chat" and direct_system_prompt.strip()
            else None,
            "input_image": None,
            "is_text_only_task": True,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "top_p": top_p,
            "top_k": top_k,
            "seed": seed,
            "repetition_penalty": repetition_penalty,
            "num_beams": num_beams,
            "do_sample": do_sample,
            "model_family": model_family,
            "task_name": task_name,
            "context_size": context_size,
            "frame_count": frame_count,
            "llm_mode": chained_llm_mode,
            "enable_thinking": enable_thinking,
            "use_few_shot": use_few_shot,
            "min_p": min_p,
            "mirostat": mirostat,
            "mirostat_eta": mirostat_eta,
            "mirostat_tau": mirostat_tau,
            "repeat_last_n": repeat_last_n,
            "stop_sequences": stop_sequences,
        }

        def generate_stage(prompt=prompt, dispatch_kwargs=dispatch_kwargs):
            result, _, data, _, _ = _dispatch_generate(instance, **{**dispatch_kwargs, "prompt": prompt})
            return result, data

        task_result, task_data = _generate_with_task_contract(
            task_name,
            generate_stage,
            user_prompt=prompt,
            previous_task=tasks_to_run[idx - 1],
            story_clips=story_clips,
            image_scenes=image_scenes,
            photo_profile=photo_profile,
        )

        all_results.append(
            {
                "step": idx + 1,
                "task": task_name,
                "result": task_result,
                "data": task_data or None,
            }
        )
        current_text = task_result

    data = {
        "multi_task": True,
        "task_count": len(all_results),
        "tasks": all_results,
        "final_result": current_text,
    }
    log.info(_LOG_PREFIX, f"Multi-task complete: {len(all_results)} tasks")
    return current_text, data


# ============================================================================
# WD14 Tagger Fast-Path
# ============================================================================


def _execute_wd14(
    *,
    repo_id,
    revision,
    expected_sha256,
    device,
    images,
    threshold,
    char_threshold,
    replace_underscore,
    keep_model_loaded,
    node_id=None,
    initial_title=None,
    max_image_side=0,
    frame_source=None,
    local_path=None,
):
    from contextlib import closing

    import comfy.utils  # type: ignore
    import numpy as np  # type: ignore
    from PIL import Image

    from .backend_wd14 import _preprocess_image, load_wd14_model, tag_prepared, unload_wd14_model

    if images is None and frame_source is None:
        raise ValueError("WD14 Tagger requires images or frame_source")

    # Model name = last part of repo_id (e.g. "SmilingWolf/wd-swinv2-tagger-v3" → "wd-swinv2-tagger-v3")
    wd14_model_name = repo_id.split("/")[-1] if "/" in repo_id else repo_id

    wd14_entry = {
        "backend": "wd14",
        "name": wd14_model_name,
        "repo_id": repo_id,
        "family": "WD14",
        "has_vision": True,
    }
    if local_path is not None:
        from .model_acquisition import validate_local_registry_path

        wd14_model_name = validate_local_registry_path(local_path, require_exists=True)
        wd14_entry.update(name=wd14_model_name, local_only=True, local_path=wd14_model_name)
    if revision is not None:
        wd14_entry["revision"] = revision
    if expected_sha256 is not None:
        wd14_entry["expected_sha256"] = expected_sha256
    download_registered_model(wd14_entry, log_prefix=_LOG_PREFIX)

    if not keep_model_loaded:
        register_execution_cleanup(unload_wd14_model)

    session, tags_data = load_wd14_model(wd14_model_name, device=device)

    if max_image_side:
        required_side = session.get_inputs()[0].shape[1]
        if isinstance(required_side, int) and max_image_side < required_side:
            raise ValueError(f"WD14 requires {required_side}px input; increase Longest side or use 0")
    flat_list = group_images(images, "individual_images", None) if frame_source is None else []
    count = len(flat_list) if frame_source is None else validate_source(frame_source)

    def update_title(sub_status: str):
        if node_id is not None:
            try:
                from server import PromptServer

                PromptServer.instance.send_sync(
                    "rvtools.llm.update_node_title",
                    {"node_id": node_id, "title": sub_status},
                )
            except Exception:
                pass

    def restore_title():
        if node_id is not None:
            try:
                from server import PromptServer

                PromptServer.instance.send_sync(
                    "rvtools.llm.update_node_title",
                    {"node_id": node_id, "title": initial_title},
                )
            except Exception:
                pass

    results = []
    pbar = comfy.utils.ProgressBar(count)

    target_size = session.get_inputs()[0].shape[1]

    def prepare(image):
        # The worker handles CPU pixels only. CUDA streams and inference stay on the execution thread.
        img_np = (image.numpy() * 255).astype(np.uint8)
        with Image.fromarray(img_np) as pil_img:
            if max_image_side:
                pil_img.thumbnail((max_image_side, max_image_side), Image.Resampling.LANCZOS)
            return _preprocess_image(pil_img, target_size)

    overlap = count > 1 and "CUDAExecutionProvider" in session.get_providers()
    if frame_source is None:
        frames = (image[0].detach().cpu() for image in flat_list)
    else:
        frames = iter_source_frames(frame_source, None, max_image_side)
    try:
        with closing(ordered_images(frames, prepare, overlap=overlap)) as batches:
            for index, (_, prepared) in enumerate(batches):
                status = f"Tagging image {index + 1}/{count}"
                log.msg(_LOG_PREFIX, status)
                update_title(status)
                tags = tag_prepared(prepared, session, tags_data, threshold, char_threshold, replace_underscore)
                results.append(tags)
                pbar.update(1)
    finally:
        if initial_title and node_id is not None:
            restore_title()

    return io.NodeOutput(flat_list if frame_source is None else [], results, None)


# ============================================================================
# Model Cleanup
# ============================================================================


def _cleanup_model(*, loading_method, keep_model_loaded, model_path, instance):
    # Handle Docker auto-stop and model VRAM cleanup.

    if loading_method == "ComfyUI":
        if not keep_model_loaded:
            from .backend_comfyui import release_text_encoder

            release_text_encoder(instance)
        return

    # Docker auto-stop: stop the backing container when Keep Loaded is OFF.
    if not keep_model_loaded:
        if loading_method == "vLLM (Docker)":
            from . import backend_vllm_docker

            backend_vllm_docker.stop_vllm_container()
        elif loading_method == "SGLang (Docker)" or (hasattr(instance, "is_sglang") and instance.is_sglang):
            from . import backend_sglang_docker

            backend_sglang_docker.stop_sglang_container()
        elif loading_method == "Ollama (Docker)":
            from . import backend_ollama_docker

            backend_ollama_docker.stop_ollama_container()
        elif loading_method == "llama.cpp (Docker)":
            from . import backend_llamacpp_docker

            backend_llamacpp_docker.stop_llamacpp_container(getattr(instance, "llamacpp_container_name", None))

    if keep_model_loaded:
        return

    is_gguf = loading_method == "GGUF (llama-cpp-python)"
    is_transformers = loading_method.lower() == "transformers"
    is_vllm_native = loading_method == "vLLM (Native)"

    if is_vllm_native:
        from . import backend_vllm_native

        backend_vllm_native.unload_vllm(instance, model_path)

    if is_gguf:
        from .backend_gguf import cleanup_chat_handler_vision
        from .model_cache import clear_gguf_cache, is_gguf_cache_empty

        if not is_gguf_cache_empty():
            clear_gguf_cache()
        else:
            actual = instance.model if hasattr(instance, "model") else instance
            if actual is not None:
                for attr in (
                    "_rvtools_chat_handler",
                    "chat_handler",
                ):
                    handler = getattr(actual, attr, None)
                    if handler is not None:
                        cleanup_chat_handler_vision(handler)
                        setattr(actual, attr, None)
                if hasattr(actual, "close") and callable(actual.close):
                    actual.close()
        if hasattr(instance, "model"):
            instance.model = None
        if hasattr(instance, "chat_handler_ref"):
            instance.chat_handler_ref = None

    if is_transformers:
        from .model_cache import clear_transformers_cache, is_transformers_cache_empty

        if not is_transformers_cache_empty():
            clear_transformers_cache()
        else:
            actual = instance.model if hasattr(instance, "model") else instance
            if actual is not None:
                if hasattr(actual, "eval"):
                    actual.eval()
                if hasattr(actual, "zero_grad"):
                    try:
                        actual.zero_grad(set_to_none=True)
                    except Exception:
                        pass
        if hasattr(instance, "model"):
            instance.model = None
        if hasattr(instance, "processor"):
            instance.processor = None

    for _ in range(3):
        gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.synchronize()
        try:
            torch.cuda.ipc_collect()
        except Exception:
            pass


# ============================================================================
# Shared Smart LM execution
# ============================================================================


class SmartLMEngine(LanguagePanel):
    PANEL_KIND = "loader"
    standalone = False
    reference_cache = None

    @classmethod
    def _engine_schema(cls):
        models = get_model_list()
        defaults = load_defaults()

        # Task list — full superset for schema validation (JS filters at runtime)
        task_names = get_task_names(has_vision=True, include_all_families=True)
        task_names_none = ["None"] + task_names

        main_fields = settings_fields("loader", models=models, task_names=task_names, defaults=defaults)

        return io.Schema(
            node_id="Smart LM Loader [RvTools]",
            display_name="Smart LM Loader",
            search_aliases=["Smart Model Loader", "SmartLML", "LLM", "VLM"],
            category=CATEGORY.MAIN.value + CATEGORY.LOADER.value,
            description="Registry and native ComfyUI text encoder loader with unified model dropdown, "
            "multi-task chaining, and WD14 tagger support.",
            inputs=[
                # ── Model selection ───────────────────────────────────
                main_fields["model"],
                main_fields["quantization"],
                # ── Tasks ─────────────────────────────────────────────
                main_fields["task"],
                io.Combo.Input(
                    "task_2",
                    options=task_names_none,
                    default="None",
                    tooltip="Optional second task in a multi-task chain. Runs in sequence using the output of the first task as context.",
                ),
                io.Combo.Input(
                    "task_3",
                    options=task_names_none,
                    default="None",
                    tooltip="Optional third task in a multi-task chain. Runs in sequence using the output of the second task as context.",
                ),
                io.Combo.Input(
                    "task_4",
                    options=task_names_none,
                    default="None",
                    tooltip="Optional fourth task in a multi-task chain. Runs in sequence using the output of the third task as context.",
                ),
                # ── Prompt / context ──────────────────────────────────
                main_fields["user_prompt"],
                io.Boolean.Input(
                    "merge_user_prompt",
                    default=False,
                    optional=True,
                    tooltip="Append this node's Prompt text as additional guidance after the connected user prompt. Off keeps the connected prompt's normal override. With no connected prompt, use the local text once.",
                ),
                main_fields["context_size"],
                main_fields["max_tokens"],
                io.Combo.Input(
                    "attention_mode",
                    options=["auto", "flash_attention_2", "sdpa", "eager"],
                    default="auto",
                    tooltip="Attention mechanism for Hugging Face Transformers:\n"
                    "• auto: Automatically selects the best available engine\n"
                    "• flash_attention_2: Fastest, uses the least VRAM (requires Ampere/Ada GPU & flash-attn installed)\n"
                    "• sdpa: PyTorch Scaled Dot-Product Attention (good default)\n"
                    "• eager: Traditional PyTorch attention (fallback, uses most VRAM)",
                ),
                # ── Sampling and hardware ─────────────
                io.Combo.Input(
                    "device",
                    options=["auto", "cuda", "cpu", "mps"],
                    default=str(defaults.get("device", "cuda")),
                    tooltip="Hardware device to load the model onto. "
                    "Use 'auto' to prefer CUDA/ROCm and let Florence-2 fall back "
                    "to CPU when native GPU precision cannot safely fit; explicit "
                    "'cuda', 'mps', and 'cpu' selections remain strict.",
                ),
                io.Float.Input(
                    "temperature",
                    default=float(defaults.get("temperature", 0.7)),
                    min=0.1,
                    max=2.0,
                    step=0.1,
                    tooltip="Controls randomness: higher values (e.g. 0.8+) make output more creative/diverse; "
                    "lower values (e.g. 0.2) make it more deterministic and focused.",
                ),
                io.Float.Input(
                    "top_p",
                    default=float(defaults.get("top_p", 0.9)),
                    min=0.1,
                    max=1.0,
                    step=0.05,
                    tooltip="Nucleus sampling: limits generation to the cumulative probability tokens (e.g. 0.9 keeps top 90% likely words). "
                    "Filters out low-probability gibberish.",
                ),
                io.Int.Input(
                    "top_k",
                    default=int(defaults.get("top_k", 50)),
                    min=0,
                    max=1000,
                    step=1,
                    tooltip="Limits generation to the top K most likely next words. "
                    "Lower values (e.g. 40) make output more focused; 0 disables it.",
                ),
                io.Int.Input(
                    "num_beams",
                    default=int(defaults.get("num_beams", 1)),
                    min=1,
                    max=10,
                    step=1,
                    tooltip="Number of parallel paths explored during beam search. "
                    "Values > 1 produce higher quality text but are significantly slower. Set to 1 for standard sampling.",
                ),
                io.Boolean.Input(
                    "do_sample",
                    default=bool(defaults.get("do_sample", True)),
                    tooltip="When enabled, uses probabilistic sampling (temperature, top_p, top_k). "
                    "When disabled, uses greedy decoding (always picking the most likely next word, ignoring temperature).",
                ),
                io.Float.Input(
                    "repetition_penalty",
                    default=float(defaults.get("repetition_penalty", 1.0)),
                    min=1.0,
                    max=2.0,
                    step=0.1,
                    tooltip="Penalizes repeating the same phrases or words. "
                    "Values > 1.0 (e.g. 1.1 or 1.2) help reduce loops and repetitive output.",
                ),
                io.Int.Input(
                    "frame_count",
                    default=int(defaults.get("frame_count", 8)),
                    min=1,
                    max=100,
                    step=1,
                    tooltip="QwenVL only — number of frames to extract and feed to QwenVL when processing video inputs. "
                    "More frames provide more temporal detail but require significantly more VRAM.",
                ),
                io.Boolean.Input(
                    "use_torch_compile",
                    default=bool(defaults.get("use_torch_compile", False)),
                    tooltip="JIT compiles the model using PyTorch 2.x compile. "
                    "Increases initial startup/load time (~1-3 minutes first run) but speeds up subsequent inference runs.",
                ),
                io.Float.Input(
                    "min_p",
                    default=float(defaults.get("min_p", 0.0)),
                    min=0.0,
                    max=1.0,
                    step=0.1,
                    tooltip="Minimum probability threshold relative to the top token. "
                    "For example, min_p=0.05 filters out any token with less than 5% probability of the most likely token. "
                    "Supported: GGUF, Ollama, vLLM, SGLang, llama.cpp.",
                ),
                io.Combo.Input(
                    "mirostat",
                    options=["0 (off)", "1 (Mirostat)", "2 (Mirostat 2.0)"],
                    default=str(defaults.get("mirostat", "0 (off)")),
                    tooltip="Mirostat sampling dynamically adjusts temperature to maintain target text quality/entropy. "
                    "Supported: GGUF, Ollama, llama.cpp.",
                ),
                io.Float.Input(
                    "mirostat_eta",
                    default=float(defaults.get("mirostat_eta", 0.1)),
                    min=0.0,
                    max=1.0,
                    step=0.1,
                    tooltip="Mirostat learning rate (eta). Controls how rapidly the temperature adjusts. Default is 0.1.",
                ),
                io.Float.Input(
                    "mirostat_tau",
                    default=float(defaults.get("mirostat_tau", 5.0)),
                    min=0.0,
                    max=10.0,
                    step=0.1,
                    tooltip="Mirostat target entropy (tau). Controls target complexity/perplexity of generated text. Default is 5.0.",
                ),
                io.Int.Input(
                    "repeat_last_n",
                    default=int(defaults.get("repeat_last_n", 64)),
                    min=-1,
                    max=8192,
                    step=1,
                    tooltip="Lookback window size (number of recent tokens) to evaluate for the repetition penalty. "
                    "Set to -1 to use full context, 0 to disable. Supported: GGUF, Ollama, llama.cpp.",
                ),
                io.String.Input(
                    "stop_sequences",
                    default=str(defaults.get("stop_sequences", "")),
                    tooltip="Custom strings (separated by commas or newlines) that act as stopping triggers. "
                    "The model stops generating immediately when any of these strings are output.",
                ),
                # ── WD14 tagging ──────────
                io.Float.Input(
                    "threshold",
                    default=0.35,
                    min=0.0,
                    max=1.0,
                    step=0.01,
                    tooltip="WD14 Tagger only — minimum confidence threshold (0.0 to 1.0) for general tags (e.g. clothing, background) to be included in the output.",
                ),
                io.Float.Input(
                    "char_threshold",
                    default=0.85,
                    min=0.0,
                    max=1.0,
                    step=0.01,
                    tooltip="WD14 Tagger only — minimum confidence threshold (0.0 to 1.0) for character/IP tags to be included.",
                ),
                io.Boolean.Input(
                    "replace_underscore",
                    default=True,
                    tooltip="WD14 Tagger only — replaces underscores in tags with spaces (e.g. 'blue_eyes' becomes 'blue eyes').",
                ),
                # ── Seed policy is resolved by the panel ──
                io.Int.Input(
                    "seed",
                    default=0,
                    min=0,
                    max=2**64 - 1,
                    step=1,
                    tooltip="Controls generation reproducibility. Use specific values for deterministic output:\n"
                    "• -1: Randomize the seed on every execution\n"
                    "• -2: Increment the seed by 1 after each run\n"
                    "• -3: Decrement the seed by 1 after each run",
                ),
                # ── Mode options ──
                io.Boolean.Input("memory_cleanup", default=True, label_on="ON", label_off="OFF"),
                io.Boolean.Input("keep_model_loaded", default=False, label_on="ON", label_off="OFF"),
                io.Boolean.Input(
                    "lora_enabled",
                    default=False,
                    optional=True,
                    tooltip="Apply local LoRAs or a connected CLIP split stack to the language model.",
                ),
                io.String.Input(
                    "magic_ratio",
                    default="auto",
                    optional=True,
                    tooltip="Text-only Magic Prompt framing. Use auto, W:H or width x height.",
                ),
                io.String.Input(
                    "task_sequence", default="", optional=True, tooltip="Ordered task IDs selected in Tasks."
                ),
                io.Int.Input(
                    "story_clips",
                    default=1,
                    min=0,
                    step=1,
                    optional=True,
                    tooltip="Number of prompts. 0 sets the count automatically for Photo Series, Image Story "
                    "and MiniMax H3 Story and keeps the usual output for other video tasks.",
                ),
                io.String.Input(
                    "direct_system_prompt",
                    default="",
                    optional=True,
                    multiline=True,
                    tooltip="Local Direct Chat system instructions. Empty uses the task file.",
                ),
                io.Boolean.Input("multi_task_mode", default=False, label_on="ON", label_off="OFF"),
                io.Boolean.Input(
                    "use_advanced",
                    default=True,
                    label_on="ON",
                    label_off="OFF",
                    tooltip="Apply advanced sampling parameters (temperature, top_p, top_k, etc.) to the model request. "
                    "When disabled, safe/conservative defaults are used regardless of widget settings.",
                ),
                io.Boolean.Input(
                    "enable_thinking",
                    default=False,
                    optional=True,
                    tooltip="Request thinking on compatible ComfyUI, local GGUF, Ollama, Transformers, vLLM, SGLang and llama.cpp server models. "
                    "The model's chat template must support switching. Off by default. "
                    "Reasoning shares Max tokens with the final answer, so longer reasoning can need a higher limit. "
                    "Native Qwen description tasks use a short thinking budget. "
                    "Stored in this node without changing global defaults.",
                ),
                main_fields["result_format"],
                io.Boolean.Input(
                    "transfer_appearance",
                    optional=True,
                    default=False,
                    tooltip="Describe transferable reference traits only. Enable on a separate timeline appearance writer.",
                ),
                io.Combo.Input(
                    "media_mode",
                    options=MODES,
                    default="Frames",
                    optional=True,
                    tooltip="Frames sends separate images. Grid packs contact sheets. Native Video sends timed Qwen3-VL frame pairs.",
                ),
                io.Combo.Input(
                    "image_handling",
                    options=["individual_images", "frame_sequence"],
                    default="individual_images",
                    optional=True,
                    tooltip="One by one: one description per image. Together: all supplied frames in one request, in order. Independent of task and Direct Chat.",
                ),
                io.Int.Input(
                    "image_stride",
                    default=1,
                    min=1,
                    max=10000,
                    optional=True,
                    tooltip="Together or Grid: inspect every Nth supplied IMAGE/disk frame; always keep the first and last. Native VIDEO uses Sample FPS instead. One by one processes each image. Keep 1 if sampling was already done upstream.",
                ),
                io.Int.Input(
                    "max_image_side",
                    default=0,
                    min=0,
                    max=16384,
                    optional=True,
                    tooltip="Longest image side before model processing. 0 uses automatic model limits (native VIDEO in Frames mode is bounded to 1024px). Positive values shrink inputs, also clamped to model limits; never enlarge the source. Patch alignment/minimums still apply.",
                ),
                io.Int.Input(
                    "grid_frames",
                    default=8,
                    min=2,
                    max=16,
                    optional=True,
                    tooltip="Maximum frames per contact sheet. The loader may use fewer to keep tiles readable within model/image limits. Longer scenes use overlapping windows and one final synthesis.",
                ),
                io.Int.Input(
                    "grid_side",
                    default=2048,
                    min=512,
                    max=8192,
                    step=128,
                    optional=True,
                    tooltip="Maximum contact-sheet side, independent of Longest side for individual frames. Model limits still apply. Larger grids do not override a backend's visual-token budget.",
                ),
                io.Int.Input(
                    "grid_tile_side",
                    default=512,
                    min=256,
                    max=2048,
                    step=64,
                    optional=True,
                    tooltip="Maximum source tile side before packing, preserving aspect ratio. Tiles are never enlarged. Increase for finer visible detail if the model supports a larger contact sheet.",
                ),
                io.Float.Input(
                    "video_sample_fps",
                    default=2.0,
                    min=0.1,
                    max=30.0,
                    step=0.1,
                    optional=True,
                    tooltip="Target frames per second to analyze from native VIDEO. Use 0.5 for one frame every two seconds or 2 for two frames per second. Shot endpoints are also kept. Frames mode uses windows of up to 16 frames. Grid uses its frame capacity. Audio is ignored.",
                ),
                io.Float.Input(
                    "video_cut_threshold",
                    default=27.0,
                    min=0.0,
                    max=100.0,
                    step=1.0,
                    optional=True,
                    tooltip="Native VIDEO cut detection sensitivity. Lower values detect more cuts; camera movement can cause false cuts. Set 0 for a continuous shot. Concatenated VIDEO part boundaries are always retained.",
                ),
                io.String.Input(
                    "system_prompt",
                    optional=True,
                    force_input=True,
                    tooltip="Override system instructions. Connecting this slot automatically switches the task to 'Direct Chat' and bypasses default task prompt templates.",
                ),
            ],
            is_input_list=True,
            outputs=[
                io.Custom(RESULT_TYPE).Output(
                    "pipe",
                    tooltip="Connect Smart LM Output for text, images, appearance, result format and scene timing.",
                )
            ],
            hidden=[io.Hidden.prompt, io.Hidden.extra_pnginfo, io.Hidden.unique_id, io.Hidden.dynprompt],
        )

    @classmethod
    @with_generation_control
    @with_execution_cleanup(_LOG_PREFIX)
    @task_scope()
    @framing_sessions()
    def _execute_engine(
        cls,
        model,
        quantization,
        task,
        task_2,
        task_3,
        task_4,
        user_prompt,
        max_tokens,
        context_size,
        attention_mode,
        seed,
        # Advanced
        device,
        temperature,
        top_p,
        top_k,
        num_beams,
        do_sample,
        repetition_penalty,
        frame_count,
        use_torch_compile,
        # WD14
        threshold,
        char_threshold,
        replace_underscore,
        # Mode options
        multi_task_mode,
        memory_cleanup,
        keep_model_loaded,
        use_advanced,
        # Advanced sampling extras
        min_p,
        mirostat,
        mirostat_eta,
        mirostat_tau,
        repeat_last_n,
        stop_sequences,
        # Optional connections
        images=None,
        system_prompt=None,
        enable_thinking=False,
        result_format=None,
        media_mode=None,
        image_handling="individual_images",
        max_image_side=0,
        image_stride=1,
        frame_source=None,
        video=None,
        transfer_appearance=False,
        grid_frames=8,
        grid_side=2048,
        grid_tile_side=512,
        video_sample_fps=None,
        video_cut_threshold=27.0,
        task_sequence="",
        direct_system_prompt="",
        story_clips=1,
        srt="",
        duration=0.0,
        cut_times="",
        prompt_source=None,
        face_image=None,
        lora_stack=None,
        lora_enabled=False,
        loras=None,
        magic_ratio="auto",
        outfit_image=None,
    ):
        timing = StoryboardTiming(srt, duration, cut_times)
        start_time = time.time()

        # Extract unique_id (node ID) from hidden inputs
        uid = getattr(cls.hidden, "unique_id", None) if cls.standalone else None
        node_id = None
        if uid is not None:
            if isinstance(uid, list):
                if len(uid) > 0:
                    try:
                        node_id = int(uid[0])
                    except Exception:
                        node_id = uid[0]
            else:
                try:
                    node_id = int(uid)
                except Exception:
                    node_id = uid

        initial_title = cls.define_schema().display_name if cls.standalone else None
        extra_pnginfo = getattr(cls.hidden, "extra_pnginfo", None)
        if node_id is not None and extra_pnginfo is not None:
            pnginfo = extra_pnginfo[0] if isinstance(extra_pnginfo, list) else extra_pnginfo
            if isinstance(pnginfo, dict) and "workflow" in pnginfo:
                nodes = pnginfo["workflow"].get("nodes", [])
                node_info = next((n for n in nodes if str(n.get("id")) == str(node_id)), None)
                if node_info:
                    initial_title = node_info.get("title") or initial_title

        # Safeguard: if the canvas title was left stuck as a progress state (e.g. from an interrupted or errored previous run),
        # discard it and fallback to the default clean name derived from the node schema.
        if initial_title:
            temp_statuses = ["%", "Scanning", "Probing", "Loading", "Resizing", "Tagging"]
            is_temp = any(status in initial_title for status in temp_statuses) or initial_title.endswith("...")
            if is_temp:
                initial_title = cls.define_schema().display_name

        def update_title(sub_status: str):
            if node_id is not None:
                try:
                    from server import PromptServer

                    PromptServer.instance.send_sync(
                        "rvtools.llm.update_node_title",
                        {"node_id": node_id, "title": sub_status},
                    )
                except Exception:
                    pass

        def restore_title():
            if node_id is not None:
                try:
                    from server import PromptServer

                    PromptServer.instance.send_sync(
                        "rvtools.llm.update_node_title",
                        {"node_id": node_id, "title": initial_title},
                    )
                except Exception:
                    pass

        model = _unwrap_scalar(model, "")
        quantization = _unwrap_scalar(quantization, "")
        task = _unwrap_scalar(task, "")
        task_2 = _unwrap_scalar(task_2, "None")
        task_3 = _unwrap_scalar(task_3, "None")
        task_4 = _unwrap_scalar(task_4, "None")
        selected_references = task_references(
            {
                "task": task,
                "task_2": task_2,
                "task_3": task_3,
                "task_4": task_4,
                "multi_task_mode": multi_task_mode,
                "task_sequence": task_sequence,
            }
        )
        task = selected_references[0]
        story_clips = _unwrap_scalar(story_clips, 1)
        direct_system_prompt = _unwrap_scalar(direct_system_prompt, "")
        max_tokens = _unwrap_scalar(max_tokens, 2048)
        context_size = _unwrap_scalar(context_size, 8192)
        attention_mode = _unwrap_scalar(attention_mode, "auto")
        seed = _unwrap_scalar(seed, 0)
        device = _unwrap_scalar(device, "cuda")
        temperature = _unwrap_scalar(temperature, 0.7)
        top_p = _unwrap_scalar(top_p, 0.9)
        top_k = _unwrap_scalar(top_k, 50)
        num_beams = _unwrap_scalar(num_beams, 1)
        do_sample = _unwrap_scalar(do_sample, True)
        repetition_penalty = _unwrap_scalar(repetition_penalty, 1.0)
        frame_count = _unwrap_scalar(frame_count, 8)
        use_torch_compile = _unwrap_scalar(use_torch_compile, False)
        threshold = _unwrap_scalar(threshold, 0.35)
        char_threshold = _unwrap_scalar(char_threshold, 0.85)
        replace_underscore = _unwrap_scalar(replace_underscore, True)
        multi_task_mode = len(selected_references) > 1
        memory_cleanup = _unwrap_scalar(memory_cleanup, True)
        keep_model_loaded = _unwrap_scalar(keep_model_loaded, False)
        use_advanced = _unwrap_scalar(use_advanced, True)
        enable_thinking = _unwrap_scalar(enable_thinking, False)
        min_p = _unwrap_scalar(min_p, 0.0)
        mirostat = _unwrap_scalar(mirostat, "0 (off)")
        mirostat_eta = _unwrap_scalar(mirostat_eta, 0.1)
        mirostat_tau = _unwrap_scalar(mirostat_tau, 5.0)
        repeat_last_n = _unwrap_scalar(repeat_last_n, 64)
        stop_sequences = _unwrap_scalar(stop_sequences, "")
        system_prompt = _unwrap_scalar(system_prompt, None)
        if not system_prompt and handler(task) == "direct_chat" and direct_system_prompt.strip():
            system_prompt = direct_system_prompt
        has_custom_system_prompt = bool(system_prompt and str(system_prompt).strip())
        image_handling = _unwrap_scalar(image_handling, "individual_images")
        media_mode = _unwrap_scalar(media_mode, None) or "Frames"
        if media_mode not in MODES:
            raise ValueError("Unknown media mode.")
        image_grid = media_mode == "Grid"
        result_format = _unwrap_scalar(result_format, None) or DEFAULT
        grid_frames = _unwrap_scalar(grid_frames, 8)
        grid_side = _unwrap_scalar(grid_side, 2048)
        grid_tile_side = _unwrap_scalar(grid_tile_side, 512)
        native = media_mode == "Native Video"
        video_sample_fps = _unwrap_scalar(video_sample_fps, 4.0 if native else 2.0)
        video_cut_threshold = _unwrap_scalar(video_cut_threshold, 27.0)
        frame_source = _unwrap_scalar(frame_source, None)

        # Resolve capability and task policy before touching connected media.
        entry = get_model_entry(model)
        if entry is None:
            raise ValueError(f"Model '{model}' not found in registry")
        selected_tasks = validate_plan(selected_references, entry, result_format=result_format)
        if selected_tasks:
            task = selected_tasks[0].id
            selected_references = [selected.id for selected in selected_tasks]
        raw = bool(selected_tasks and selected_tasks[0].raw_output)
        # A saved checkbox may be hidden after switching away from Appearance Description.
        transfer_appearance = not raw and task == "builtin.appearance-description" and _unwrap_scalar(transfer_appearance, False)
        backend = entry["backend"]
        enabled = _unwrap_scalar(lora_enabled, False) and lora.supported(entry)
        rows = loras[0] if loras and isinstance(loras[0], list) else loras or []
        adapters = lora.select(enabled, rows, lora_stack)
        magic = bool(not raw and selected_tasks and selected_tasks[0].handler == "magic_prompt")
        faces = []
        if magic:
            faces = group_images(face_image, "individual_images", task)
            if frame_source is not None or video_inputs(video) or video_inputs(images):
                raise ValueError("Magic Prompt accepts still images. Disconnect Video and Frame Source.")
            image_handling, max_image_side = "individual_images", 0
            native, image_grid = False, False
        set_generation_backend(backend)
        repo_id = entry.get("repo_id", "")
        family_str = entry.get("family", "")
        model_has_vision = entry.get("has_vision", False)
        photo_faces, photo_outfits = [], []
        if selected_tasks and selected_tasks[-1].output == "image_prompts":
            photo_faces = group_images(face_image, "individual_images", task)
            photo_outfits = group_images(outfit_image, "individual_images", task)
            if (photo_faces or photo_outfits) and not model_has_vision:
                raise ValueError(
                    f"{selected_tasks[-1].name} needs a vision-capable model to read a portrait or outfit reference."
                )
        loading_method = _BACKEND_TO_METHOD.get(backend, "Transformers")
        model_family = _FAMILY_TO_EXEC.get(family_str, "VLM" if model_has_vision else "LLM (Text-Only)")
        ignored_images = None
        references = []
        no_vision = not model_has_vision or selected_tasks and selected_tasks[0].definition["input"]["images"] == "none"
        # Legacy Image and Frame Source links stay connected when a task uses text only.
        if selected_tasks and selected_tasks[0].definition["input"]["images"] == "none":
            # A saved visual mode must not affect a text-only task or decode its video.
            video, native, image_grid = None, False, False
        if no_vision and backend != "wd14" and video is None and not native and not transfer_appearance:
            if images is not None or frame_source is not None:
                ignored_images = passthrough_images(images)
                if frame_source is not None and images is not None and not ignored_images and video_inputs(images):
                    raise ValueError("Connect only one temporal source, Video or Frame Source.")
            images, frame_source = None, None
        image_videos = video_inputs(images)
        videos = video_inputs(video) if video is not None else None
        if video is not None and not videos and _unwrap_scalar(video, None) is not None:
            raise ValueError("Video requires native VIDEO input.")
        if image_videos and videos or (image_videos or videos) and frame_source is not None:
            raise ValueError("Connect only one temporal source, Video or Frame Source.")
        if image_videos:
            videos, images = image_videos, None
        temporal = bool(videos or frame_source is not None)
        transfer_scene = handler(task) == "scene_transfer"
        if transfer_scene and not temporal:
            raise ValueError(
                "Scene motion with target appearance needs Video or Frame Source. Image supplies the optional target."
            )
        if native and (not temporal or not native_video.supported(entry)):
            raise ValueError(
                "Native Video requires Video or Frame Source and a supported ComfyUI or Transformers Qwen3-VL model."
            )
        assigned_images = passthrough_images(images) if temporal else None
        if (native or video is not None or transfer_appearance or assigned_images) and (
            no_vision or backend == "wd14" or model_family == "Florence"
        ):
            raise ValueError("Choose a compatible vision-language model and visual task for separate media.")
        if assigned_images:
            # A sampler can keep a portrait connected when switching to motion alone.
            # Pass it through without requesting traits or mixing it into the timed frames.
            if photo_faces or photo_outfits:
                # With a separate motion source, the ordinary Image socket is a target portrait.
                if not photo_faces:
                    photo_faces = group_images(images, "individual_images", task)
            elif handler(task) != "scene_motion":
                references = group_images(images, "individual_images", task)
            ignored_images, images = assigned_images, None
        if raw and not no_vision and selected_tasks[0].handler in {"magic_prompt", *IMAGE_PROMPT_HANDLERS}:
            references.extend(group_images(face_image, "individual_images", task))
            if selected_tasks[0].handler != "magic_prompt":
                references.extend(group_images(outfit_image, "individual_images", task))
        if raw and references and native:
            raise ValueError("Use Frames or Grid to send a separate picture alongside video in Raw output mode.")
        if image_grid or videos or native or assigned_images or transfer_scene:
            image_handling = "frame_sequence"
        max_image_side = _unwrap_scalar(max_image_side, 0) or (512 if native else 0)
        image_stride = (
            _unwrap_scalar(image_stride, 1) if image_handling == "frame_sequence" and not (videos or native) else 1
        )
        choice = (
            resolve(
                selected_tasks[-1],
                result_format,
                visual=bool(model_has_vision and (images is not None or frame_source is not None or videos)),
                multiple=story_clips > 1 and selected_tasks[-1].story_clip_format,
            )
            if selected_tasks
            else DEFAULT
        )
        scene_json = choice == "Scene caption"
        source_count = validate_source(frame_source) if frame_source is not None else 0

        # Normalize user_prompt to a list of strings
        if user_prompt is None:
            user_prompts = [""]
        elif isinstance(user_prompt, list):
            user_prompts = [str(p) if p is not None else "" for p in user_prompt] or [""]
        else:
            user_prompts = [str(user_prompt)]

        image_scenes = ()
        if selected_tasks and selected_tasks[-1].output == "image_prompts":
            # Scene notes belong to one series, before normal list/image alignment.
            direct_photos = (
                not multi_task_mode and selected_tasks[0].handler == "image_story" and (photo_faces or photo_outfits)
            )
            brief, image_scenes = image_story.prepare(
                *(prompt_source or (user_prompts, "")), separate_shots=story_clips if direct_photos else None
            )
            user_prompts = [brief]
        elif not raw and selected_tasks and selected_tasks[0].handler == "lyric_storyboard":
            from .settings_pipe import append_user_guidance

            sheet, guidance = prompt_source or (user_prompts, "")
            user_prompts = [append_user_guidance(timing.prepare(sheet), guidance)]

        # Flatten/normalize input images to a list of tensors. H3 references are
        # one ordered group (first frame, then last frame), even when ComfyUI
        # supplies a batch/list that ordinary tasks would map across.
        h3_mode = get_h3_mode(task)
        h3_image_count = 0
        h3_resolved_mode = None
        if videos:
            flat_images = videos
            if h3_mode is not None:
                h3_image_count = 2  # Actual sampled counts are validated per request.
                h3_resolved_mode = resolve_h3_input_mode(task, h3_image_count, frame_sequence=True)
        else:
            flat_images = group_images(images, image_handling, task)
            if h3_mode is not None:
                h3_image_count = source_count if frame_source is not None else _image_frame_count(images)
                if image_handling == "individual_images" and h3_image_count:
                    h3_image_count = 1
                h3_resolved_mode = resolve_h3_input_mode(
                    task,
                    h3_image_count,
                    frame_sequence=image_handling == "frame_sequence",
                )

        if magic:
            faces = magic_prompt.pair_faces(flat_images, faces)
            if not flat_images and len(faces) > 1:
                flat_images = [None] * len(faces)
            if flat_images == [] and faces[0] is None:
                magic_prompt.framing(_unwrap_scalar(magic_ratio, "auto"))

        # ── Use Advanced gate ──────────────────────────────────
        # When OFF, override sampling params with conservative defaults (matches
        # panel defaults & backend function defaults). Stored sampling values
        # are applied only while the Sampling option is enabled.
        # Not gated: seed, max_tokens, context_size, device, frame_count,
        # use_torch_compile, attention_mode, WD14 params.
        if not use_advanced:
            temperature = 0.7
            top_p = 0.9
            top_k = 50
            num_beams = 1
            do_sample = True
            repetition_penalty = 1.0
            min_p = 0.0
            mirostat = "0 (off)"
            mirostat_eta = 0.1
            mirostat_tau = 5.0
            repeat_last_n = 64
            stop_sequences = ""

        # Parse mirostat combo "N (label)" → int
        try:
            mirostat_int = int(str(mirostat).split(" ")[0]) if mirostat else 0
        except (ValueError, AttributeError):
            mirostat_int = 0

        # Parse stop_sequences multiline → list[str] (None when empty so backends omit the option)
        stop_list = [s.strip() for s in (stop_sequences or "").replace("\n", ",").split(",") if s.strip()] or None

        h3_story = not raw and handler(task) == "h3_story"
        if selected_tasks:
            policy = selected_tasks[0].definition["input"]
            if policy["text"] == "required" and any(not prompt.strip() for prompt in user_prompts):
                raise ValueError(f"{selected_tasks[0].name} requires user guidance.")
            if (
                not raw and selected_tasks[0].handler in {"h3_story", *IMAGE_PROMPT_HANDLERS}
                and not flat_images
                and not (photo_faces or photo_outfits)
                and frame_source is None
                and any(not prompt.strip() for prompt in user_prompts)
            ):
                raise ValueError(
                    f"{selected_tasks[0].name} requires user guidance or a reference image with a vision-capable model."
                )
            if policy["text"] == "none" and any(prompt.strip() for prompt in user_prompts):
                raise ValueError(f"{selected_tasks[0].name} does not accept user text. Clear the Prompt field.")
            if policy["images"] == "required" and not flat_images and frame_source is None and not (raw and references):
                raise ValueError(f"{selected_tasks[0].name} requires images or disk frames.")
            if (
                not policy["sequence"]
                and (flat_images or frame_source is not None)
                and (videos or image_grid or image_handling == "frame_sequence")
            ):
                raise ValueError(f"{selected_tasks[0].name} processes individual images. Turn Together and Grid off.")
        use_sequence_media = bool((image_grid and (flat_images or frame_source is not None)) or videos or native)
        if use_sequence_media and (not model_has_vision or model_family == "Florence" or backend == "wd14"):
            raise ValueError(
                "Grid and VIDEO analysis require a supported vision-language model; Florence and WD14 process individual images"
            )
        if task in SCENE_TASK_MODES and (not model_has_vision or (not flat_images and frame_source is None)):
            raise ValueError(f"{task} requires a vision-language model and images or frame_source")
        if h3_image_count and not model_has_vision:
            raise ValueError(
                f"{task} {h3_resolved_mode} mode requires a vision-language model to inspect its reference image(s)."
            )
        if frame_source is not None and not model_has_vision:
            raise ValueError("Frame analysis requires a vision-language model")

        log.msg(_LOG_PREFIX, f"Model: {model} | backend={backend} | family={model_family}")

        # ── 2. WD14 fast-path ───────────────────────────────────
        if backend == "wd14":
            if image_handling == "frame_sequence" and (source_count or _image_frame_count(images)) > 1:
                raise ValueError("WD14 tags images individually; turn Together off to process each frame")
            tags = _execute_wd14(
                repo_id=repo_id,
                local_path=entry.get("local_path") if entry.get("local_only") else None,
                revision=entry.get("revision"),
                expected_sha256=entry.get("expected_sha256"),
                device=device,
                images=images,
                threshold=threshold,
                char_threshold=char_threshold,
                replace_underscore=replace_underscore,
                keep_model_loaded=keep_model_loaded,
                node_id=node_id,
                initial_title=initial_title,
                max_image_side=max_image_side,
                frame_source=frame_source,
            )

            return io.NodeOutput(LMResult(*tags.result, timing=timing))

        # ── 3. Resolve model path ──────────────────────────────
        model_path, needs_download = _resolve_model_path(entry, quantization)

        enforce_registry_provenance = bool(
            backend
            in (
                "transformers",
                "gguf",
                "llamacpp",
                "vllm",
                "vllm_native",
                "sglang",
            )
            and (entry.get("revision") is not None or entry.get("expected_sha256") is not None)
        )
        if needs_download or enforce_registry_provenance:
            if needs_download:
                log.msg(
                    _LOG_PREFIX,
                    f"Model not found locally, downloading: {repo_id}",
                )
            else:
                log.debug(
                    _LOG_PREFIX,
                    "Validating local model against registry provenance",
                )
            model_path = _ensure_downloaded(
                entry,
                quantization,
                local_model_path=None if needs_download else model_path,
            )
            # Reset progress bar after download so generation progress starts fresh
            import comfy.utils  # type: ignore

            comfy.utils.ProgressBar(1).update_absolute(0, 1)

        log.debug(_LOG_PREFIX, f"Model path: {model_path}")

        # ── 4. Build TemplateContext (adapter for load_model_with_backend) ──
        backend_quantization = quantization if backend in _GGUF_BACKENDS else entry.get("quantization", "auto")
        ctx = TemplateContext.from_widgets(
            model_family=model_family,
            model_type="",
            loading_method=loading_method,
            quantization=backend_quantization,
            attention_mode=attention_mode,
            repo_id=repo_id,
            local_path=model_path,
            quantized=False,
            default_task="",
            has_vision=model_has_vision,
            max_tokens=max_tokens,
            context_size=context_size,
        )

        # GGUF: set mmproj from registry
        if backend in _GGUF_BACKENDS and entry.get("mmproj"):
            mmproj_path = _resolve_mmproj_path(entry, model_path)
            if mmproj_path:
                ctx.mmproj_path = mmproj_path

        # Ollama: set model name
        if backend == "ollama":
            ctx.update(model_source="Ollama", ollama_model=repo_id)

        if loading_method in (
            "GGUF (llama-cpp-python)",
            "vLLM (Docker)",
            "SGLang (Docker)",
            "Ollama (Docker)",
            "llama.cpp (Docker)",
        ):
            ctx.context_size = context_size

        # ── 5. Load model ──────────────────────────────────────
        # Read n_batch from defaults (GGUF only, no widget)
        n_batch = int(load_defaults().get("n_batch", 512)) if backend == "gguf" else 512

        cleanup_state = {"instance": None}
        if not keep_model_loaded:
            register_execution_cleanup(
                lambda: _cleanup_model(
                    loading_method=loading_method,
                    keep_model_loaded=keep_model_loaded,
                    model_path=model_path,
                    instance=cleanup_state["instance"],
                )
            )

        model_obj, processor, model_type = load_model_with_backend(
            loading_method=loading_method,
            model_family=model_family,
            model_path=model_path,
            ctx=ctx,
            quantization=backend_quantization,
            attention_mode=attention_mode,
            device=device,
            context_size=context_size,
            n_batch=n_batch,
            memory_cleanup=memory_cleanup,
            keep_model_loaded=keep_model_loaded,
            use_torch_compile=use_torch_compile,
            repo_id=repo_id,
            revision=entry.get("revision"),
            expected_sha256=entry.get("expected_sha256"),
            tensor_parallel_size=entry.get("tensor_parallel"),
            data_parallel_size=entry.get("data_parallel"),
            text_encoder_entry=entry
            if backend == "comfyui" or entry.get("_registry_origin") == "text_encoders"
            else None,
            adapters=adapters,
            repeat_last_n=repeat_last_n,
        )
        cleanup_state["instance"] = model_obj

        log.debug(_LOG_PREFIX, f"Model loaded: type={model_type}")

        # Build wrapper instance (same pattern as v3)
        if getattr(model_obj, "is_comfyui", False):
            instance = model_obj
        elif hasattr(model_obj, "is_vllm") and model_obj.is_vllm:
            instance = model_obj
            instance.model_type = model_type
        elif hasattr(model_obj, "is_sglang") and model_obj.is_sglang:
            instance = model_obj
            instance.model_type = model_type
        elif hasattr(model_obj, "is_ollama") and model_obj.is_ollama:
            instance = model_obj
            instance.model_type = model_type
        elif hasattr(model_obj, "is_llamacpp_docker") and model_obj.is_llamacpp_docker:
            instance = model_obj
            instance.model_type = model_type
        else:

            class _Wrapper:
                def __init__(self, m, p, mt, is_gguf, ctx, keep):
                    self.model = m
                    self.processor = p
                    self.model_type = mt
                    self.is_gguf = is_gguf
                    self.is_vllm = False
                    effective_quantization = getattr(m, "_rvtools_effective_quantization", ctx.quantization)
                    self.is_quantized = effective_quantization not in (
                        None,
                        "auto",
                        "fp16",
                        "bf16",
                        "fp32",
                        "none",
                    )
                    self.effective_device = getattr(m, "_rvtools_effective_device", None)
                    self.effective_dtype = getattr(m, "_rvtools_effective_dtype", None)
                    self.keep_model_loaded = keep
                    self.tokenizer = getattr(p, "tokenizer", None) or p
                    self.chat_handler_ref = getattr(m, "_rvtools_chat_handler", None)

            instance = _Wrapper(
                model_obj,
                processor,
                model_type,
                is_gguf=(backend == "gguf"),
                ctx=ctx,
                keep=keep_model_loaded,
            )
        cleanup_state["instance"] = instance

        # ── 6. Resolve execution family ────────────────────────
        # Normalize unknown families to generic VLM or LLM path
        _KNOWN_FAMILIES = {
            "Qwen",
            "Florence",
            "Mistral",
            "LLaVA",
            "VLM",
            "LLM (Text-Only)",
        }
        if model_family not in _KNOWN_FAMILIES:
            model_family = "VLM" if model_has_vision else "LLM (Text-Only)"
            log.warning(
                _LOG_PREFIX,
                f"Unknown family '{family_str}' → routing via {model_family}",
                notify=True,
            )

        independent_images = (
            model_has_vision and image_handling == "individual_images" and not use_sequence_media
            and not (magic or photo_faces or photo_outfits)
        )
        stream_disk = frame_source is not None and independent_images
        if frame_source is not None and not use_sequence_media and not stream_disk:
            source_images = materialize_source(frame_source, instance, max_image_side, image_stride)
            flat_images = group_images(source_images, image_handling, task)
        if (
            not use_sequence_media
            and image_handling == "frame_sequence"
            and any(len(item) > 1 for item in flat_images)
            and (not model_has_vision or model_family == "Florence")
        ):
            raise ValueError("This model cannot describe multiple frames together; choose a supported VLM")

        generation_frame_count = _generation_frame_count(task, frame_count, h3_image_count)
        task_definition = TASK_BY_NAME.get(task)

        results = []
        output_images = ignored_images if ignored_images is not None else []
        generation = {
            "instance": instance,
            "model_family": model_family,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "top_p": top_p,
            "top_k": top_k,
            "num_beams": num_beams,
            "do_sample": do_sample,
            "seed": seed,
            "repetition_penalty": repetition_penalty,
            "context_size": context_size,
            "use_few_shot": False,
            "enable_thinking": enable_thinking,
            "min_p": min_p,
            "mirostat": mirostat_int,
            "mirostat_eta": mirostat_eta,
            "mirostat_tau": mirostat_tau,
            "repeat_last_n": repeat_last_n,
            "stop_sequences": stop_list,
        }

        def describe_reference(image, request):
            # The portrait is a short supporting description. Keep the scene's full budget for the footage.
            portrait = {**generation, "max_tokens": min(max_tokens, 512 if enable_thinking else 192)}
            with visual_support_request(True, instruction=appearance.TRAITS), sequence_context(False):
                return _generate_for_family(
                    **portrait,
                    task_name="Direct Chat",
                    user_prompt=request,
                    input_image=prepare_images(image, instance, max_image_side),
                    frame_count=1,
                )[0]

        # Raw tasks see the original pictures first. Never send them through
        # the appearance writer, which has its own prompts and review loop.
        raw_references = ()
        if raw and references:
            raw_references = tuple(prepare_images(ref, instance, max_image_side) for ref in references)
            references = []
        appearance_only = transfer_appearance and not temporal
        if appearance_only:
            if not flat_images or image_grid or image_handling != "individual_images" or multi_task_mode:
                raise ValueError("Transfer appearance requires individual reference images in Frames mode.")
            references = flat_images
        target_traits = ""
        try:
            if transfer_scene and references:
                traits = appearance.scene_reference(
                    references,
                    describe_reference,
                    cache=cls.reference_cache,
                    dynprompt=_unwrap_scalar(getattr(cls.hidden, "dynprompt", None), None),
                    node_id=node_id,
                    model=model,
                    max_image_side=max_image_side,
                )
                if traits:
                    target_traits = next(iter(traits["entries"].values()))
                elif choice == "Text":
                    raise ValueError(
                        "For composed text, supply one reference. Use Scene observation to assign several pictures in the timeline."
                    )
            else:
                traits = appearance.describe(references, describe_reference) if references else None
        finally:
            if references:
                restore_title()
        output_format = "Text"
        if appearance_only:
            descriptions = [traits["entries"][appearance.picture_key(item)] for item in flat_images]
            return io.NodeOutput(LMResult(flat_images, descriptions, traits, timing=timing))

        import comfy.utils  # type: ignore

        if photo_faces or photo_outfits:
            # Read facts independently of the creative writer's seed and sampling controls.
            limit = min(max_tokens, 512 if enable_thinking else 192)
            budget = {**generation, "max_tokens": limit, "do_sample": False, "seed": 0}

            def observe_reference(image, request, instruction):
                frames = len(image) if image is not None else 0
                with visual_support_request(True, instruction=instruction), sequence_context(frames > 1):
                    return _generate_for_family(
                        **budget,
                        task_name="Direct Chat",
                        user_prompt=request,
                        input_image=image,
                        frame_count=max(1, frames),
                    )[0]

            options = (
                model,
                limit,
                context_size,
                enable_thinking,
                repetition_penalty,
                num_beams,
                tuple(stop_list or ()),
            )
            reader = photo_references.Reader(
                observe_reference, instance, max_image_side, node_id, options, task=selected_tasks[-1]
            )
            pairs = photo_references.pair(flat_images, photo_faces, photo_outfits, reader)
            runs = [(user_prompts[0], scene, targets, None) for scene, targets in pairs]
            num_runs = len(runs)
        else:
            if stream_disk:
                num_runs = max(len(user_prompts), source_count)
                prompts = user_prompts + [user_prompts[-1]] * (num_runs - len(user_prompts))
                pictures = disk_images(frame_source, instance, max_image_side, len(user_prompts))
            else:
                prompts, pictures = _align_execution_inputs(user_prompts, flat_images)
                num_runs = len(prompts)
            if independent_images and (stream_disk or flat_images):
                batches = vision_batches(
                    pictures, instance, model_family, count=num_runs, max_side=0 if stream_disk else max_image_side
                )
                register_execution_cleanup(batches.close)
                runs = ((prompt, image, None, ready) for prompt, (image, ready) in zip(prompts, batches, strict=True))
            else:
                runs = ((prompt, image, None, None) for prompt, image in zip(prompts, pictures, strict=True))
        pbar = comfy.utils.ProgressBar(num_runs)

        try:
            for run_idx, (single_prompt, single_img, photo, ready) in enumerate(runs):
                percent = (run_idx * 100) // num_runs
                update_title(f"{initial_title} ({percent}%)")

                original_prompt = single_prompt
                media_evidence = None

                # Prepare input image for generation
                input_image = None
                scene_positions = ()
                omitted_positions = ()
                camera_scale = None
                if magic:
                    # Each reference is prepared once using the task's own size and framing rules.
                    input_image = single_img
                elif ready is not None:
                    input_image = ready
                    selected = (0,)
                elif single_img is not None and model_has_vision and not use_sequence_media:
                    selected = (
                        sampled_positions(len(single_img), image_stride)
                        if frame_source is None
                        else tuple(range(len(single_img)))
                    )
                    selected_image = single_img[list(selected)] if len(selected) != len(single_img) else single_img
                    input_image = (
                        selected_image
                        if photo and not multi_task_mode
                        else prepare_images(selected_image, instance, max_image_side)
                    )
                    if not raw and image_stride > 1 and task not in SCENE_TASK_MODES:
                        positions = (
                            sampled_positions(len(frame_source), image_stride) if frame_source is not None else selected
                        )
                        single_prompt += (
                            "\nOnly these zero-based positions from the supplied frame list are shown, in this order: "
                            + str(list(positions))
                        )
                elif (
                    not use_sequence_media
                    and model_has_vision
                    and not raw_references
                    and task_definition is not None
                    and task_definition.needs_image
                ):
                    log.warning(
                        _LOG_PREFIX,
                        f"No image provided for vision task '{task}'",
                        notify=True,
                    )

                if (task in SCENE_TASK_MODES or scene_json) and input_image is not None:
                    if frame_source is not None:
                        source_positions = sampled_positions(len(frame_source), image_stride)
                        scene_positions = (
                            source_positions
                            if image_handling == "frame_sequence"
                            else (source_positions[min(run_idx, len(source_positions) - 1)],)
                        )
                    else:
                        scene_positions = (
                            selected if image_handling == "frame_sequence" else (min(run_idx, len(flat_images) - 1),)
                        )
                if task in SCENE_TASK_MODES and input_image is not None:
                    input_image, scene_positions, omitted_positions = filter_scene_images(input_image, scene_positions)
                    single_prompt = scene_request_prompt(single_prompt, input_image, scene_positions)
                    if not multi_task_mode:
                        single_prompt, camera_scale = direct_scene_camera(
                            single_prompt, input_image, scene_positions, task, omitted_positions
                        )
                skip_scene_inference = task in SCENE_TASK_MODES and input_image is not None and not len(input_image)
                request_frame_count = len(input_image) if input_image is not None else generation_frame_count

                def generate_visual(
                    prompt,
                    image,
                    logical_count=None,
                    synthesis=False,
                    frame_limit=request_frame_count,
                    *,
                    support=None,
                    source_prompt=original_prompt,
                    photo_profile=None,
                ):
                    if raw_references:
                        frames = () if image is None else (image,) if len(image) == 1 else image.split(1)
                        image = raw_references + frames
                        frame_limit = len(image)
                    _override_token = push_system_prompt_override(system_prompt)
                    try:
                        with (
                            sequence_context(
                                image_handling == "frame_sequence" and (image is not None or synthesis), logical_count
                            ),
                            visual_support_request(support is not None, instruction=support),
                        ):
                            return _generate_with_h3_recovery(
                                **generation,
                                task_name=task,
                                user_prompt=prompt,
                                source_prompt=source_prompt,
                                target_traits=target_traits,
                                input_image=image,
                                frame_count=len(image)
                                if logical_count is not None and image is not None
                                else frame_limit,
                                story_clips=story_clips,
                                image_scenes=image_scenes,
                                photo_profile=photo_profile,
                                h3_story_mode=_should_use_h3_story_mode(
                                    task,
                                    prompt,
                                    system_prompt if has_custom_system_prompt else None,
                                ),
                            )
                    finally:
                        reset_system_prompt_override(_override_token)

                # ── Generate (with system-prompt override if connected) ───
                support = None
                if magic:

                    def generate_caption(system, text, pictures):
                        answer, raw, *_ = _dispatch_generate(
                            **generation,
                            task_name=task,
                            prompt=text,
                            system_prompt=system,
                            input_image=pictures,
                            frame_count=len(pictures or ()),
                            apply_task_template=False,
                        )
                        return raw or answer

                    run_res = magic_prompt.write(
                        task_definition,
                        single_prompt,
                        single_img,
                        faces[min(run_idx, len(faces) - 1)],
                        _unwrap_scalar(magic_ratio, "auto"),
                        generate_caption,
                    )
                    run_data = {}
                elif use_sequence_media:
                    support = render_stage(task_definition, "visual_notes") if not raw and uses_visual_support(task) else None
                    if photo and not multi_task_mode:
                        support = photo.scene_instruction(reader.task)
                    tile_side = grid_tile_side if image_grid else (max_image_side or 1024)
                    if videos:
                        frames = video_frames(
                            single_img, instance, tile_side, video_sample_fps, video_cut_threshold, native=native
                        )
                    else:
                        frames = image_frames(
                            frame_source if frame_source is not None else single_img,
                            instance,
                            tile_side,
                            image_stride,
                            disk=frame_source is not None,
                            seconds=native_video.source_times(frame_source, single_prompt) if native else None,
                        )
                    capacity = (
                        grid_capacity(instance, tile_side, grid_side, grid_frames)
                        if image_grid
                        else frame_count
                        if native
                        else 16
                    )
                    run_res, run_data, media_evidence = analyze_sequence(
                        frames,
                        prompt=single_prompt,
                        task=task,
                        generate=partial(generate_visual, support=support),
                        instance=instance,
                        grid=image_grid,
                        capacity=capacity,
                        grid_side=grid_side,
                        context_size=context_size,
                        max_tokens=max_tokens,
                        native=native,
                        measured=native and (frame_source is not None or measured_video(single_img)),
                    )
                    skip_scene_inference = media_evidence.get("skipped_reason") == "all_black"
                elif skip_scene_inference:
                    run_res, run_data = black_scene_observation(single_prompt, task), {}
                elif photo and not multi_task_mode:
                    profile = photo.profile(reader, input_image)
                    run_res, run_data = generate_visual(original_prompt, None, photo_profile=profile)
                else:
                    if h3_story and input_image is not None:
                        support = render_stage(task_definition, "story_action")
                    elif (
                        not raw and input_image is not None
                        and task_definition.story_clip_format
                        and task_definition.output != "image_prompts"
                        and image_handling != "frame_sequence"
                        and not scene_json
                        and not system_prompt
                        and requests_story(original_prompt)
                    ):
                        action, _ = generate_visual(
                            single_prompt, input_image, support=render_stage(task_definition, "story_action")
                        )
                        if (action or "").strip():
                            single_prompt += f"\n\nStory action to film within the reference constraints:\n{action}"
                    run_res, run_data = generate_visual(single_prompt, input_image, support=support)
                if support:
                    reference_count = media_evidence["image_count"] if media_evidence else len(input_image)
                    if (
                        h3_story
                        and use_sequence_media
                        and story_clips == 1
                        and (not original_prompt.strip() or requests_story(original_prompt))
                    ):
                        draft, _ = generate_visual(
                            supported_prompt(task_definition, original_prompt, run_res, h3_story=True),
                            None,
                            reference_count,
                            synthesis=True,
                            support=render_stage(task_definition, "story_action"),
                        )
                        if (draft or "").strip():
                            run_res += f"\n\nProposed story action:\n{draft}"
                    if photo and not multi_task_mode:
                        profile = photo.profile(reader, None, run_res)
                        run_res, run_data = generate_visual(
                            original_prompt, None, reference_count, synthesis=True, photo_profile=profile
                        )
                    else:
                        run_res, run_data = generate_visual(
                            supported_prompt(task_definition, original_prompt, run_res, h3_story=h3_story),
                            None,
                            reference_count,
                            synthesis=True,
                        )

                # ── Multi-task chaining ─────────────────────────────
                final_task = task
                if multi_task_mode and model_family != "Florence" and not skip_scene_inference:
                    tasks_to_run = selected_references

                    if len(tasks_to_run) > 1:
                        run_res, run_data = _run_multi_task_chain(
                            **generation,
                            tasks_to_run=tasks_to_run,
                            timing=timing,
                            direct_system_prompt=direct_system_prompt,
                            story_clips=story_clips,
                            original_prompt=original_prompt,
                            image_scenes=image_scenes,
                            first_result=run_res,
                            first_data=run_data,
                            frame_count=frame_count,
                            photo_from_caption=partial(photo.profile, reader, None) if photo else None,
                        )
                        final_task = run_data["tasks"][-1]["task"]

                final_definition = selected_tasks[-1] if selected_tasks else None
                if (
                    story_clips > 1
                    and final_definition
                    and final_definition.id == final_task
                    and not final_definition.raw_output
                    and final_definition.story_clip_format
                    and final_definition.output not in {"h3_clips", "image_prompts"}
                ):
                    chained = final_task != task
                    guidance = (
                        video_chain_prompt(original_prompt, run_data["tasks"][-2]["result"])
                        if chained
                        else original_prompt
                    )
                    image_count = (
                        0
                        if chained
                        else (media_evidence["image_count"] if media_evidence else _image_frame_count(input_image))
                    )
                    run_res = _write_video_clips(
                        final_definition,
                        story_clips,
                        guidance,
                        run_res,
                        image_count,
                        bool(image_count and image_handling == "frame_sequence"),
                        generation,
                    )
                story_list = isinstance(run_res, list)
                actual = get_task(final_task)
                choice = resolve(
                    actual,
                    result_format,
                    visual=input_image is not None or media_evidence is not None,
                    multiple=story_list,
                )
                output_format = effective_format(actual, choice)
                caption_json = choice == "Scene caption"
                if choice == "H3" and actual.output == "text":

                    def wrap(text, brief=original_prompt):
                        def correct():
                            return _generate_for_family(
                                **generation,
                                task_name="Direct Chat",
                                user_prompt=brief,
                                input_image=None,
                                frame_count=1,
                            )

                        return complete_h3(correct, brief, lambda value: value, initial=(text, {}))[0]

                    run_res = [wrap(item) for item in run_res] if story_list else wrap(run_res)
                if caption_json:
                    visual_text = (
                        _h3_field_bodies(run_res).get("integrated_multimodal_description")
                        if get_h3_mode(final_task) is not None
                        else None
                    )
                    run_res = scene_caption_response(run_res, single_prompt, final_task, visual_text)
                if input_image is not None and (
                    task in SCENE_TASK_MODES
                    and (not multi_task_mode or skip_scene_inference)
                    # Legacy video transports may apply their own tail-frame cap.
                    # Only publish measured positions when the sent set is known.
                    or caption_json
                ):
                    run_res, original_camera = reconcile_camera_response(run_res, camera_scale)
                    camera_window = (
                        {"positions": list(scene_positions), "frame_scale_evidence": camera_scale, **original_camera}
                        if camera_scale
                        else None
                    )
                    run_res = attach_input_evidence(
                        run_res,
                        positions=scene_positions,
                        image=input_image,
                        handling=image_handling,
                        longest_side=max_image_side,
                        every_nth=image_stride,
                        omitted_positions=omitted_positions,
                        camera_window=camera_window,
                    )
                if media_evidence is not None and (caption_json or final_task in SCENE_TASK_MODES):
                    run_res = attach_sequence_evidence(
                        run_res,
                        media_evidence,
                        longest_side=grid_side if image_grid else max_image_side,
                        every_nth=1 if videos else image_stride,
                    )
                if (caption_json or actual.output == "scene") and not story_list:
                    try:
                        job, _ = json.JSONDecoder().raw_decode(original_prompt.lstrip())
                    except ValueError:
                        job = None
                    record = json.loads(run_res)
                    if transfer_scene and actual.handler == "scene_transfer":
                        if traits:
                            record["target_image_key"] = next(iter(traits["entries"]))
                            if skip_scene_inference:
                                record["target_prompt"] = record["performance_prompt"]
                        elif not references:
                            # An explicit motion-only request must also skip the timeline's appearance writer.
                            record["target_image_key"] = ""
                    record["job_context"] = isinstance(job, dict) and all(
                        type(job.get(key)) is int for key in ("scene_id", "window_id")
                    )
                    run_res = json.dumps(record, ensure_ascii=False)
                if choice == "Text":
                    run_res = [as_text(actual, item) for item in run_res] if story_list else as_text(actual, run_res)
                if (
                    traits
                    and not actual.raw_output
                    and not transfer_scene
                    and not caption_json
                    and (choice == "Text" or actual.output == "text" and choice == DEFAULT)
                ):
                    if len(traits["entries"]) != 1:
                        raise ValueError(
                            "For composed text, supply one reference. Use Scene observation and assign multiple pictures in the timeline."
                        )
                    identity = next(iter(traits["entries"].values()))
                    run_res = [identity + " " + item for item in run_res] if story_list else identity + " " + run_res
                if story_list:
                    if (
                        actual.output != "image_prompts"
                        and image_handling == "individual_images"
                        and input_image is not None
                        and frame_source is None
                    ):
                        image_source = (min(run_idx, len(flat_images) - 1), len(flat_images))
                        run_res = [StoryClipPrompt(text, image_source) for text in run_res]
                    results.extend(run_res)
                else:
                    results.append(run_res)
                # Keep output_image passthrough matching input image layout
                img_out = single_img if single_img is not None else torch.zeros((1, 64, 64, 3))
                if ignored_images is None and frame_source is None and not videos:
                    output_images.append(img_out)
                pbar.update(1)
        finally:
            restore_title()

        elapsed = time.time() - start_time
        log.msg(_LOG_PREFIX, f"Done ({elapsed:.1f}s) — {sum(len(r) for r in results)} chars")

        check_cancelled()
        output = io.NodeOutput(LMResult(output_images, results, traits, output_format, timing))
        if not cls.standalone:
            return output

        # ── 11. Persist-on-execute: save changed defaults ──────
        # Only persist sampling params when Use Advanced is ON — otherwise the
        # gated defaults would overwrite the user's saved tuning.
        if use_advanced:
            _persist_defaults(
                context_size=context_size,
                device=device,
                temperature=temperature,
                top_p=top_p,
                top_k=top_k,
                num_beams=num_beams,
                do_sample=do_sample,
                repetition_penalty=repetition_penalty,
                frame_count=frame_count,
                use_torch_compile=use_torch_compile,
                min_p=min_p,
                mirostat=mirostat,
                mirostat_eta=mirostat_eta,
                mirostat_tau=mirostat_tau,
                repeat_last_n=repeat_last_n,
                stop_sequences=stop_sequences,
            )
        else:
            _persist_defaults(
                context_size=context_size,
                device=device,
                frame_count=frame_count,
                use_torch_compile=use_torch_compile,
            )

        return output


# ============================================================================
# Persist-on-Execute
# ============================================================================


def _persist_defaults(**kwargs):
    # Compare current values against stored defaults and save changes.
    defaults = load_defaults()
    updates = {}
    for key, value in kwargs.items():
        if defaults.get(key) != value:
            updates[key] = value
    if updates:
        save_defaults(updates)
