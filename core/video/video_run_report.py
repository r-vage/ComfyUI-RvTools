# Model choices recorded for reference when reopening a video run.
import json

from ..scene.scene_images import scene_image_report
from . import ltx_timeline as ltx
from . import studio_clips
from .video_run import _contained_file, media_root
from .video_scene_transitions import transition_report
from .video_source_guidance import (
    FINAL_SOUNDTRACK,
    H3_REFERENCES,
    H3_VIDEO,
    LTX_VIDEO,
    is_guided,
)
from .video_timeline import (
    FRAME_PLAN_MODELS,
    MODEL_BRANCH,
    MODELS,
    NATIVE_SOURCE_AUDIO,
    shot_group_report,
)
from .video_timeline_settings import LOADER_PANEL, SETTINGS_ID, selected_preset

_LOADER = "Smart Model Loader [RvTools]"
_ROLE = "RvTools.videoRunLoader"


def checkpoint_family(checkpoint):
    if studio_clips.is_studio_clip(checkpoint.get("plan")):
        return checkpoint["plan"]["family"]
    if is_guided(checkpoint.get("plan")):
        return checkpoint["plan"]["family"]
    if checkpoint.get("kind") == "clips":
        metadata = (checkpoint.get("plan") or {}).get("source_metadata") or {}
        return NATIVE_SOURCE_AUDIO if metadata.get("native_source_audio") else MODELS[0]
    plan = checkpoint.get("plan")
    return FRAME_PLAN_MODELS.get(plan.get("kind"), "") if isinstance(plan, dict) else ""


def _label(value):
    return " ".join(value.splitlines()).strip()[:1024] if isinstance(value, str) else ""


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _preset_input(prompt, settings_link, family):
    # Earlier unified workflows supplied the template through a family selector.
    def source(link):
        if isinstance(link, list) and len(link) == 2 and link[1] == 0:
            return _mapping(prompt.get(str(link[0])))
        return {}

    settings = source(settings_link)
    if settings.get("class_type") != "Smart Model Loader Settings [RvTools]":
        return ""
    template = _mapping(settings.get("inputs")).get("template")
    node = source(template)
    if node.get("class_type") == "Video Timeline Select [RvTools]" and family in MODEL_BRANCH:
        branch = MODEL_BRANCH[family]
        template = _mapping(node.get("inputs")).get(branch)
        node = source(template)
    if node.get("class_type") == "PrimitiveString":
        template = _mapping(node.get("inputs")).get("value")
    return "" if template == "(inherit)" else _label(template)


def workflow_loader(workflow, prompt, family):
    nodes = _mapping(workflow).get("nodes")
    prompt = _mapping(prompt)
    panels = {str(n["id"]): n for n in nodes if isinstance(n, dict) and "id" in n
              and n.get("type") == _LOADER and n.get("mode", 0) == 0} if isinstance(nodes, list) else {}
    submitted = {str(k): n for k, n in prompt.items() if isinstance(n, dict) and n.get("class_type") == _LOADER}
    marked = [key for key, panel in panels.items() if _mapping(panel.get("properties")).get(_ROLE)]
    eligible = list(submitted) if prompt else list(panels)
    # The preceding workflow named the shared loader but did not mark its role.
    if not marked:
        marked = [key for key, panel in panels.items() if panel.get("title") == "Shared video model loader"]
    choices = [key for key in eligible if key in marked] if marked else eligible
    if len(choices) != 1:
        return {}
    key = choices[0]
    panel = panels.get(key, {})
    inputs = _mapping(submitted.get(key, {}).get("inputs"))
    if "pipe_opt" in inputs:
        link = inputs["pipe_opt"]
        source = _mapping(prompt.get(str(link[0]))) if isinstance(link, list) and len(link) == 2 else {}
        if source.get("class_type") == SETTINGS_ID and link[1] == 3:
            preset = selected_preset(family, _mapping(source.get("inputs")))
            if preset != LOADER_PANEL:
                return {"preset": _label(preset)}
        else:
            preset = _preset_input(prompt, link, family)
            return {"preset": preset} if preset else {}
    sockets = panel.get("inputs")
    if key not in submitted and isinstance(sockets, list) and any(
            _mapping(s).get("name") == "pipe_opt" and s.get("link") is not None for s in sockets):
        return {}
    properties = _mapping(panel.get("properties"))
    editor = _mapping(properties.get("rvtoolsModels", properties.get("smartModelLoaderV2")))
    preset = _label(editor.get("presetName"))
    configuration = inputs.get("configuration") or _mapping(panel.get("widgets_values_named")).get("configuration")
    widgets = panel.get("widgets_values")
    if configuration is None and isinstance(widgets, list) and widgets:
        configuration = widgets[0]
    try:
        model = _label(json.loads(configuration)["model"]["resource"]["name"])
    except (KeyError, TypeError, ValueError, RecursionError):
        model = ""
    return {k: v for k, v in (("preset", preset), ("model", model)) if v}


def _document(root, manifest, key):
    if not manifest.get(key):
        return {}
    path = _contained_file(root, manifest[key])
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("Saved report metadata exceeds 32 MiB.")
    with path.open(encoding="utf-8") as stream:
        data = json.load(stream)
    return data if isinstance(data, dict) else {}


def saved_loader(root, manifest, checkpoint):
    recorded = checkpoint.get("video_loader")
    if isinstance(recorded, dict):
        return {k: value for k in ("preset", "model") if (value := _label(recorded.get(k)))}
    # Optional archives in older runs can be absent. Media remains usable.
    def archive(key):
        try:
            return _document(root, manifest, key)
        except (OSError, ValueError, TypeError, RecursionError):
            return {}

    # Archived source graphs are read only for reporting. Never queue or rewrite a stored graph.
    workflow = archive("workflow")
    prompt = archive("prompt")
    names = {
        "Smart Model Loader [SML2]": _LOADER,
        "Smart Model Loader Settings [SML2]": "Smart Model Loader Settings [RvTools]",
        "Video Timeline Select [Eclipse Advanced]": "Video Timeline Select [RvTools]",
        "Video Timeline Settings [Eclipse Advanced]": SETTINGS_ID,
    }
    panels = workflow.get("nodes")
    for panel in panels if isinstance(panels, list) else ():
        if isinstance(panel, dict) and panel.get("type") == "Smart Model Loader [SML2]":
            panel["type"] = _LOADER
            props = _mapping(panel.get("properties"))
            if props.get("EclipseAdvanced.videoRunLoader") or props.get("EclipseNova.videoRunLoader"):
                props[_ROLE] = True
    for node in prompt.values():
        if isinstance(node, dict) and isinstance(node.get("class_type"), str):
            node["class_type"] = names.get(node["class_type"], node["class_type"])
    return workflow_loader(workflow, prompt, checkpoint_family(checkpoint))


def settings_text(root, manifest, checkpoint, *, loader=None):
    if loader is None:
        loader = saved_loader(root, manifest, checkpoint)
    lines = [f"Video task · {checkpoint_family(checkpoint) or 'Not recorded'}",
             f"Loader preset · {loader.get('preset') or 'Not recorded'}",
             f"Model file · {loader.get('model') or 'Not recorded'}"]
    metadata = _mapping(_mapping(checkpoint.get("plan")).get("source_metadata"))
    plan = checkpoint.get("plan")
    if studio_clips.is_studio_clip(plan) and not ltx.is_ltx(plan):
        lines.append(f"Wan guidance · {plan['settings']['mode']} · {plan['fps']} fps")
    elif ltx.is_ltx(plan):
        lines.append(f"LTX guidance · {plan['settings']['mode']} · {plan['settings']['upscaler'] or 'Single pass'}")
    elif is_guided(plan):
        settings = plan["settings"]
        strength = "" if settings["guide"] in H3_REFERENCES else f" · strength {settings['strength']:g}"
        lines.append(f"Source guidance · {settings['guide']}{strength} · up to {settings['part_seconds']:g} s per render")
        if settings.get("prepared_guide"):
            lines.append(f"Prepared guide · {settings['prepared_guide']}")
        lines.append(f"Audio mode · {settings.get('audio_mode', FINAL_SOUNDTRACK)}")
        if plan["family"] == LTX_VIDEO:
            lines.append(f"Control LoRA · {settings['ltx_lora']}")
        elif plan["family"] == H3_VIDEO and settings["guide"] not in H3_REFERENCES:
            lines.append(f"Control patch · {settings['h3_patch']}")
    if images := scene_image_report(metadata):
        lines.append(images)
    if isinstance(timing := metadata.get("shot_timing_report"), str) and timing:
        lines.append(timing)
    if groups := shot_group_report(metadata):
        lines.append(groups)
    if transitions := transition_report(metadata):
        lines.append(transitions)
    return "\n".join(lines)


def preview_run_report(path):
    from ..storage.json_store import read_json_object

    manifest = read_json_object(path)
    if manifest.get("format") != "eclipse_video_run" or manifest.get("version") != 1:
        raise ValueError("Unsupported saved video run format.")
    root = media_root(path.parent, manifest)
    checkpoint = _document(root, manifest, "checkpoint")
    settings = settings_text(root, manifest, checkpoint)
    parts = len(manifest["chunks"])
    frames = manifest["frame_count"]
    frame_progress = f"{frames} / {manifest['total_frames']}" if manifest.get("total_frames") else str(frames)
    part_progress = f"{parts} / {manifest['total_parts']}" if manifest.get("total_parts") else str(parts)
    return (f"{settings}\n\n{manifest['width']}×{manifest['height']} at {manifest['fps']:g} FPS\n"
            f"Saved frames · {frame_progress}\nSaved parts · {part_progress}")
