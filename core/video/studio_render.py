"""One Studio part, using the same conditioning, sampler and retention rules as Video Loop."""
from functools import partial

from ..sampling.advanced_sampler import sample_stages, second_stage_schedule
from ..sampling.sampler_configuration import (
    advanced_pipe_settings, default_configuration, editor_spec, sampler_fields, validate_sampler_fields,
)
from ..sampling.sampler_execution import sample_advanced
from . import h3_anti_drift, h3_keystone
from . import ltx_timeline as ltx
from . import wan_native
from .frame_timeline import append_frames
from .minimax_h3_clips import clip_at, clip_conditioning
from .minimax_h3_prompts import segment_prompt
from .minimax_h3_segmented_conditioning import encode_segment
from .minimax_h3_segmented_step import resolve_segment
from .video_clip_append import append_video_clip
from .video_guided_conditioning import guided_conditioning_models, guided_decode
from .video_run import save_frame_run
from .video_source_guidance import H3_VIDEO, WAN_GUIDES
from .video_timeline import MODEL_BRANCH, model_path
from .wan_motion_context import condition_speech, motion_context
from .wan_timeline import part_overlap, resolve_wan_part, wan_parts

DEFAULT_SAMPLER = {
    **wan_native.SAMPLER,
    "guided_shift": 0.,
    "seed": "0", "increment": True, "pipe": True, "preview": True,
    "steps": 8, "cfg": 1., "sampler_name": "euler", "scheduler": "beta", "denoise": 1.,
    "two_stage": False, "start_step": 0, "end_step": 4, "second_start": 4, "second_end": 8,
    "second_steps": 8, "second_cfg": 1., "second_sampler_name": "euler", "second_scheduler": "beta",
    "second_denoise": 1., "seed_offset": 0, "second_add_noise": False, "leftover_noise": True,
}


def render_resources(inputs):
    """Resolve each model independently. The primary pipe owns the encoder, VAEs and sampler."""
    from ..models.diffusion.lora_stack import applied_loras

    first = inputs.get("model_pipe") or {}
    second = inputs.get("model_2_pipe") or {}
    resources = dict(first)
    loader = {}
    for pipe, socket, suffix in ((first, "patched_model", ""), (second, "patched_model_2", "_2")):
        model = pipe.get("model")
        override = inputs.get(socket)
        if override is not None and override is not model:
            model = override
            loader["patched" + suffix] = True
        resources["model" + suffix] = model
        for field, label in (("model_name", "model"), ("lora_names", "loras")):
            if isinstance(pipe.get(field), str) and pipe[field]:
                loader[label + suffix] = pipe[field]
        if stack := applied_loras(model):
            inline = loader.get("loras" + suffix, "")
            if inline != stack:
                loader["loras" + suffix] = f"{inline} {stack}".strip()
    if isinstance(first.get("vae_name"), str):
        loader["vae"] = first["vae_name"]
    for key in ("infinitetalk_patch", "audio_encoder", "audio_vae"):
        if inputs.get(key) is not None:
            resources[key] = inputs[key]
    return resources, loader


def settings_for(sampler, resources, family, plan=None):
    result = {**DEFAULT_SAMPLER, **sampler}
    if family not in WAN_GUIDES:
        result.pop("guided_shift")
    elif type(result["guided_shift"]) not in (int, float) or not 0 <= result["guided_shift"] <= 100:
        raise ValueError("Choose a sampling shift from 0 to 100. Zero keeps the connected model shift.")
    if family == ltx.FAMILY:
        # Native LTX uses the template's manual sigma sequences, independent of the loader.
        return {key: result[key] for key in ("seed", "increment", "preview")}
    if family in wan_native.FPS:
        if family == wan_native.DUAL:
            if resources.get("model_2") is None or resources.get("model_2") is resources.get("model"):
                raise ValueError("Select Low-noise model in Project → Model & size or connect model_2_pipe or patched_model_2.")
        else:
            result.pop("wan_low")
        wan_native.sampler(result, family, plan["settings"]["mode"])
    else:
        for key in wan_native.SAMPLER:
            if family in WAN_GUIDES and key == "wan_negative":
                continue
            result.pop(key)
        if result["pipe"]:
            pipe = advanced_pipe_settings(resources, result["two_stage"])
            for key in ("sampler_name", "scheduler", "steps", "cfg", "denoise"):
                if pipe.get(key) is not None:
                    result[key] = pipe[key]
    if MODEL_BRANCH[family] in ("native", "segmented") or family == H3_VIDEO:
        result.update(cfg=1., second_cfg=1.)
    fields = editor_spec("advanced")["fields"]
    validate_sampler_fields({k: v for k, v in result.items() if k in fields}, fields)
    if result["two_stage"]:
        for prefix, start, end in (("", "start_step", "end_step"), ("second_", "second_start", "second_end")):
            if not (prefix and result[start] == result[end]) and not result[start] < result[end] <= result[prefix + "steps"]:
                raise ValueError("Check both sampler ranges. Start must precede Stop within the stage step count.")
    return result


def _segmented(data, index, previous, clip, vae, audio_vae, *, held_context=False):
    import torch
    from comfy_extras.nodes_lt import LTXVConcatAVLatent
    from comfy_extras.nodes_minimax_h3 import EmptyMiniMaxH3LatentAV, MiniMaxH3AddGuide

    (sound, tail, continued, image, has_start, first, last, has_last, endpoint, length,
     crop, keep, prompt, family, size) = resolve_segment(
        data.plan, index, data.conditioning_audio, data.images, timeline=previous, audio_vae=audio_vae,
        held_context=held_context).result
    positive, = encode_segment(
        clip, vae, data.prompts, prompt, family, image, has_start, first, has_last, endpoint,
        data.width, data.height, size, last, data.plan, index, data.visual_condition_strength,
        data.first_part_prompt).result
    latent, = EmptyMiniMaxH3LatentAV.execute(data.width, data.height, length).result
    positive, = MiniMaxH3AddGuide.execute(positive, latent, 0, audio_vae=audio_vae, audio=sound).result
    # Reuse the fitted audio guide as the fixed stream, just as native H3 does.
    encoded = positive[0][1]["minimax_keyframes"][-1]["audio_latent"]
    if continued and not held_context:
        positive, = MiniMaxH3AddGuide.execute(positive, latent, 0, vae=vae, image=tail).result
    fixed = {"samples": encoded, "noise_mask": torch.zeros_like(encoded)}
    joint, = LTXVConcatAVLatent.execute(latent, fixed).result
    return positive, joint, crop, keep


def _wan(data, index, previous, resources, second=None):
    from nodes import ConditioningZeroOut

    plan, clip = data.plan, resources["clip"]
    image, tail, keep, crop, offset = resolve_wan_part(plan, index, data.images, previous)
    part = wan_parts(plan)[index]
    count = part_overlap(part, plan["overlap_frames"])
    text = segment_prompt("", part["image_index"], plan=plan, task=part)
    positive = clip.encode_from_tokens_scheduled(clip.tokenize(text))
    negative, = ConditioningZeroOut().zero_out(positive)
    if "speech" not in resources:
        from comfy_extras.nodes_audio_encoder import AudioEncoderEncode

        resources["speech"], = AudioEncoderEncode.execute(resources["audio_encoder"], data.conditioning_audio).result
    inputs = dict(
        mode={"mode": "single_speaker"}, model_patch=resources["infinitetalk_patch"],
        positive=positive, negative=negative, vae=resources["vae"], audio_encoder_output_1=resources["speech"],
        start_image=image, previous_frames=motion_context(tail, count, offset) if tail is not None else None,
        width=data.width, height=data.height, length=plan["context_length"], motion_frame_count=count,
        audio_scale=1.)
    model, positive, negative, latent, _ = condition_speech(model=resources["model"], **inputs).result
    if second is not None:
        # InfiniteTalk installs audio embeddings, a wrapper and attention patches on each clone.
        second = condition_speech(model=second, **inputs).result[0]
    return model, second, positive, negative, latent, crop, keep


def decode_part(data, index, previous, resources, settings, seed, *, context=None, storage=None):
    from nodes import VAEDecode

    family = model_path(data.plan)
    branch = MODEL_BRANCH[family]
    required = ["model", "clip", "vae"]
    if branch == "wan":
        required += ["infinitetalk_patch", "audio_encoder"]
    if branch in ("segmented", "native", "ltx") or family in (H3_VIDEO, "LTX Union Control"):
        required.append("audio_vae")
    for key in required:
        if resources.get(key) is None:
            raise ValueError(f"{family} requires {key}. Check Studio Inputs and the Smart Model Loader.")
    if family == ltx.FAMILY:
        from .ltx_render import render

        return render(data, index, previous, resources, settings["preview"], seed)
    params = default_configuration("advanced")["parameters"]
    params.update({k: v for k, v in settings.items() if k in params}, latent_upscale=False,
                  preview_mode="Preview" if settings["preview"] else "None", allow_overwrite=False)
    clip, vae, audio_vae = resources["clip"], resources["vae"], resources.get("audio_vae")
    model = resources["model"]
    negative = decoding = None
    second = resources.get("model_2")
    # Decide before conditioning clones the primary. A shared input must use
    # that conditioned clone for both stages, even when supplied on both pipes.
    if second is model or not params["two_stage"] or second_stage_schedule(params)[1] <= 0:
        second = None
    protect = branch in ("native", "segmented") and h3_anti_drift.enabled(data.plan)
    anchor = h3_anti_drift.anchor_index(data.plan, index) if protect else index
    held = anchor < index
    if branch == "native":
        positive, latent, keep, _ = clip_conditioning(
            data.plan, index, clip, vae, data.width, data.height, 0, data.reference_mode, data.images, audio_vae,
            previous, held_context=held)
        crop = clip_at(data.plan, index).crop_start
        decoding = {"family": H3_VIDEO, "trim": 0}
    elif branch == "segmented":
        positive, latent, crop, keep = _segmented(data, index, previous, clip, vae, audio_vae, held_context=held)
    elif branch == "wan_native":
        from .wan_render import condition

        model, second, positive, negative, latent, crop, keep = condition(data, index, previous, resources, settings)
    elif branch == "wan":
        model, second, positive, negative, latent, crop, keep = _wan(data, index, previous, resources, second)
    else:
        plan = {**data.plan, "motion_source": data.source_video, "conditioning_audio": data.conditioning_audio}
        if family in WAN_GUIDES:
            plan["settings"] = {**plan["settings"], "negative": settings.get("wan_negative", "")}
            if shift := settings.get("guided_shift"):
                from comfy_extras.nodes_model_advanced import ModelSamplingSD3

                model = ModelSamplingSD3().patch(model, shift)[0]
                if second is not None:
                    second = ModelSamplingSD3().patch(second, shift)[0]
        positive, latent, crop, keep, model, second, negative, decoding = guided_conditioning_models(
            plan, index, model, clip, vae, data.width, data.height, data.images, audio_vae, previous, second, resources)
    if held:
        latent = h3_anti_drift.protect(latent, previous, index, anchor)
        model = h3_keystone.patch(model)
        if second is not None:
            second = h3_keystone.patch(second)
    samples = sample_advanced(
        **{k: params[k] for k in sampler_fields(settings=False)}, seed=seed, model=model, vae=vae,
        positive=positive, negative=negative, latent=latent, decode=False, positive_only=negative is None,
        sampling_function=partial(sample_stages, parameters=params, model_2=second)).result[5]
    if branch == "wan_native":
        from .wan_render import decode

        return decode(data, index, vae, samples, crop, keep)
    # H3 samples a joint latent. With both global sound fields at N/A, decode only the picture.
    if decoding and settings.get("decode_audio", True):
        images, audio = guided_decode(samples, vae, decoding, audio_vae)
    else:
        images, audio = VAEDecode().decode(vae, samples)[0], None
    if protect and context is not None:
        context.update(h3_anti_drift.capture(samples, images, crop, keep, vae, storage, fresh=not held))
    return images, audio, crop, keep


def append_part(data, index, previous, resources, settings, seed, storage):
    context = {}
    options = {"context": context, "storage": storage} if h3_anti_drift.enabled(data.plan) else {}
    frames, sound, crop, keep = decode_part(data, index, previous, resources, settings, seed, **options)
    if MODEL_BRANCH[model_path(data.plan)] in ("native", "guided", "ltx", "wan_native"):
        timeline = append_video_clip(frames, keep, data.fps, sound, previous, data.audio, storage,
                                     generation_seed=seed, crop_start=crop)
    else:
        if crop < 0 or keep < 1 or crop + keep > len(frames):
            raise ValueError("The decoded video is shorter than the planned crop.")
        timeline = append_frames(frames[crop:crop + keep], data.fps, previous, storage=storage, generation_seed=seed)
        save_frame_run(timeline, data.audio)
    h3_anti_drift.save(timeline, index, context)
    return timeline
