"""Model-dependent Creator controls. Loader templates stay on Smart Model Loader."""
from copy import deepcopy
import math

from . import ltx_timeline as ltx
from . import studio_clips, wan_native as wan
from .minimax_h3_segment_plan import is_h3_frame_count
from .video_source_guidance import (
    AUDIO_MODELS, AUDIO_MODES, AUTO_FILE, GUIDED_MODELS, GUIDE_TYPES, H3_REFERENCES, H3_VIDEO,
    LOADED_LORA, SCAIL, SCAIL_POSES, VACE_REFERENCES, WAN_DEPTH, WAN_GUIDES, guide_settings, wan_guide_options,
)
from .video_timeline import (
    GUIDES, MAX_GROUP_SECONDS, MIN_GROUP_SECONDS, MODELS, NATIVE_MODES, SHOT_MODES, TIMELINE_MODELS, timeline_fps,
)


CONTROLS = {
    "model": TIMELINE_MODELS[0], "guidance": GUIDES[0], "shot_mode": SHOT_MODES[0],
    "max_group_seconds": MAX_GROUP_SECONDS, "h3_capacity": 362, "wan_context": 81,
    "wan_overlap": 9, "opening_warmup": 0., "warmup": 0.,
}
MOTION = {"guide": GUIDE_TYPES[0], "part_seconds": 5., "strength": 1., "audio_mode": AUDIO_MODES[0],
          "h3_patch": AUTO_FILE, "ltx_lora": AUTO_FILE}
H3_FAMILIES = (*NATIVE_MODES, MODELS[1], H3_VIDEO)
STUDIO_H3_SECONDS = 10


def planning_settings(raw, *, studio=False):
    """Keep inactive families' drafts independent, including their control adapters."""
    if not isinstance(raw, dict) or not isinstance(raw.get("motion", {}), dict):
        raise ValueError("Invalid Creator planning settings.")
    values = {k: raw.get(k, v) for k, v in CONTROLS.items()}
    if "h3_anti_drift" in raw:
        if type(raw["h3_anti_drift"]) is not bool:
            raise ValueError("H3 anti-drift must be on or off.")
        values["h3_anti_drift"] = raw["h3_anti_drift"]
    if (values["model"] not in (*TIMELINE_MODELS, *studio_clips.FPS) or values["guidance"] not in GUIDES
            or values["shot_mode"] not in SHOT_MODES):
        raise ValueError("Choose a supported video family, image guidance and shot mode.")
    for key, low, high in (("max_group_seconds", MIN_GROUP_SECONDS, MAX_GROUP_SECONDS),
                           ("opening_warmup", 0, 10), ("warmup", 0, 10),
                           ("h3_capacity", 124, 362), ("wan_context", 5, 4097), ("wan_overlap", 1, 33)):
        value = values[key]
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError(f"Choose {key.replace('_', ' ')} between {low} and {high}.")
        if key in ("h3_capacity", "wan_context", "wan_overlap"):
            if int(value) != value:
                raise ValueError(f"Choose a whole number for {key.replace('_', ' ')}.")
            values[key] = int(value)
    if not is_h3_frame_count(values["h3_capacity"]) or values["wan_context"] % 4 != 1:
        raise ValueError("Use H3 capacity steps of 17 starting at 124 and WAN context steps of 4 starting at 5.")
    if values["model"] == ltx.FAMILY or ltx.DEFAULTS.keys() & raw.keys():
        values.update(ltx.controls(raw))
    if values["model"] in wan.FPS or wan.DEFAULTS.keys() & raw.keys():
        values.update(wan.controls(raw))
    values["motion"] = {}
    for model in GUIDED_MODELS:
        if not studio and model == WAN_DEPTH and model not in raw.get("motion", {}) and values["model"] != model:
            continue
        saved = raw.get("motion", {}).get(model, {})
        if not isinstance(saved, dict):
            raise ValueError("Invalid motion guide settings.")
        motion = {k: saved.get(k, v) for k, v in MOTION.items()}
        if studio or model == values["model"] or WAN_GUIDES.get(model, {}).keys() & saved.keys():
            motion.update(wan_guide_options(model, saved))
        for key in ("match_fps", "source_warmup"):
            if (studio or key in saved) and (key == "match_fps" or model == H3_VIDEO):
                motion[key] = saved.get(key, True)
                if type(motion[key]) is not bool:
                    raise ValueError(f"{key.replace('_', ' ')} must be on or off.")
        if studio and model == H3_VIDEO and "part_seconds" not in saved:
            motion["part_seconds"] = STUDIO_H3_SECONDS
        if any(not isinstance(motion[k], str) for k in ("h3_patch", "ltx_lora")) or any(
                type(motion[k]) not in (int, float) or not math.isfinite(motion[k]) for k in ("part_seconds", "strength")):
            raise ValueError("Choose a valid source guide, strength and part duration.")
        guide_settings(model, motion)
        values["motion"][model] = motion
    return values


def saved_planning(state, run):
    values = deepcopy(state.get("planning", {}))
    values.update(run["controls"], model=run["family"])
    if guide := run.get("source_guidance"):
        values.setdefault("motion", {})[run["family"]] = guide
    return planning_settings(values)


def planning_spec(*, studio=False):
    import folder_paths

    guides = {model: [g for g in GUIDE_TYPES if model == H3_VIDEO or g not in H3_REFERENCES]
              for model in GUIDED_MODELS}
    guides[SCAIL] = ["Automatic", "Pose", "Prepared control video"]
    defaults = planning_settings({}, studio=studio)
    fps = {m: timeline_fps(m) for m in TIMELINE_MODELS}
    extra = {}
    if studio:
        guides[WAN_DEPTH] = ["Automatic", "Depth", "Prepared control video"]
        extra.update(vaceReferences=VACE_REFERENCES, scailPoses=SCAIL_POSES,
                     depthModels=[AUTO_FILE, *wan.files("controlnet", "depth")])
        fps.update(studio_clips.FPS)
        vision = [f for f in folder_paths.get_filename_list("clip_vision") if f.endswith(".safetensors")]
        defaults.update(wan.DEFAULTS, wan_vision=next((f for f in vision if f.endswith(wan.VISION)), wan.VISION))
        extra.update(wanVision=vision, wanModels=[wan.CONNECTED, *wan.files("diffusion_models", "wan")],
                     wanClips=wan.files("text_encoders", "umt5"), wanVaes=wan.files("vae", "wan"),
                     wanSampler=wan.SAMPLER, wanFamilies={
            family: {"mode": wan.mode_key(family), "vae": wan.vae_key(family),
                     "dual": family == wan.DUAL, "vision": family == wan.WAN21,
                     "samplerKeys": wan.sampler_keys(family),
                     "schedules": {mode: wan.presets(family, mode) for mode in wan.modes(family)}}
            for family in wan.FPS})
        files = [f for f in folder_paths.get_filename_list("latent_upscale_models")
                 if f.endswith(".safetensors") and "spatial" in f.lower() and "ltx" in f.lower() and "2.5" in f]
        selected = next((f for f in files if f.endswith(ltx.UPSCALER)), ltx.UPSCALER)
        defaults.update(ltx.DEFAULTS, ltx_upscaler=selected)
        extra.update(ltxModes=list(ltx.MODES), ltxUpscalers=files)
    else:
        guides.pop(WAN_DEPTH)
        fps.pop(WAN_DEPTH)
    return {"defaults": defaults, "fps": fps, **extra,
            "guidance": list(GUIDES), "shotModes": list(SHOT_MODES), "guides": guides,
            "audioModels": list(AUDIO_MODELS), "audioModes": list(AUDIO_MODES),
            "patches": [AUTO_FILE, *folder_paths.get_filename_list("model_patches")],
            "loras": [AUTO_FILE, LOADED_LORA, *folder_paths.get_filename_list("loras")]}
