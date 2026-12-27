"""Project-wide take numbers and per-position galleries across shot plans."""
from itertools import chain

from .studio_config import validate


def picked(state):
    """Keep the original shot order until the user makes an explicit gallery selection."""
    shots = state["shots"]
    if "output_picks" not in state:
        return [(s["id"], s["takes"][s["pick"]]) for s in shots if s["pick"] >= 0]
    chosen = set(state["output_picks"])
    rows = []
    for slot, shot in enumerate(shots, 1):
        for number, take in enumerate(shot["takes"], 1):
            if take["revision"] in chosen:
                rows.append((take.get("number", number), take.get("slot", slot), shot["id"], take))
    for history in state.get("extra_takes", []):
        for take in history:
            if take["revision"] in chosen:
                rows.append((take["number"], take["slot"], take.get("shot_id", ""), take))
    return [(key, take) for _, _, key, take in sorted(rows, key=lambda row: row[:2])]


def _assign(state, histories):
    shots = state["shots"]
    for row, takes in zip(shots, histories):
        picked = row["takes"][row["pick"]] if row["pick"] >= 0 else None
        row["takes"] = takes
        row["pick"] = next((i for i, t in enumerate(takes) if picked and t["revision"] == picked["revision"]), -1)
    state["extra_takes"] = histories[len(shots):]


def rebuild(state, shots):
    """Keep earlier pictures by shot position, without selecting them for new directions."""
    histories = [row["takes"] for row in state["shots"]] + state.get("extra_takes", [])
    state.update(shots=shots, pending_take={})
    state.pop("pending_take_number", None)
    state.pop("output_picks", None)
    _assign(state, histories)


def sync(state, latest):
    """Upgrade an open workflow without overwriting edits or reusing a later revision's number."""
    if "take_number" not in state:
        rows = {r["id"]: r["takes"] for r in latest["shots"]}
        _assign(state, [rows.get(r["id"], r["takes"]) for r in state["shots"]] + latest.get("extra_takes", []))
        state["pending_take"] = latest.get("pending_take", {})
        state["take_number"] = latest["take_number"]
        if "pending_take_number" in latest:
            state["pending_take_number"] = latest["pending_take_number"]
    elif state["take_number"] < latest["take_number"]:
        state.update(take_number=latest["take_number"], pending_take={})
        state.pop("pending_take_number", None)


def recover(state, earlier):
    """Old plans replaced the shot list. A completion's revision identifies it across checkpoints."""
    histories = [[] for _ in state["shots"]]
    seen = set()
    groups = {}
    positions = {row["id"]: i for i, row in enumerate(state["shots"])}
    for saved in chain(earlier, (state,)):
        if saved is not state:
            try:
                validate(saved)
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
        rows = saved["shots"]
        plan = tuple(sorted(row["id"] for row in rows))
        while len(histories) < len(rows):
            histories.append([])
        for i, row in enumerate(rows):
            for ordinal, item in enumerate(row["takes"], 1):
                if item["revision"] in seen:
                    continue
                seen.add(item["revision"])
                number = groups.setdefault((plan, ordinal), len(groups) + 1)
                take = dict(item, number=number, slot=i + 1, shot_id=row["id"])
                if ordinal != number:
                    take["old_number"] = ordinal
                histories[positions.get(row["id"], i)].append(take)
    state["take_number"] = len(groups)
    # A partially completed first pass on the current plan can still be resumed.
    state["pending_take"] = {}
    if any(row["takes"] for row in state["shots"]):
        state["pending_take"] = {r["id"]: "" for r in state["shots"] if r["selected"] and not r["takes"]}
    _assign(state, histories)
