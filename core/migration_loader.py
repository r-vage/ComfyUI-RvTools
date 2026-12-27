"""Rewire early single-node Smart LM graphs through today's prompt and result pipes."""

from .migration_catalog import SOCKETS
from .migration_links import Expansion, Unresolved, _check, _set, _values

LOADERS = {
    "Smart LM Loader [SmartLLM Nova]", "Smart LM Loader [SmartLLM]", "Smart LM Loader [Eclipse]",
    "Smart Language Model Loader [Eclipse]", "Smart Language Model Loader v2 [Eclipse]",
}
SETTINGS, RESULT = "RVTOOLS_LM_SETTINGS", "RVTOOLS_LM_RESULT"
PROMPTS = {
    "user_prompt": "STRING", "system_prompt": "STRING", "pipe_opt": SETTINGS, "images": "IMAGE,VIDEO",
    "video": "VIDEO", "frame_source": "RVTOOLS_FRAME_SOURCE", "seed_input": "INT", "srt": "STRING",
    "duration": "FLOAT", "cut_times": "STRING", "face_image": "IMAGE", "lora_stack": "RVTOOLS_LORA_STACK",
    "outfit_image": "IMAGE", "story_clips": "INT",
}
OUTPUTS = {
    "image": "IMAGE", "text": "STRING", "appearance": "RVTOOLS_APPEARANCE", "result_format": "STRING",
    "scene_prompts": "STRING", "cut_times": "STRING", "global_direction": "STRING",
}


def _sockets(node, kind, inputs, outputs, optional=True):
    node["type"] = f"Smart LM {kind} [RvTools]"
    node["inputs"] = [{"name": name, "type": t, "link": None, **({"shape": 7} if optional else {})}
                      for name, t in inputs.items()]
    node["outputs"] = [{"name": name, "type": t, "links": []} for name, t in outputs.items()]


def _expand(graph, old, links, loader):
    ident = old.get("id")
    _check(ident is not None and sum(n.get("id") == ident for n in graph["nodes"]) == 1
           and len(links) == len(graph.get("links", [])), "Missing or duplicate identifiers.")
    _check(old.get("mode", 0) in (0, 2), "Check the bypassed loader before expanding its connections.")
    result, settings = loader(old)
    _sockets(result, "Loader", {"pipe_opt": SETTINGS}, {"pipe": RESULT})
    expansion = Expansion(graph, links)
    moved = {}
    for direction, endpoint, schema in (("inputs", 3, PROMPTS), ("outputs", 1, OUTPUTS)):
        helper = None
        for index, port in enumerate(old.get(direction, [])):
            keys = [port.get("link")] if direction == "inputs" else port.get("links") or []
            if not keys or keys == [None]:
                continue
            name = port.get("name")
            if direction == "inputs":
                name = {"text": "user_prompt", "seed": "seed_input"}.get(name, name)
            expected = schema.get(name)
            kind = SOCKETS.get(port.get("type"), port.get("type"))
            _check(expected and kind in (expected, *expected.split(",")),
                   f"Check the connected {name} socket. No matching Smart LM {direction} socket.")
            if not helper:
                if direction == "inputs":
                    helper = expansion.helper(old, "LM prompts")
                    _sockets(helper, "Prompt Pipe", PROMPTS, {"settings": SETTINGS})
                    expansion.connect(helper, 0, result, 0, SETTINGS)
                else:
                    helper = expansion.helper(old, "LM output")
                    _sockets(helper, "Output", {"pipe": RESULT}, OUTPUTS, optional=False)
                    expansion.connect(result, 0, helper, 0, RESULT)
            slot = list(schema).index(name)
            destination = helper[direction][slot]
            _check(destination.get("link") is None and not destination.get("links"), "Duplicate loader sockets.")
            for key in keys:
                _check(key in links and tuple(_values(links[key])[endpoint:endpoint+2]) == (ident, index),
                       "A saved loader socket disagrees with its link.")
                wire = _values(links[key])[5]
                _check(SOCKETS.get(wire, wire) in (expected, "*", *expected.split(",")), "Incompatible wire type.")
                moved[key, endpoint] = helper["id"], slot
            if direction == "inputs":
                destination["link"] = keys[0]
            else:
                destination["links"] = keys
    for link in links.values():
        fields = _values(link)
        for endpoint in (1, 3):
            _check(fields[endpoint] != ident or (fields[0], endpoint) in moved,
                   "A graph link is missing from the saved loader sockets.")
    for (key, endpoint), (node_id, slot) in moved.items():
        _set(links[key], endpoint, node_id)
        _set(links[key], endpoint + 1, slot)
    old.update(result)
    expansion.commit()
    return settings


def migrate_loaders(graph, loader, changes, issues):
    candidates = [n for n in graph["nodes"] if n.get("type") in LOADERS and (
        n["type"] != "Smart LM Loader [SmartLLM Nova]" or len(n.get("outputs", [])) > 1
        or any(p.get("name") not in ("configuration", "pipe_opt") for p in n.get("inputs", [])))]
    if not candidates:
        return set()
    links = {_values(link)[0]: link for link in graph.get("links", [])}
    for node in candidates:
        label = f"Workflow #{node.get('id')} · {node['type']}"
        try:
            note = _expand(graph, node, links, loader)
            changes.append(f"{label} → Smart LM Loader [RvTools]. {note} Check model, task and settings.")
        except Unresolved as exc:
            issues.append(f"{label} — {exc} Check Smart LM Prompt Pipe and Smart LM Output.")
    return {n.get("id") for n in candidates}
