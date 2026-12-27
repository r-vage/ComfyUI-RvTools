"""Link formats and atomic helper placement for visual graph conversions."""

KEYS = ("id", "origin_id", "origin_slot", "target_id", "target_slot", "type")


class Unresolved(Exception):
    """The entire original chain should remain available for manual review."""


def _check(ok, message):
    if not ok:
        raise Unresolved(message)


def _values(link):
    if isinstance(link, dict):
        return tuple(link.get(k) for k in KEYS)
    return link[:6]


def _set(link, index, value):
    link[KEYS[index] if isinstance(link, dict) else index] = value


def _helper_position(node, graph, used):
    x, y = node.get("pos", [0, 0])
    groups = [g["bounding"] for g in graph.get("groups", []) if "bounding" in g]

    def membership(px, py):
        return [i for i, (left, top, w, h) in enumerate(groups) if left <= px < left+w and top <= py < top+h]
    group = membership(x, y)
    for offset in (40, -40, 35, -35, 80, -80, 120, -120):
        ny = y + offset
        if ny >= y and not node.get("flags", {}).get("collapsed"):
            ny += node.get("size", [0, 0])[1]
        if membership(x, ny) == group and all(abs(x-px) >= 145 or abs(ny-py) >= 35 for px, py in used):
            used.append((x, ny))
            return [x, ny]
    raise Unresolved("No free space for a helper inside the same group.")


class Expansion:
    """Reserve non-conflicting IDs and helper positions before committing an edit."""

    def __init__(self, graph, links):
        self.graph = graph
        self.links = links
        self.nodes = []
        self.edges = []
        self.used = [n["pos"] for n in graph["nodes"] if isinstance(n.get("pos"), list) and len(n["pos"]) == 2]
        state = graph.get("state") or {}
        self.node_id = max([graph.get("last_node_id", 0), state.get("lastNodeId", 0)] +
                           [n["id"] for n in graph["nodes"] if type(n.get("id")) is int])
        self.link_id = max([graph.get("last_link_id", 0), state.get("lastLinkId", 0)] +
                           [i for i in links if type(i) is int])

    def helper(self, parent, title, *, position=None):
        self.node_id += 1
        node = {"id": self.node_id, "type": "", "properties": {}, "order": parent.get("order", 0),
                "mode": parent.get("mode", 0), "flags": {"collapsed": True}, "title": title,
                "pos": position or _helper_position(parent, self.graph, self.used), "size": [240, 300]}
        self.nodes.append(node)
        return node

    def connect(self, src, out, dst, slot, kind, *, target_type=None):
        self.link_id += 1
        port = src["outputs"][out]
        port.update(type=kind, links=[*(port.get("links") or []), self.link_id])
        dst["inputs"][slot].update(type=target_type or kind, link=self.link_id)
        link = [self.link_id, src["id"], out, dst["id"], slot, kind]
        links = self.graph.get("links", [])
        objects = isinstance(links[0], dict) if links else "state" in self.graph or self.graph.get("version") == 1
        self.edges.append(dict(zip(KEYS, link)) if objects else link)

    def commit(self):
        if not self.nodes:
            return
        graph = self.graph
        graph["nodes"].extend(self.nodes)
        graph.setdefault("links", []).extend(self.edges)
        self.links.update({_values(link)[0]: link for link in self.edges})
        if "state" in graph:
            graph["state"].update(lastNodeId=self.node_id, lastLinkId=self.link_id)
        if "state" not in graph or "last_node_id" in graph:
            graph.update(last_node_id=self.node_id, last_link_id=self.link_id)
