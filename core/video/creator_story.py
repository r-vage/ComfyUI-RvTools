"""Recover editable story inputs from the archived API prompt without executing its graph."""
import json

from .creator_state import edges
from .minimax_h3_prompts import apply_native_sound, generation_prompt, native_sound_direction
from .minimax_h3_segment_plan import is_h3_frame_count
from .video_run_report import _document
from .video_timeline import MAX_GROUP_SECONDS, MIN_GROUP_SECONDS, SHOT_MODES


def _role(node):
    name = node.get("class_type") if isinstance(node, dict) else None
    return name.partition(" [")[0] if isinstance(name, str) else ""


def _inputs(node):
    fields = node.get("inputs") if isinstance(node, dict) else None
    return fields if isinstance(fields, dict) else {}


def _source(graph, value):
    # Gates can relay an input even when the archived workflow was in Resume
    # mode. Bound the walk in case a hand-edited graph contains a cycle.
    for _ in range(8):
        if isinstance(value, str):
            return "literal", 0, {"text": value}
        if not isinstance(value, list) or len(value) != 2 or not isinstance(value[0], (str, int)):
            break
        node = graph.get(str(value[0]))
        fields = _inputs(node)
        role = _role(node)
        if role == "Video Run Gate" and value[1] == 0:
            value = fields.get("value")
            continue
        return role, value[1], fields
    return "", None, {}


def _text(graph, value):
    role, slot, fields = _source(graph, value)
    if role == "literal":
        return fields["text"]
    if (role, slot) not in (("String Multiline", 0), ("Wildcard Processor", 1)):
        return ""
    config = fields.get("configuration")
    if isinstance(config, str):
        config = json.loads(config)
    if not isinstance(config, dict):
        return ""
    if role == "String Multiline":
        value = config.get("text")
    else:
        # Read the saved expansion. Evaluating wildcards could produce a different list.
        texts = config.get("texts")
        value = texts.get("result") if isinstance(texts, dict) else None
    return value if isinstance(value, str) else ""


def _brief(graph, link):
    # A graph can contain several unused writers, lyric inputs and analysis
    # tasks. Only the story writer feeding this planner identifies a brief.
    role, slot, writer = _source(graph, link)
    if (role, slot) != ("Smart LM Loader", 1):
        return ""
    role, slot, pipe = _source(graph, writer.get("pipe_opt"))
    if (role, slot) != ("Smart LM Prompt Pipe", 0) or not pipe.get("story_clips"):
        return ""
    return _text(graph, pipe.get("user_prompt"))


def _ordered(graph, key, planner, shots):
    source = _text(graph, planner.get("scene_prompts"))
    lines = [line.strip() for line in source.splitlines() if line.strip()]
    if not lines or len(lines) != len(shots):
        return None
    mixes = [_inputs(n) for n in graph.values() if _role(n) == "Video Timeline Generation Prompts"
             and _inputs(n).get("timeline") == [key, 0]]
    if len(mixes) > 1:
        return None
    direction = _text(graph, planner.get("global_prompt"))
    sound = _text(graph, mixes[0].get("sound_description")) if mixes else ""
    if len(direction) + len(sound) > 65536:
        return None
    # A resume can carry a stale reviewed list. Accept the inputs only when
    # today's prompt builder reproduces every actual clip, including edits.
    visual, audio = native_sound_direction(direction, sound)
    for row, line in zip(shots, lines, strict=True):
        prompt = generation_prompt(line, visual, supplied_audio=False, native=True)
        if (apply_native_sound(prompt, audio) if audio else prompt) != row["prompt"]:
            return None
    return lines, direction, sound


def restore_story(root, manifest, state, plan, controls):
    """Keep archived authoring inputs distinct from selected render prompts."""
    graph = _document(root, manifest, "prompt")
    planners = [(key, _inputs(node)) for key, node in graph.items() if _role(node) == "Video Timeline Planner"]
    if len(planners) != 1:
        return
    key, planner = planners[0]
    if planner.get("shot_mode", SHOT_MODES[0]) != SHOT_MODES[0]:
        return
    shots = state["shots"]
    ordered = _ordered(graph, key, planner, shots)
    if ordered:
        lines, direction, sound = ordered
        state.update(storyboard="\n".join(lines), direction=direction, sound=sound,
                     edited_direction=bool(direction), edited_sound=bool(sound))
        for row, line in zip(shots, lines, strict=True):
            row.update(prompt=line, original=line)
    else:
        brief = _brief(graph, planner.get("scene_prompts"))
        if not brief.strip() or len(brief) > 65536:
            return
        state["brief"] = brief

    # Saved cuts own the clock, including manual edits made after the list was
    # written. The mean length also restores the total after Clear timeline.
    times = edges(shots)
    state.update(mode="story", count=len(shots), duration=float(times[-1] / len(shots)))
    state["detection"]["manual"] = ", ".join(f"{float(t):.3f}".rstrip("0").rstrip(".") for t in times[1:-1])
    capacity = planner.get("h3_capacity")
    if type(capacity) is int and is_h3_frame_count(capacity) and capacity >= max(c.render for c in plan.clips):
        controls["h3_capacity"] = capacity
    limit = planner.get("max_group_seconds")
    if type(limit) in (float, int) and MIN_GROUP_SECONDS <= limit <= MAX_GROUP_SECONDS:
        controls["max_group_seconds"] = limit
