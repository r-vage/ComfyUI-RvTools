"""Studio actions run only on request. Normal queues read the gallery selection."""
from dataclasses import replace
from hashlib import sha256
import json
import re

import torch

from . import studio_poses, studio_takes
from .character_silhouette import render_views
from .studio_config import RENDERS, ROLES, SHOT_RENDERS, WARDROBE_PROMPTS, seed_number
from .studio_identity import head_only
from .studio_library import media_path
from .studio_media import crop, detect, dimensions, fit_reference, placement, portrait_crop, sample, settings
from .studio_store import (
    HEAD_PREVIEW, PREVIEW, checkpoint, create, output_paths, persistent, preview, project, read, restore, store, upload,
)
from .studio_traits import attribute_prompt
from ..image.image_helpers import flatten_images
from ..runtime.loop import begin_loop, progress


def _key(*values):
    return sha256(json.dumps(values, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _body(state, *, rear=False):
    traits = {k: v for k, v in state["traits"].items() if v != "unspecified"}
    if rear:
        # Describing frontal volume here can project the same contour onto the back.
        traits.pop("breast_size", None)
    return attribute_prompt(traits)


def _description(state):
    description = state.get("body_description", "").strip()
    if not description:
        raise ValueError("Enter a body description in Proportions or choose Simple.")
    return description


def _dependency(state, role, *, manual):
    approved = state["approved"]
    shape = state.get("body_description", "").strip() if manual else state["traits"]
    values = [state["dimensions"], shape, approved.get("face"), approved.get("outfit"),
              state["identity"], state["wardrobe"]]
    if role == "rear":
        values.append(approved.get("front"))
    # Untagged keys in existing projects belong to the mathematical guides.
    return ("description:" if manual else "") + _key(*values)


def _active_views(state, group="approved"):
    """Keep inactive approvals on disk without mixing the two preparation modes."""
    manual = state["mode"] == "description"
    views = {}
    for role in ("front", "rear"):
        key = state["view_keys"].get(group + role, "")
        if key.startswith("import:") or key.startswith("description:") == manual:
            views[role] = state[group].get(role)
    return views


def invalidate(state):
    # A new draft never displaces a previously approved face.
    prepared = state["prepared"]
    guide_key = _key(state["traits"], state["dimensions"])
    # A previous render is still useful as an edit source after changing the
    # sliders or approving an edited front. It cannot be used as an approval.
    base_key = _key(state["dimensions"], state["approved"].get("face"), state["approved"].get("outfit"))
    if prepared.get("base_key") != base_key:
        for key in ("base_key", "base_front", "base_rear"):
            prepared.pop(key, None)
    front_manual = state["view_keys"].get("approvedfront", "").startswith("description:")
    for role in ("front", "rear"):
        for group in ("candidates", "approved"):
            dependency = state["view_keys"].get(group + role, "")
            manual = dependency.startswith("description:")
            current = _dependency(state, role, manual=manual)
            # Imported views are available for review while the user approves
            # their other inputs. Only the approval binds them to the identity.
            imported = group == "candidates" and dependency.removeprefix("import:") == guide_key
            if not imported and (dependency != current or role == "rear" and manual != front_manual):
                state[group].pop(role, None)
            if group == "candidates":
                if role not in state[group]:
                    prepared.pop("raw_" + role, None)
                    state["view_keys"].pop("before_" + role, None)
                elif not manual and "before_" + role not in state["view_keys"]:
                    prepared["base_" + role] = prepared.get("raw_" + role, state[group][role])
                    prepared["base_key"] = base_key
    if prepared.get("guide_key") != guide_key:
        for key in ("guide_key", "guide_version", "front", "rear"):
            prepared.pop(key, None)
    if prepared.get("scene_key") != _scene_key(state):
        for key in ("scene_key", "scene", "mask"):
            prepared.pop(key, None)


def _scene_key(state):
    return _key(state["sources"].get("scene"), state["sources"].get("mask"),
                *[state[k] for k in ("dimensions", "framing", "mask_mode", "rect", "feather", "strokes")])


def _candidate(state, role, key, *, imported=False):
    state["candidates"][role] = key
    if role in ("front", "rear"):
        state["prepared"].pop("raw_" + role, None)
        state["view_keys"].pop("before_" + role, None)
        state["view_keys"]["candidates" + role] = (
            "import:" + _key(state["traits"], state["dimensions"]) if imported else
            _dependency(state, role, manual=state["mode"] == "description"))


def _original(state, root, role):
    key = state["sources"].get(role)
    if role not in ("face", "outfit", "front", "rear") or not key:
        raise ValueError("Import the original reference first.")
    if role == "face":
        state["crop"] = [0, 0, 1, 1]
    if role in ("front", "rear"):
        image = read(root, key)
        if list(image.shape[1:3]) != state["dimensions"][::-1]:
            key = store(root, fit_reference(image, *state["dimensions"]))
    _candidate(state, role, key, imported=True)


def _import(state, root, inputs, target="", uploads=None):
    if target and target not in ROLES:
        raise ValueError("Choose a reference role.")
    if uploads and (not target or len(uploads) > 100):
        raise ValueError("Choose a destination for 1–100 pictures.")
    for role in ([target] if target else ROLES):
        tensor = inputs.get(role)
        previous = state["sources"].get("poses", []) if role == "poses" and uploads else []
        if len(previous) + len(uploads or []) > 100:
            raise ValueError("Use up to 100 pose references.")
        if uploads:
            values = [upload(name, role) for name in uploads]
        elif tensor is None:
            if target:
                raise ValueError(f"Connect or upload {role} first.")
            continue
        else:
            values = [tensor] if role == "mask" else flatten_images(tensor)
        if len(values) > 100 or role != "poses" and len(values) != 1:
            raise ValueError("Use one picture per role or up to 100 pose references.")
        files = [store(root, value) for value in values]
        state["sources"][role] = previous + files if role == "poses" else files[0]
        if role == "scene":
            state.pop("scene_draft", None)
        if role in ("face", "outfit", "front", "rear"):
            _original(state, root, role)


def _get(root, group, role):
    if not group.get(role):
        raise ValueError(f"Import or approve the {role} reference first.")
    return read(root, group[role])


def _portrait(state, image):
    return head_only(image) if state.get("remove_background") else image


def _face_preview(state, root, image):
    head = _portrait(state, image)
    return preview(root, head, isolated=head is not image)


def _identity(state, root):
    """Protect shots using older approvals without rewriting their saved pictures."""
    face = _get(root, state["approved"], "face")
    if state["approved"]["face"] in state["prepared"].get("isolated_faces", ()):
        return face
    return _portrait(state, face)


def _approve_face(state, root):
    original = state["candidates"]["face"]
    image = read(root, original)
    if original.startswith(PREVIEW):
        # Promote exactly the pixels that were reviewed, including a manual crop.
        key = store(root, image)
        isolated = original.startswith(HEAD_PREVIEW)
    else:
        # Direct approval of an import can bypass Crop entirely.
        head = _portrait(state, image)
        isolated = head is not image
        key = store(root, head) if isolated else original
    if isolated:
        heads = state["prepared"].setdefault("isolated_faces", [])
        if key not in heads:
            heads.append(key)
    if not state["sources"].get("face") or state["sources"]["face"].startswith(PREVIEW):
        state["sources"]["face"] = key
        state["crop"] = [0, 0, 1, 1]
    if key not in state["face_history"]:
        state["face_history"].append(key)
    state["candidates"]["face"] = key


def _guides(state, root):
    prepared = state["prepared"]
    if not prepared.get("guide_key") or prepared.get("guide_version") != 2:
        for role, image in zip(("front", "rear"), render_views(*state["dimensions"], state["traits"]), strict=True):
            prepared[role] = store(root, image)
        prepared["guide_key"] = _key(state["traits"], state["dimensions"])
        prepared["guide_version"] = 2


def _fit_view(state, root, role, *, undo):
    from .studio_fit import fit_outline

    if state["mode"] != "proportions" or role not in ("front", "rear"):
        raise ValueError("Select a front or rear view in Proportions mode.")
    prepared, candidates = state["prepared"], state["candidates"]
    backup = "raw_" + role
    if undo:
        if not prepared.get(backup):
            raise ValueError("There is no fitted view to undo.")
        candidates[role] = prepared.pop(backup)
        return
    if not _active_views(state, "candidates").get(role):
        raise ValueError(f"Prepare a {role} candidate in Proportions first.")
    _guides(state, root)
    original = prepared.get(backup, candidates[role])
    image = fit_outline(read(root, original), read(root, prepared[role]))
    candidates[role] = store(root, image)
    prepared[backup] = original


def _match_view(state, root, role, pipe, *, undo):
    """Edit a dressed render with its guide. Never use a portrait as the edit canvas."""
    from .studio_fit import outline_instructions

    if state["mode"] != "proportions" or role not in ("front", "rear"):
        raise ValueError("Select a front or rear view in Proportions mode.")
    keys, prepared = state["view_keys"], state["prepared"]
    before = "before_" + role
    if prepared.get("raw_" + role):
        raise ValueError(f"Undo the {role} fit before changing the Qwen edit.")
    candidate = _active_views(state, "candidates").get(role)
    original = prepared.get("base_" + role) or candidate
    if not original:
        raise ValueError(f"Generate or import a dressed {role} candidate first.")
    if undo:
        if before not in keys:
            raise ValueError("There is no Qwen edit to undo.")
        previous = keys.pop(before)
        if previous:
            state["candidates"][role] = original
            keys["candidates" + role] = previous
        else:
            state["candidates"].pop(role, None)
        return
    if role == "rear" and not _active_views(state).get("front"):
        raise ValueError("Approve the front before editing the rear.")
    _guides(state, root)
    refs = [read(root, original), read(root, prepared[role])]
    text = ("Edit only the body proportions of the fully dressed adult in <image1>. "
            f"Match the {role} outline of <image2> precisely, at the same standing height. "
            f"{outline_instructions(*refs)} {_body(state, rear=role == 'rear')} "
            "Reshape the torso, waist and hips to trace the outline. "
            "Keep the arms separated from the waist. Refit the existing clothes to the new shape, "
            "preserving the colors, fabric and every garment. Keep the exact person, face, hair, view, "
            "stance, hands, shoes, scale and background from <image1>. Use <image2> for shape only. "
            "Return one full-length color photograph.")
    image = sample(pipe, state["model"]["sampler"], text, refs, seed_number(state["seed"]))
    previous = keys.get(before, keys["candidates" + role] if candidate else "")
    _candidate(state, role, store(root, image))
    keys[before] = previous


def _scene(state, root):
    prepared, sources = state["prepared"], state["sources"]
    if not prepared.get("scene_key"):
        image, mask = placement(_get(root, sources, "scene"), read(root, sources["mask"]) if sources.get("mask") else None, state)
        prepared.update(scene=store(root, image), mask=store(root, mask), scene_key=_scene_key(state))
    return read(root, prepared["scene"]), read(root, prepared["mask"])


def _canvas(state):
    width, height = state["dimensions"]
    return torch.ones(1, height, width, 3)


def _manual_view(state, root, role):
    description = _description(state)
    approved = state["approved"]
    outfit = _get(root, approved, "outfit")
    text = ("Create a full-length color studio photograph of one fully dressed adult on white. "
            "Use <image1> only for the output dimensions. Both feet and shoes visible, "
            "arms slightly out with clear gaps beside the torso. "
            f"Match this build under the clothing. {description}\n")
    if role == "front":
        refs = [_canvas(state), _identity(state, root), outfit]
        text += ("Front view facing the camera. Use <image2> only for the exact face and hair. "
                 "Fit the entire outfit from <image3> to the described proportions, including both shoes.")
    else:
        refs = [_canvas(state), outfit, _get(root, _active_views(state), "front")]
        text += ("Direct rear view, back to camera, looking away. Keep the height, build, hair and stance "
                 "of the approved person in <image3>. Show the back of each garment and shoes from <image2>. "
                 "The clothing drapes smoothly from the shoulder blades down the back.")
    return refs, text


def _flat_lay(state, root, target):
    """Keep extraction corrections out of shared identity, dressed views and shot prompts."""
    include = state.get("wardrobe_include", "").strip()
    exclude = state.get("wardrobe_exclude", "").strip()
    source = state["sources"].get("outfit")
    if target == "edit":
        default = WARDROBE_PROMPTS["wardrobe_edit_prompt"]
        instruction = state.get("wardrobe_edit_prompt", "").strip() or default
        if not (include or exclude) and instruction == default:
            raise ValueError("Fill in Include or Exclude, or change the edit instructions.")
        current = _get(root, state["candidates"], "outfit")
        refs = [fit_reference(current, *state["dimensions"])]
        lines = [instruction]
        # A removal needs only the flat lay. Supplying the wearer again can bring back the unwanted items.
        if include and source and source != state["candidates"]["outfit"]:
            refs.append(read(root, source))
            lines.append("Use <image2> only for the appearance of the requested additions.")
    elif not target:
        refs = [_canvas(state), _get(root, state["sources"], "outfit")]
        instruction = state.get("wardrobe_extract_prompt", "").strip() or WARDROBE_PROMPTS["wardrobe_extract_prompt"]
        lines = [instruction, state["wardrobe"].strip()]
    else:
        raise ValueError("Choose Extract outfit or Edit flat lay.")
    if include:
        lines.append(f"Include {include}")
    if exclude:
        lines.append(("Remove " if target == "edit" else "Exclude ") + exclude)
    return refs, "\n".join(filter(None, lines))


def _character(state, root, action, pipe, target):
    sources, approved = state["sources"], state["approved"]
    role = action
    if action in ("portrait", "restore"):
        role = "face"
        if action == "restore":
            # A generated portrait can be the only original in older projects.
            if not sources.get("face") and state["candidates"].get("face"):
                sources["face"] = state["candidates"]["face"]
            refs = [portrait_crop(_get(root, sources, "face"), state)]
            text = ("Restore the adult face in <image1> as a tight photographic close-up. "
                    "Keep the exact identity, age, expression, hairline and natural skin detail. "
                    "Frame the head only, from hair to chin. Keep shoulders and clothing out of frame. "
                    "Do not zoom out or extend the frame.")
        elif sources.get("face"):
            refs = [_portrait(state, portrait_crop(_get(root, sources, "face"), state))]
            text = ("Turn the adult in <image1> to face the camera directly for a new frontal studio portrait. "
                    "Preserve the exact identity, facial structure, natural asymmetries, age, skin tone, "
                    "hairline and hairstyle. Center the head upright with both eyes level and looking into "
                    "the lens. Use a neutral expression, soft even lighting and a plain white background. "
                    "Show only the complete head, from the top of the hair to the chin. "
                    "Keep the neck, shoulders and clothing outside the frame.")
        else:
            refs = [_canvas(state)]
            text = ("Frontal portrait photograph of one adult looking into the camera, plain white background. "
                    "Show only the head from hair to chin. Keep shoulders and clothing outside the frame.")
        text = " ".join((text, state["identity"], state.get("portrait_prompt", ""))).strip()
    elif action == "extract":
        role = "outfit"
        refs, text = _flat_lay(state, root, target)
    elif state["mode"] == "description":
        refs, text = _manual_view(state, root, role)
    else:
        _guides(state, root)
        guide = read(root, state["prepared"][role])
        outfit = _get(root, approved, "outfit")
        body = _body(state, rear=action == "rear")
        if action == "front":
            refs = [guide, _identity(state, root), outfit]
            text = ("Edit <image1> into a photograph by replacing the grey material of this exact silhouette with "
                    "a fully dressed real adult. Keep the original outline, proportions, position, scale and pose. "
                    f"{body} Trace the waist indentation and the full volume of the chest and hips. "
                    "Leave white space between arms and torso. Use only the facial identity and hairstyle from <image2>. "
                    "Fit every garment and shoe from <image3> to the existing silhouette. "
                    "Head to toe, facing the camera, same white background.")
        elif state.get("edit_silhouette", True) and state["traits"]["breast_size"] in ("huge", "very huge"):
            # Qwen can project the entire front torso onto the back at these
            # settings. Only crop the third conditioning copy, never the approval.
            front = _get(root, _active_views(state), "front")
            h, w = front.shape[1:3]
            left = max(0, round(.5 * w - .16 * h))
            right = min(w, round(.5 * w + .16 * h))
            refs = [guide, outfit, front[:, :round(.245 * h), left:right]]
            text = ("Create a full-length color photograph of a fully dressed adult standing with their back to the camera. "
                    "Edit <image1> into a real person in that exact rear outline, pose, scale and position. "
                    "Show the back of the head, neck, shoulder blades, a smooth flat upper back tapering to the waist, "
                    f"and both heels. {body} Dress this person in all the garments and shoes from <image2> seen from behind. "
                    "Fabric lies flat across the shoulder blades. Show the back seams, rear pockets and heels. "
                    "Use <image3> only to match the hairstyle and clothing colors. Keep clear gaps between arms and torso. "
                    "White studio background.")
        else:
            refs = [guide, outfit, _get(root, _active_views(state), "front")]
            text = ("Show the back of the fully dressed adult from <image3> in a full-length color photograph. "
                    "Back to camera, looking away. Edit <image1> by filling its exact outline with this person "
                    "as seen from behind. Replace the entire surface including the head with real hair, detailed "
                    f"fabric, hands and shoes. Dress this person in all the garments from <image2>. {body} "
                    "Keep the exact waist and hip shape of <image1>, a smooth clothed back, arms out with clear "
                    "gaps next to the torso, feet visible on white.")
    if role in ("front", "rear"):
        text = " ".join(filter(None, (text, state["identity"], state["wardrobe"])))
    image = sample(pipe, state["model"]["sampler"], text, refs, seed_number(state["seed"]))
    _candidate(state, role, _face_preview(state, root, image) if role == "face" else store(root, image))


def _references(state, root):
    approved = state["approved"]
    masked = state["scene_mode"] == "masked"
    canvas, mask = _scene(state, root) if masked else (_canvas(state), None)
    if masked and not mask.any():
        raise ValueError("The placement mask is empty. Paint or import a region.")
    face = _identity(state, root)
    if masked:
        text = "Insert one person inside the marked area of image 1. Preserve the environment, perspective and lighting."
        # Mark the area only in the model input. The original crop is the compositing background.
        canvas = torch.lerp(canvas, torch.full_like(canvas, .5), mask[..., None] * .72)
    elif re.fullmatch(r"(?:a )?(?:(?:plain|solid|pure|seamless|clean) )*white(?: studio)?(?: background| backdrop)?[.!]?",
                      " ".join(state["scene"].lower().split())):
        # The blank size reference already has the requested background. Only
        # use it this way for a standalone request, never inside a longer scene.
        text = ("Create one photograph using <image1> as the seamless white studio backdrop and floor. "
                "Keep the background white edge to edge, with soft contact shadows beneath the subject and props.")
    else:
        text = "Create one new photograph. Use <image1> only for the output dimensions."
    views = _active_views(state)
    manual = state["mode"] == "description"
    description = _description(state) if manual else ""
    if state["mode"] == "proportions" or (manual and views.get("front") and views.get("rear")):
        roles = ("front", "face", "rear")
        refs = [canvas, _get(root, views, "front"), face, _get(root, views, "rear")]
        text += (" All references show ONE person. Preserve the physique and outfit of <image2>, "
                 "the exact face and hair of <image3>. Use <image4> only for details hidden in the front view. "
                 + (description if manual else _body(state)))
    else:
        roles = ("face", "outfit")
        refs = [canvas, face, _get(root, approved, "outfit")]
        if manual:
            text += (f"\nBody proportions of the adult subject: {description}\n"
                     "Use <image2> only for face, hair and age. Fit the exact outfit from <image3> to the described build.")
        else:
            text += " Match the face, hair and age of the adult in <image2>. Dress the subject in the exact outfit from <image3>."
    text += " Show this person exactly once in one continuous scene. Follow the written shot for pose and framing."
    return refs, mask, " ".join((text, state["identity"], state["wardrobe"])).strip(), roles


def _render(state, root, pipe, target, owner, *, generate=False):
    from comfy.model_management import throw_exception_if_processing_interrupted

    refs, mask, prefix, roles = _references(state, root)
    scene = state["scene"]
    if mask is None and scene.strip():
        scene = ("SCENE AND BACKGROUND\n"
                 "Use the following environment as the only setting throughout the frame. "
                 "Keep props named in the pose as objects in this setting. "
                 "Ignore locations implied by those props or shown in the character references.\n"
                 + scene.strip())
    params = settings(state, pipe)
    shared = _key([state["approved"][k] for k in roles], state["dimensions"], state["model"], params,
                  _scene_key(state) if mask is not None else "")
    if state.get("remove_background") and state["approved"]["face"] not in state["prepared"].get("isolated_faces", ()):
        shared = _key(shared, "remove_background")
    pending = state.get("pending_take", {})
    work = []
    for slot, row in enumerate(state["shots"], 1):
        if not (row["id"] == target if target else row["selected"]):
            continue
        if pending and not (generate or target) and row["id"] not in pending:
            continue
        if not row["prompt"].strip():
            raise ValueError("Review and accept a direction for every selected shot before generating.")
        prompt = "\n".join(filter(None, (prefix, row["prompt"], scene)))
        signature = _key(shared, prompt, row["seed"])
        if generate or target or row["id"] in pending or not any(
                t["key"] == signature and t.get("shot_id", row["id"]) == row["id"] for t in row["takes"]):
            work.append((slot, row, prompt, signature))
    if target and not work:
        raise ValueError("Select an existing shot to regenerate.")
    # A single regeneration owns a new folder without replacing an interrupted
    # batch. Keep take_number as the highest allocated number across reloads.
    separate_retake = bool(target and pending)
    number = state.get("pending_take_number", state["take_number"])
    if separate_retake:
        state["pending_take_number"] = number
        state["take_number"] += 1
        number = state["take_number"]
    elif work and (target or generate or any(pending.get(row["id"]) not in ("", signature)
                                            for _, row, _, signature in work)):
        state["take_number"] += 1
        number = state["take_number"]
        state.pop("pending_take_number", None)
        state["pending_take"] = {row["id"]: signature for _, row, _, signature in work}
    checkpoint(state)
    if not work:
        return
    loop = begin_loop(getattr(owner, "unique_id", "studio"), len(work), carry=[state["run"]])
    try:
        original = read(root, state["prepared"]["scene"]) if mask is not None else None
        for index, (slot, row, prompt, signature) in enumerate(work, 1):
            throw_exception_if_processing_interrupted()
            image = sample(pipe, params, prompt, refs, seed_number(row["seed"]))
            if mask is not None:
                image = torch.lerp(original, image, mask[..., None])
            if "output_picks" not in state:
                row["pick"] = len(row["takes"])
            row.pop("source_revision", None)
            row["takes"].append(dict(key=signature, image=store(root, image), prompt=prompt, seed=row["seed"],
                                     number=number, slot=slot, shot_id=row["id"], direction=row["prompt"],
                                     mask=state["prepared"]["mask"] if mask is not None else "",
                                     revision=state["revision"] + 1))
            if not separate_retake:
                del state["pending_take"][row["id"]]
                if not state["pending_take"]:
                    state.pop("pending_take_number", None)
            checkpoint(state)
            loop = replace(loop, index=index)
            if loop.control.stop.is_set() or index == len(work):
                break
            progress(loop)
    finally:
        loop.control.active = False
        progress(loop, "complete" if loop.index == len(work) else "stopped")


def perform(state, action, inputs, *, target="", uploads=None, owner=None):
    folder, pipe = inputs.get("folder_pipe") or {}, inputs.get("model_pipe") or {}
    draft = action in ("detect", "crop", "restore", "portrait") or (action == "original" and target == "face")
    if action == "new":
        state.pop("output_picks", None)
        state.pop("scene_draft", None)
        state.update(run="", revision=0, sources={}, approved={}, candidates={}, shots=[], prepared={}, view_keys={}, model={})
    state["dimensions"] = dimensions(state, inputs, use_input=action == "size")
    if action == "size":
        # A size preview is an editor change, even before the first project exists.
        invalidate(state)
        return
    if not state["run"]:
        state["run"] = create(folder, state["name"])
        state["face_history"] = []
        state.pop("pending_take_number", None)
        state.update(take_number=0, pending_take={}, extra_takes=[])
        if draft:
            checkpoint(state)
    else:
        latest = restore(state["run"])
        if latest["revision"] != state["revision"]:
            raise ValueError("Studio revision changed. Load the latest run before saving.")
        state["face_history"] = latest["face_history"]
        studio_takes.sync(state, latest)
    root = project(state["run"])
    invalidate(state)
    if action in RENDERS:
        state["model"] = {k: pipe[k] for k in ("model_name", "vae_name", "lora_names", "clip_skip") if k in pipe}
        state["model"]["sampler"] = settings(state, pipe, action)
        if pipe.get("_loader_recipe"):
            state["model"]["loader"] = pipe["_loader_recipe"]
    if action in ("new", "import"):
        _import(state, root, inputs, target, uploads)
    elif action == "original":
        _original(state, root, target)
    elif action in ("fit", "unfit"):
        _fit_view(state, root, target, undo=action == "unfit")
    elif action in ("match", "unmatch"):
        _match_view(state, root, target, pipe, undo=action == "unmatch")
    elif action == "attach":
        row = next((s for s in state["shots"] if s["id"] == target), None)
        if row is None or not uploads or len(uploads) != 1:
            raise ValueError("Choose one shot and one pose reference.")
        row.update(reference=store(root, upload(uploads[0], "poses")), draft="")
    elif action == "use_face":
        if target not in state["face_history"] or not media_path(root, target).is_file():
            raise ValueError("Choose a previously approved face from this project.")
        state["approved"]["face"] = state["candidates"]["face"] = target
    elif action == "approve":
        candidates = _active_views(state, "candidates") if target in ("front", "rear") else state["candidates"]
        if target not in ("face", "outfit", "front", "rear") or not candidates.get(target):
            raise ValueError("Choose a candidate before approving it.")
        if target == "rear" and not _active_views(state).get("front"):
            raise ValueError("Approve the front before approving the rear.")
        if target == "face":
            _approve_face(state, root)
        state["approved"][target] = candidates[target]
        if target in ("front", "rear"):
            state["view_keys"]["approved" + target] = _dependency(state, target, manual=state["mode"] == "description")
    elif action in ("crop", "detect"):
        source = _get(root, state["sources"], "face")
        if action == "detect":
            state["crop"] = detect(source, state)
        _candidate(state, "face", _face_preview(state, root, crop(source, state["crop"])))
    elif action == "guides":
        _guides(state, root)
    elif action == "placement":
        _scene(state, root)
    elif action == "plan":
        studio_takes.rebuild(state, studio_poses.plan(state, root, owner))
        if target == "describe" and state["source"] == "references":
            studio_poses.analyze(state, root, owner, "")
    elif action == "analyze":
        studio_poses.analyze(state, root, owner, target)
    elif action == "describe":
        previous = state["scene"]
        studio_poses.describe(state, root, owner)
        if target == "draft":
            state["scene_draft"], state["scene"] = state["scene"], previous
    elif action in SHOT_RENDERS:
        if action == "retake" and not target:
            raise ValueError("Select a shot to regenerate.")
        _render(state, root, pipe, target, owner, generate=action == "generate")
        return
    elif action in RENDERS:
        _character(state, root, action, pipe, target)
    elif action != "save":
        raise ValueError("Unknown Character Studio operation.")
    invalidate(state)
    if not draft:
        # Commit single-image renders only with their finished candidate.
        # A cancelled sampler cannot return a new revision to the editor.
        checkpoint(state, refresh=action == "save")


def outputs(state):
    root = project(state["run"])
    invalidate(state)
    picked = studio_takes.picked(state)
    images = [read(root, take["image"]) for _, take in picked]
    masks = [read(root, take["mask"]) if take["mask"] else torch.zeros(image.shape[:3])
             for (_, take), image in zip(picked, images, strict=True)]
    approved = state["approved"]
    if state["mode"] != "simple":
        approved = {"face": approved.get("face"), "outfit": approved.get("outfit"), **_active_views(state)}
    refs = [read(root, approved[k]) if approved.get(k) else None for k in ("face", "outfit", "front", "rear")]
    return (images, *refs, masks, [t["prompt"] for _, t in picked], [int(t["seed"]) for _, t in picked],
            [take.get("shot_id", key) for key, take in picked], state["run"], json.dumps(persistent(state), ensure_ascii=False),
            *output_paths(root, state["name"]))
