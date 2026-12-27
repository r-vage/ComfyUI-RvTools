"""Upgrade the two direct media loaders in explicitly converted copies only."""
import json

from .migration_catalog import SOCKETS
from .migration_links import Expansion, Unresolved, _check, _set, _values

_DIMENSIONS = {"width": "INT", "height": "INT"}
_REPEATER = "Mute / Bypass Repeater [RvTools]"
_SWITCHES = {"Fast Mode Toggle [RvTools]", "Fast Mode Toggle Native [RvTools]", "Fast Mode Switcher [RvTools]"}
_LOADERS = {
    "Load Video": (
        "clips", {**_DIMENSIONS, "fps": "FLOAT", "reference_range": "RVTOOLS_VIDEO_REFERENCE_RANGE"},
        {"video": "VIDEO", "generation_data": "PIPE", "duration": "FLOAT", "report": "STRING"},
    ),
    "Load Image Timeline": ("images", _DIMENSIONS, {"pipe": "PIPE", "images": "IMAGE", "report": "STRING"}),
}
DIRECT_MEDIA = {f"{name} [{pack}]": name for name in _LOADERS for pack in ("RvTools", "Eclipse Advanced", "Eclipse Nova")}
_ROLES = {name: tuple(f"{name} {part} [RvTools]" for part in ("Inputs", "(Pipe)", "Outputs")) for name in _LOADERS}
MEDIA_ROLES = {role for roles in _ROLES.values() for role in roles}


def _roles(source, raw):
    try:
        config = json.loads(raw) if isinstance(raw, str) else None
    except (ValueError, RecursionError):
        config = None
    field = _LOADERS[source][0]
    required = {"version", "width", "height", field}
    if field == "clips":
        required.update(("fps", "fit", "timing_mode"))
    _check(isinstance(config, dict) and required <= config.keys() and type(config["version"]) is int
           and config["version"] == 1 and isinstance(config[field], list),
           "Unrecognized loader configuration. Rebuild this loader with its pipe editor.")
    return _ROLES[source]


def _placements(node, graph, with_repeater):
    # Many workflows fill a whole group with one editor. Reserve a row inside
    # its old footprint so neither helper lands in a neighbouring mode group.
    x, y = node.get("pos", [0, 0])
    w, h = node.get("size", [0, 0])
    if w >= 540 and h >= 580 and not node.get("flags", {}).get("collapsed"):
        positions = ([x + 10, y + h - 8], [x + w - 252, y + h - 8])
        if with_repeater:
            positions += ([x + 10, y + h - 50],)
        for group in graph.get("groups", []):
            if "bounding" not in group:
                continue
            left, top, width, height = group["bounding"]

            def inside(px, py):
                return left <= px < left + width and top <= py < top + height

            if any(inside(*point) != inside(x, y) for point in positions):
                break
        else:
            return positions
    return (None,) * (3 if with_repeater else 2)


def _expand(graph, node, convert_node):
    source = DIRECT_MEDIA[node["type"]]
    _, inputs, outputs = _LOADERS[source]
    values = node.get("widgets_values", [])
    named = node.get("widgets_values_named", {})
    if isinstance(values, dict):
        values = [values.get("configuration")]
    _check(isinstance(values, list) and len(values) <= 1 and isinstance(named, dict), "Check the saved loader widgets.")
    raw = values[0] if values else named.get("configuration")
    _check(named.get("configuration", raw) == raw, "Conflicting saved configurations.")
    before, editor, after = _roles(source, raw)
    ident = node.get("id")
    _check(ident is not None and sum(n.get("id") == ident for n in graph["nodes"]) == 1, "Ambiguous node ID.")
    links = {_values(link)[0]: link for link in graph.get("links", [])}
    _check(len(links) == len(graph.get("links", [])), "Duplicate link IDs.")
    ports = node.get("inputs", [])
    indices = {port.get("name"): index for index, port in enumerate(ports)}
    _check(len(indices) == len(ports) and indices.keys() <= inputs.keys(), "Unrecognized loader input layout.")
    _check([p.get("name") for p in node.get("outputs", [])] == list(outputs), "Unrecognized loader output layout.")
    expected = {}
    for side, contract in (("inputs", inputs), ("outputs", outputs)):
        for slot, port in enumerate(node.get(side, [])):
            kind = port.get("type")
            _check(SOCKETS.get(kind, kind) == contract[port["name"]], "Unrecognized loader socket type.")
            ids = [port.get("link")] if side == "inputs" else port.get("links") or []
            for key in ids:
                if key is not None:
                    _check(key not in expected, "Duplicate loader connection.")
                    expected[key] = (side, slot)
    actual, controls, switches = {}, {}, []
    nodes = {n.get("id"): n for n in graph["nodes"]}
    for key, link in links.items():
        _, src, out, dst, slot, _ = _values(link)
        if src == ident:
            _check(dst != ident, "Self-linked loader.")
            actual[key] = ("outputs", out)
            target = nodes.get(dst, {})
            if target.get("type") in ("Mode Bridge Get [RvTools]", _REPEATER):
                ports_in = target.get("inputs", [])
                _check(type(slot) is int and 0 <= slot < len(ports_in) and ports_in[slot].get("link") == key,
                       "Check the loader's mode control links.")
                controls[dst] = target
            if target.get("type") in _SWITCHES:
                switches.append(key)
        if dst == ident:
            actual[key] = ("inputs", slot)
    _check(expected == actual, "Inconsistent loader connections.")

    expansion = Expansion(graph, links)
    left, right, *extra = _placements(node, graph, bool(switches))
    title = "Video" if source == "Load Video" else "Image timeline"
    start = expansion.helper(node, title + " inputs", position=left)
    end = expansion.helper(node, title + " outputs", position=right)
    for helper, name in ((start, before), (end, after)):
        helper.update(type=name, properties={"Node name for S&R": name}, widgets_values=[])
    start["inputs"] = [{"name": "pipe", "type": "PIPE", "shape": 7, "link": None}]
    for slot, (name, kind) in enumerate(inputs.items(), 1):
        port = dict(ports[indices[name]]) if name in indices else {"name": name, "link": None}
        port.update(type=kind)
        port.setdefault("shape", 7)
        if "slot_index" in port:
            port["slot_index"] = slot
        start["inputs"].append(port)
    start["outputs"] = [{"name": "pipe"}]
    end["inputs"] = [{"name": "pipe"}]
    end["outputs"] = node["outputs"]
    if switches:
        # A toggle has one saved choice per port. Keep the port and let
        # one repeater propagate its mode to every part of the loader.
        repeater = expansion.helper(node, node.get("title") or source, position=extra[0])
        repeater.update(type=_REPEATER, properties={"Node name for S&R": _REPEATER}, widgets_values=[],
                        inputs=[], outputs=[{"name": "oc", "type": "*", "links": switches}])
        controls[repeater["id"]] = repeater

    # Translate old panel properties on a copy before touching the graph.
    replacement = convert_node(node, editor)
    for key, (side, slot) in actual.items():
        if side == "inputs":
            _set(links[key], 3, start["id"])
            _set(links[key], 4, list(inputs).index(ports[slot]["name"]) + 1)
        elif key in switches:
            end["outputs"][slot]["links"].remove(key)
            _set(links[key], 1, repeater["id"])
            _set(links[key], 2, 0)
            _set(links[key], 5, "*")
        else:
            _set(links[key], 1, end["id"])
    if left:
        replacement["size"][1] -= 92 if switches else 50
    node.update(replacement, inputs=[{"name": "pipe", "shape": 7}], outputs=[{"name": "pipe"}])
    expansion.connect(start, 0, node, 0, "PIPE")
    expansion.connect(node, 0, end, 0, "PIPE")
    # A mode subscriber changes only the nodes wired directly into it.
    # The existing link now controls Outputs. Keep unrelated slots in place.
    for control in controls.values():
        sockets = control["inputs"]
        if sockets and sockets[-1].get("link") is None:
            sockets.pop()
        for item in (start, node, end) if switches and control is repeater else (start, node):
            sockets.append({"name": item.get("title") or editor.removesuffix(" [RvTools]")})
            expansion.connect(item, 0, control, len(sockets) - 1, item["outputs"][0]["type"], target_type="*")
        sockets.append({"name": " ", "type": "*", "link": None})
    expansion.commit()


def migrate_media_loaders(graph, path, convert_node, changes, issues, legacy_group):
    for node in list(graph["nodes"]):
        source = node["type"]
        if source not in DIRECT_MEDIA:
            continue
        label = f"{path} #{node.get('id', node.get('index', '?'))} · {source}"
        try:
            _check(not legacy_group, "Ungroup this legacy loader on a copy before converting it.")
            _expand(graph, node, convert_node)
            changes.append(f"{label} → Inputs, pipe editor and Outputs")
        except Unresolved as error:
            issues.append(f"{label} — {error}")


def migrate_media_prompt(prompt, changes, issues):
    next_id = max((int(k) for k in prompt if k.isdecimal() and len(k) < 16), default=0) + 1
    for key, data in list(prompt.items()):
        source = DIRECT_MEDIA.get(data["class_type"])
        if source is None:
            continue
        label = f"API #{key} · {data['class_type']}"
        fields = data["inputs"]
        _, inputs, outputs = _LOADERS[source]
        try:
            before, editor, after = _roles(source, fields.get("configuration"))
            _check(fields.keys() <= inputs.keys() | {"configuration"}, "Unrecognized loader inputs.")
            targets = [link for consumer in prompt.values() for link in consumer["inputs"].values()
                       if isinstance(link, list) and len(link) == 2 and link[0] == key]
            _check(all(type(link[1]) is int and 0 <= link[1] < len(outputs) for link in targets),
                   "Unrecognized loader output.")
        except Unresolved as error:
            issues.append(f"{label} — {error}")
            continue
        start, end = str(next_id), str(next_id + 1)
        next_id += 2
        for link in targets:
            link[0] = end
        data.update(class_type=editor, inputs={"configuration": fields.pop("configuration"), "pipe": [start, 0]})
        prompt[start] = {"class_type": before, "inputs": fields}
        prompt[end] = {"class_type": after, "inputs": {"pipe": [key, 0]}}
        changes.append(f"{label} → Inputs, pipe editor and Outputs")
