"""Translate connected named contexts as a unit, preserving field identity."""

from collections import defaultdict

from .migration_catalog import LEGACY
from .migration_links import Expansion, Unresolved, _check, _set, _values

# The early Rvaged bus is a 12-tuple. Convert only complete, closed chains.
BUS = {"AnyBus In", "AnyBus Out"}
BUS_FIELDS = tuple(f"any{i}" for i in range(1, 13))
CONTEXTS = {
    k for k in LEGACY if k.startswith("Pipe In Context")
} | {
    f"Context {role} [{pack}]"
    for pack in ("Eclipse", "Eclipse Nova", "RvTools")
    for role in ("Image", "Video", "Video (WVW)")
} | BUS | {"Context Video v3 WvW [Eclipse]", "Pipe In Context Video (WVW) v2 [Eclipse]"}
PASSER = "Pipe Passer [RvTools]"
RELAYS = {PASSER, "Pipe Passer [Eclipse]", "Pipe Passer [Eclipse Nova]", "Pass Pipe [RvTools]"}
PIPE = ("pipe", "PIPE")


def _layout(node):
    inputs, outputs = node.get("inputs", []), node.get("outputs", [])
    _check(not node.get("widgets_values") and not node.get("widgets_values_named")
           and not any(p.get("widget") for p in inputs), "The context has local controls. Check their values first.")
    if node["type"] in BUS:
        for ports, expanded in ((inputs, "AnyBus In"), (outputs, "AnyBus Out")):
            expected = ("pipe", *BUS_FIELDS) if expanded == node["type"] else ("pipe",)
            _check(tuple(p.get("name") for p in ports) == expected and ports[0].get("type") in ("PIPE_LINE", "*"),
                   "Check the original bus sockets.")
        return BUS_FIELDS
    _check(inputs and len(inputs) == len(outputs),
           "Expected matching context inputs and outputs without controls.")
    _check(inputs[0].get("name") in ("pipe", "base_ctx") and outputs[0].get("name") in ("context", "pipe")
           and inputs[0].get("type") in PIPE and outputs[0].get("type") in PIPE,
           "Check the context input and output types.")
    names = []
    for pin, pout in zip(inputs[1:], outputs[1:]):
        name = pin.get("name")
        # Only the display name had a plural s in the vGEN and vGEN v2 archives.
        alias = "vGEN" in node["type"] and name == "img_in_filter_prev" and pout.get("name") == "imgs_in_filter_prev"
        _check(name and (alias or name == pout.get("name")) and name not in names and pin.get("type") == pout.get("type"),
               "Named context sockets disagree. Check the original layout.")
        names.append(name)
    if node["type"] in RELAYS:
        _check(not names, "The relay has additional sockets.")
    return tuple(names)


def _channels(nodes, fields):
    """Assign one channel per connected name, consistently across the component."""
    if any(n["type"] in BUS for n in nodes):
        _check(all(n["type"] in BUS for n in nodes), "The bus reaches a different context layout.")
        return list(BUS_FIELDS), [], None
    writers, readers = defaultdict(set), defaultdict(set)
    for node in nodes:
        for i, name in enumerate(fields, 1):
            if node["inputs"][i].get("link") is not None:
                writers[name].add(node["id"])
            if node["outputs"][i].get("links"):
                readers[name].add(node["id"])
    active = [k for k in fields if k in writers or k in readers]
    _check(active, "No connected data fields.")
    if len(active) <= 24:
        return active, [], None

    # A single 12CH bundle can travel intact on channel 24. A field written
    # at more than one stage must stay on the main pipe for None inheritance.
    need = len(active) - 23
    by_writer = defaultdict(list)
    for field in active:
        if len(writers[field]) == 1:
            writer = next(iter(writers[field]))
            if writer not in readers[field]:
                by_writer[writer].append(field)
    choices = [(writer, sorted(keys, key=lambda k: len(readers[k]))[:need])
               for writer, keys in by_writer.items() if len(keys) >= need]
    _check(need <= 12 and choices and all(n.get("mode", 0) == 0 for n in nodes),
           f"{len(active)} fields. No safe single-producer bundle fits the extra channels.")
    writer, bundle = min(choices, key=lambda item: len(set().union(*(readers[k] for k in item[1]))))
    return [k for k in active if k not in bundle], bundle, writer


def _shell(node, names, capacity, rename):
    target = f"Pipe {capacity}CH Any [RvTools]"
    result = rename(node, target)
    result["inputs"] = [{"name": "pipe", "type": "PIPE", "link": None, "shape": 7}]
    result["outputs"] = [{"name": "pipe", "type": "PIPE", "links": []}]
    for slot in range(1, capacity + 1):
        port = {"name": f"any{slot}", "type": "*"}
        if slot <= len(names):
            port["label"] = names[slot - 1]
        result["inputs"].append({**port, "link": None, "shape": 7})
        result["outputs"].append({**port, "links": []})
    return result


def _convert(graph, chain, fields, links, rename, path):
    contexts = [n for n in chain if n["type"] in CONTEXTS]
    names, bundle, writer = _channels(contexts, fields)
    capacity = 12 if len(names) <= 12 and not bundle else 24
    main = names + (["Extra fields"] if bundle else [])
    moves, changes = {}, {}
    expansion = Expansion(graph, links) if bundle else None
    if bundle:
        _check(path == "Workflow", "Check additional channels inside a subgraph manually.")
    for old in chain:
        ident = old["id"]
        relay = old["type"] in RELAYS
        result = rename(old, PASSER) if relay else _shell(old, main, capacity, rename)
        changes[ident] = result
        for direction in ("inputs", "outputs"):
            port = old[direction][0]
            result[direction][0] = {**port, "type": "PIPE", "name": "pipe", "localized_name": "pipe"}
        if relay:
            continue
        helper = None
        if bundle and (ident == writer or any(old["outputs"][fields.index(k)+1].get("links") for k in bundle)):
            helper = expansion.helper(old, "CH 24")
            helper.update(_shell(helper, bundle, 12, rename))
            src, out, dst, slot = (helper, 0, result, 24) if ident == writer else (result, 24, helper, 0)
            expansion.connect(src, out, dst, slot, "PIPE")
        for i, name in enumerate(fields, 1):
            for direction, endpoint, index in (("inputs", 3, 4), ("outputs", 1, 2)):
                if i >= len(old[direction]):  # One-sided AnyBus has no data ports on this side.
                    continue
                port = old[direction][i]
                ids = [port.get("link")] if direction == "inputs" else port.get("links") or []
                if not ids or ids == [None]:
                    continue
                target, layout = (helper, bundle) if name in bundle else (result, names)
                slot = layout.index(name) + 1
                saved = {**port, "name": f"any{slot}", "label": port.get("label") or name}
                saved.pop("localized_name", None)
                if "slot_index" in saved:
                    saved["slot_index"] = slot
                target[direction][slot] = saved
                for link_id in ids:
                    moves[link_id, endpoint] = target["id"]
                    moves[link_id, index] = slot

    # All checks and placement must succeed before touching either endpoint.
    for node in chain:
        node.update(changes[node["id"]])
        for link_id in [node["inputs"][0].get("link"), *(node["outputs"][0].get("links") or [])]:
            if link_id is not None:
                _set(links[link_id], 5, "PIPE")
    for (link_id, field), value in moves.items():
        _set(links[link_id], field, value)
    if expansion:
        expansion.commit()
    detail = f"{len(contexts)} contexts → {capacity}CH. " + ", ".join(f"{i}={k}" for i, k in enumerate(main, 1))
    if bundle:
        detail += ". Channel 24 carries 12CH fields " + ", ".join(f"{i}={k}" for i, k in enumerate(bundle, 1))
    return detail


def migrate_contexts(graph, path, rename, changes, issues, early=False):
    """Walk pipe edges in both directions. Never reinterpret an external named dictionary."""
    candidates = []
    for node in graph["nodes"]:
        if node.get("type") in BUS:
            props = node.get("properties") or {}
            if not early or props.get("cnr_id") or props.get("aux_id"):
                continue
        if node.get("type") in CONTEXTS or node.get("type") in RELAYS:
            candidates.append(node)
    if not any(n["type"] in CONTEXTS for n in candidates):
        return set()
    nodes = {n.get("id"): n for n in candidates}
    links = {_values(link)[0]: link for link in graph.get("links", [])}
    adjacent = defaultdict(set)
    blocked = set()
    for link in links.values():
        key, src, out, dst, slot, kind = _values(link)
        if src in nodes and out == 0 or dst in nodes and slot == 0:
            bus = src in nodes and dst in nodes and nodes[src]["type"] in BUS and nodes[dst]["type"] in BUS
            if src in nodes and dst in nodes and out == slot == 0 and kind in (("PIPE_LINE", "*") if bus else (*PIPE, "*")):
                adjacent[src].add(dst)
                adjacent[dst].add(src)
            else:
                blocked.update({src, dst} & nodes.keys())
        for ident, field, index in ((src, "outputs", out), (dst, "inputs", slot)):
            if ident in nodes:
                ports = nodes[ident].get(field, [])
                if not isinstance(index, int) or not 0 <= index < len(ports):
                    blocked.add(ident)
                elif field == "outputs" and key not in (ports[index].get("links") or []):
                    blocked.add(ident)
                elif field == "inputs" and key != ports[index].get("link"):
                    blocked.add(ident)
    visited = set()
    for start, first in nodes.items():
        if first["type"] not in CONTEXTS or start in visited:
            continue
        stack, component = [start], set()
        while stack:
            ident = stack.pop()
            if ident not in component:
                component.add(ident)
                stack.extend(adjacent[ident] - component)
        visited.update(component)
        chain = [n for k, n in nodes.items() if k in component]
        label = f"{path} #{start} · {first['type']}"
        try:
            _check(not component & blocked, "The pipe reaches an unverified endpoint or inconsistent link.")
            _check(len(nodes) == len(candidates) and None not in component and len(links) == len(graph.get("links", [])),
                   "Duplicate or missing identifiers.")
            fields = _layout(first)
            for n in chain:
                layout = _layout(n)
                _check(layout == fields or (not layout and n["type"] in RELAYS), "Different context layouts share a pipe.")
                for i, port in enumerate(n["inputs"]):
                    key = port.get("link")
                    _check(key is None or key in links and tuple(_values(links[key])[3:5]) == (n["id"], i),
                           "A saved input link disagrees with its endpoint.")
                for i, port in enumerate(n["outputs"]):
                    for key in port.get("links") or []:
                        _check(key in links and tuple(_values(links[key])[1:3]) == (n["id"], i),
                               "A saved output link disagrees with its endpoint.")
            changes.append(f"{label} — {_convert(graph, chain, fields, links, rename, path)}")
        except Unresolved as exc:
            issues.append(f"{label} — {len(component)} nodes kept together. {exc}")
    return visited
