"""Portable scene observation contract, independent of video generation models."""

import json
import re
from collections.abc import Mapping

from ..scene.scene_motion_text import framed_motion, transferred_scene_text, unconfirmed_piercing, without_backdrop
from .task_library import get_task, load_catalog
from .task_stages import render

_MAX_SCENE_JSON = 65536

SCENE_MOTION_TASK = "Scene Motion Analysis"
SCENE_DESCRIPTION_TASK = "Scene Description (T2V)"
_SCENE_MODES = {"scene_motion": "motion", "scene_transfer": "motion", "scene_description": "full"}


class _SceneModes(Mapping):
    def __getitem__(self, task):
        definition = get_task(task)
        mode = _SCENE_MODES.get(definition.handler) if definition and not definition.raw_output else None
        if mode is None:
            raise KeyError(task)
        return mode

    def __iter__(self):
        return iter(task.name for task in load_catalog().tasks.values() if task.handler in _SCENE_MODES and not task.raw_output)

    def __len__(self):
        return sum(1 for _ in self)


SCENE_TASK_MODES = _SceneModes()

# Task files describe the content. The loader chooses the observation fields
# for each request and binds the result to the original scene and window.
_OBSERVATIONS = {
    "performance_prompt": "a complete natural English paragraph for video generation",
    "framing": "visible shot size, composition and angle",
    "camera_motion": "visible camera path, static or uncertain",
    "start_pose": "position already present in the first sample",
    "end_pose": "position in the final sample",
    "actions": "list of distinct visible actions in order",
    "gaze_expression": "list of visible gaze and expression changes",
    "uncertainties": "list of specific limits of the evidence",
}


def observation_request(task_name, accepted, issue=None, *, target_traits=""):
    """Ask for only missing content, leaving identifiers and metadata to Python."""
    fields = {key: rule for key, rule in _OBSERVATIONS.items() if key not in accepted}
    full = SCENE_TASK_MODES[task_name] == "full"
    if not issue and full:
        fields["appearance"] = "one string describing visible subjects, setting, lighting and style"
    task = get_task(task_name)
    if "performance_prompt" in fields:
        fields["performance_prompt"] = render(task, "full_scene" if full else "motion")
    if target_traits and "target_prompt" not in accepted:
        fields["target_prompt"] = render(task, "transfer") + " " + json.dumps(target_traits, ensure_ascii=False)
    reason = f"Correct this issue: {issue}.\n" if issue else ""
    if not full:
        # Ask for the crop before the paragraphs, and both paragraphs before
        # the audit. Some models stop after the first few fields.
        if "framing" in fields:
            fields["framing"] = (
                "one short opening sentence giving shot size, placement and visible extent. "
                "Only report a partial face when a frame edge crosses it. In that case give the visible fraction, "
                "edge and landmark. Check that the top and bottom of the crop agree with the visible body parts. "
                "Use geometry only. Exclude hair, clothing, accessories and background."
            )
        order = ("framing", "performance_prompt", "target_prompt")
        fields = {key: fields[key] for key in order if key in fields} | fields
        if "target_prompt" in fields or "performance_prompt" in fields:
            prior = [accepted[key] for key in order[:2] if key in accepted]
            if prior:
                reason += "Keep this accepted shot evidence: " + json.dumps(prior, ensure_ascii=False) + "\n"
    return (
        reason + "Return one JSON object with only these fields. Use strings for descriptions, "
        "and arrays of strings for lists. Empty lists are valid. Omit IDs, timing and metadata.\n"
        + "\n".join(f"{key}: {rule}" for key, rule in fields.items())
    )


# A bounded contract check for common appearance leaks, not a semantic classifier.
# Generic hair/face contact and expressions remain valid motion observations.
_APPEARANCE_IN_MOTION = re.compile(
    r"\b(?:woman|man|girl|boy|she|he|her|his|hers|blond[e]?|brunette|redhead|wearing|dressed in|clad in)\b"
    r"|\b(?:black|white|gr[ae]y|brown|blue|green|red|yellow|orange|purple|pink|teal|auburn|silver)\s+(?:eyes?|hair|skin)\b"
    r"|\b(?:nose|septum|lip|eyebrow|ear)\s+(?:rings?|studs?|piercings?)\b"
    r"|\bhair\s+(?:(?:tied|styled|pulled)\s+)?(?:up\s+)?in\s+(?:(?:a|an|one|two|high|low|messy|tight|\d+)\s+)*(?:buns?|ponytails?|pigtails?|braids?)\b",
    re.IGNORECASE,
)

# Advisory only. A valid paragraph with source cues stays available to the user.
_MOTION_SOURCE_CUE = re.compile(
    r"\b(?:mouth(?:s|ed|ing)?|lips?|lip[- ]?sync\w*|teeth|tongue\w*|jaws?|"
    r"smil(?:e[sd]?|ing)|grin(?:s|ned|ning)?|snarl\w*|smirk\w*|pucker\w*|pout\w*|"
    r"hair(?:styles?)?|ponytails?|braids?|clothing|outfits?|shirts?|jackets?|hoodies?|sleeves?)\b",
    re.IGNORECASE,
)

_PERFORMANCE_LABELS = re.compile(
    r"\b(?:framing|camera(?: motion)?|(?:start|end|opening|final) pose(?:, already present)?|"
    r"motion|actions?(?: in order)?|expression|gaze(?: and expression)?)\s*:",
    re.IGNORECASE,
)


def performance_prompt_issue(text):
    if not isinstance(text, str) or not text.strip():
        return "performance_prompt is required: write a concise visual performance paragraph in this response"
    if "\n" in text.strip() or _PERFORMANCE_LABELS.search(text):
        return "performance_prompt must be one natural paragraph without field labels or lists"
    return None


# Ask for a corrected snapshot instead of silently turning an action into a pose.
# Participles such as "raised", "turned" and "pointing" remain valid positions.
_MOVEMENT_IN_POSE = re.compile(
    r"\b(?:raises?|raising|lifts?|lifting|lowers?|lowering|moves?|moving|"
    r"brings?|bringing|reaches?|reaching|turns?|turning|rotates?|rotating|"
    r"begins?|beginning|starts?|starting|puts?|placing)\b",
    re.IGNORECASE,
)


def scene_context_ids(prompt):
    try:
        value, _ = json.JSONDecoder().raw_decode((prompt or "").lstrip())
    except ValueError:
        return 0, 0
    if isinstance(value, dict) and all(type(value.get(key)) is int for key in ("scene_id", "window_id")):
        return value["scene_id"], value["window_id"]
    return 0, 0


def scene_caption_response(text, prompt, task_name, visual_text=None):
    """Package task text without making the model generate a JSON contract.

    scene_caption v1 is a portable text envelope, not a structured pose audit.
    Consumers use performance_prompt and retain source_response for review.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("The model returned no scene description")
    scene_id, window_id = scene_context_ids(prompt)
    paragraph = visual_text if isinstance(visual_text, str) and visual_text.strip() else text
    if visual_text:
        paragraph = re.sub(r"^\s*\[Shot\s+1\]\s*", "", paragraph, flags=re.IGNORECASE)
    return json.dumps(
        {
            "format": "scene_caption",
            "version": 1,
            "scene_id": scene_id,
            "window_id": window_id,
            "description_mode": "full",
            "source_task": task_name,
            "performance_prompt": " ".join(paragraph.split()),
            "source_response": text,
        },
        ensure_ascii=False,
    )


def filter_scene_images(image, positions):
    """Exclude exact black samples while retaining their original selection positions."""
    if len(positions) != len(image):
        raise ValueError("Scene image positions must match the prepared image count")
    # Exact decoded black only. Dark scenes and images with any visible pixel
    # must not be classified as empty by an arbitrary brightness threshold.
    counts = image.flatten(1).count_nonzero(dim=1).tolist()
    kept = [index for index, count in enumerate(counts) if count]
    omitted = tuple(position for position, count in zip(positions, counts) if not count)
    filtered = image[kept] if omitted else image
    return filtered, tuple(positions[index] for index in kept), omitted


def scene_request_prompt(prompt, image, positions=None):
    """Give the model measured image ordinals after resizing and stride selection."""
    if image is None or not len(image):
        return prompt
    raw = (prompt or "").lstrip()
    suffix = ""
    try:
        context, end = json.JSONDecoder().raw_decode(raw)
        if not isinstance(context, dict):
            raise TypeError("context is not an object")
        suffix = raw[end:]
    except (TypeError, ValueError):
        context = {"scene_id": 0, "window_id": 0, "source_context": prompt or ""}
    positions = tuple(range(len(image))) if positions is None else positions
    for key in ("frame_indices", "frame_seconds"):
        values = context.get(key)
        if isinstance(values, list) and positions and max(positions) < len(values):
            context[key] = [values[position] for position in positions]
    context["request_images"] = {
        "count": len(image),
        "order": "supplied chronological order",
        "first_image": 1,
        "last_image": len(image),
        "positions": list(positions),
        "pose_evidence": (
            f"Read start_pose from image 1 and end_pose from image {len(image)}. Describe only these supplied images."
        ),
    }
    return json.dumps(context, ensure_ascii=False) + suffix


def black_scene_observation(prompt, task_name=SCENE_MOTION_TASK):
    """A window with no nonblack samples needs no model inference."""
    scene_id, window_id = scene_context_ids(prompt)
    return json.dumps(
        {
            "scene_id": scene_id,
            "window_id": window_id,
            **{key: "not visible" for key in ("framing", "camera_motion", "start_pose", "end_pose")},
            **({"appearance": "not visible"} if SCENE_TASK_MODES.get(task_name) == "full" else {}),
            "description_mode": SCENE_TASK_MODES[task_name],
            "actions": [],
            "gaze_expression": [],
            "uncertainties": ["All selected frames are fully black; model inference was skipped."],
            "performance_prompt": "Black screen.",
        }
    )


def parse_scene_response(text):
    """Accept one complete object with an optional prose/code-fence envelope."""
    if not isinstance(text, str) or len(text) > _MAX_SCENE_JSON:
        raise ValueError("Expected scene JSON text smaller than 64 KiB")
    raw = text.strip()
    start = raw.find("{")
    # Never choose one object out of an array, multiple replies or broken JSON.
    if start < 0 or any(char in raw[:start] for char in "{}[]"):
        raise ValueError("Expected one scene JSON object")
    value, end = json.JSONDecoder(object_pairs_hook=_unique_scene_fields).raw_decode(raw, start)
    if raw[end:].strip() not in ("", "```"):
        raise ValueError("Unexpected content after scene JSON")
    # Normalize the same way for contract checks and emitted observations, so
    # a scalar phrase needs no correction inference. Preserve its full wording.
    if isinstance(value, dict):
        # A retry may put the missing audit under one "observation" object.
        # Only accept known fields. IDs and picture binding belong to the job.
        nested = value.get("observation")
        if isinstance(nested, dict) and not {"scene_id", "window_id"}.intersection(nested):
            for key in _OBSERVATIONS:
                if key in nested:
                    value.setdefault(key, nested[key])
            value.pop("observation")
        for key in ("actions", "gaze_expression", "uncertainties"):
            if isinstance(value.get(key), str):
                value[key] = [value[key]] if value[key].strip() else []
    return value


_TRUNCATED_SCENE_NOTICE = "The model stopped inside performance_prompt."
TRUNCATED_SCENE_WARNING = _TRUNCATED_SCENE_NOTICE + " Review the retained text and any unreported audit fields."
_SENTENCES = re.compile(r"(?<=[.!?])(?:\s+|$)")
_CLAUSES = re.compile(r"(?<=[,;.!?])(?:\s+|$)|(?<=[,;])(?=[^\W\d_])|[\r\n]+")
_WORDS = re.compile(r"\s+")


def has_recovered_scene_text(value):
    # The first sentence also identifies observations saved with the earlier wording.
    return any(isinstance(w, str) and w.startswith(_TRUNCATED_SCENE_NOTICE) for w in value.get("review_warnings") or ())


def _repeating_tail(parts):
    """Find the longest verbatim suffix with at least four cycles and 160 characters."""
    # On the reversed sequence a repeated tail is a periodic prefix. Its period
    # is its length minus the longest matching prefix/suffix (KMP prefix table).
    # This also handles replies that end partway through a cycle in linear time.
    tail = parts[::-1]
    borders = [0] * len(tail)
    characters = 0
    found = None
    for index, part in enumerate(tail):
        characters += len(part)
        if index == 0:
            continue
        matched = borders[index - 1]
        while matched and part != tail[matched]:
            matched = borders[matched - 1]
        if part == tail[matched]:
            matched += 1
        borders[index] = matched
        length = index + 1
        period = length - matched
        if length >= 4 * period and characters >= 160:
            found = len(tail) - length, period
    return found


def _scene_draft(paragraph, keep_fragment):
    """Keep complete observations, collapsing only a confirmed loop at the unfinished end."""
    kept = []
    remainder = paragraph
    looping = False
    for boundary in (_SENTENCES, _CLAUSES, _WORDS):
        # Respect the most informative boundaries first. Only the unfinished
        # sentence is split into clauses, and only its last clause into words.
        *parts, unfinished = boundary.split(remainder)
        parts = [" ".join(part.split()) for part in parts if part.strip()]
        span = _repeating_tail(parts)
        if span is not None:
            start, period = span
            block = parts[start : start + period]
            fragment = " ".join(unfinished.split())
            # A fresh movement following an earlier loop deserves to finish.
            if not fragment or any(part.startswith(fragment) for part in block):
                kept.extend(parts[:start])
                # Preserve every word inside a phrase. A whole observation such
                # as a steady gaze between two gestures only needs one copy.
                kept.extend(block if boundary is _WORDS else dict.fromkeys(block))
                looping = True
                break
        if boundary is not _WORDS:
            kept.extend(parts)
            remainder = unfinished
    if kept:
        complete = " ".join(kept)
        if complete.endswith((",", ";")):
            complete = complete.rstrip(",;") + "."
        return complete, looping, False
    fragment = " ".join(paragraph.split())
    return (fragment, False, True) if keep_fragment and fragment else None


def _unique_scene_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Ambiguous duplicate scene fields")
    return fields


def recover_scene_paragraph(text, expected_ids, task_name, *, keep_fragment=False) -> tuple[str, bool] | None:
    """Recover readable text from the unfinished performance paragraph of this exact scene."""
    if not isinstance(text, str) or len(text) > _MAX_SCENE_JSON:
        return None
    raw = re.sub(r"^```(?:json)?\s*", "", text.lstrip(), flags=re.IGNORECASE)
    if not raw.startswith("{"):
        return None
    # Close only a string and its outer object. Optionally drop an escape cut
    # in half by the token limit. Arrays, broken prefixes and concatenated
    # replies cannot be repaired by this suffix.
    ends = [len(raw)]
    escape = re.search(r"\\(?:u[0-9a-fA-F]{0,3})?\Z", raw[-5:])
    if escape:
        ends.append(len(raw) - len(escape[0]))
    for end in ends:
        try:
            fields = json.loads(raw[:end] + '"}', object_pairs_hook=_unique_scene_fields, strict=False)
            break
        except ValueError:
            continue
    else:
        return None
    if (
        next(reversed(fields), None) != "performance_prompt"
        or not isinstance(fields["performance_prompt"], str)
        or any(
            key in fields and (type(fields[key]) is not int or fields[key] != expected)
            for key, expected in zip(("scene_id", "window_id"), expected_ids, strict=True)
        )
    ):
        return None
    draft = _scene_draft(fields["performance_prompt"], keep_fragment)
    if draft is None or not any(char.isalnum() for char in draft[0]):
        return None
    retained, looping, unfinished = draft
    value = {key: fields.get(key, "Unreported") for key in ("framing", "camera_motion", "start_pose", "end_pose")}
    for key in ("actions", "gaze_expression", "uncertainties"):
        value[key] = fields.get(key, [])
    if "appearance" in fields:
        value["appearance"] = fields["appearance"]
    value.update(
        scene_id=expected_ids[0],
        window_id=expected_ids[1],
        performance_prompt=retained,
        description_mode=SCENE_TASK_MODES[task_name],
        review_warnings=[TRUNCATED_SCENE_WARNING],
    )
    if looping:
        value["review_warnings"].append("A repeated passage was collapsed.")
    if unfinished:
        value["review_warnings"].append(
            "The paragraph has no complete ending. Its unfinished wording is kept for editing."
        )
    if value["description_mode"] == "motion" and isinstance(value["framing"], str):
        clean_motion_fields(value)
        value["performance_prompt"] = framed_motion(value["performance_prompt"], value["framing"])
    recovered = json.dumps(value, ensure_ascii=False)
    if scene_contract_issue(recovered, expected_ids, task_name, check_content=False):
        return None
    return recovered, looping


def clean_motion_fields(fields):
    """Remove mask fill before accepting fields so empty answers can be retried."""
    for key in (*_OBSERVATIONS, "target_prompt"):
        value = fields.get(key)
        if isinstance(value, str):
            fields[key] = without_backdrop(value)
        elif isinstance(value, list) and all(isinstance(item, str) for item in value):
            fields[key] = list(filter(None, map(without_backdrop, value)))


def complete_scene_draft(fields, target_traits, *, ignore=False, final=False, edited=False, motion_task=True):
    """Return the automatic target, if any, so later corrections can refresh it."""
    if ignore:
        for key in ("framing", "camera_motion", "start_pose", "end_pose"):
            if not fields.get(key, "").strip():
                fields[key] = "Unreported"
        for key in ("actions", "gaze_expression", "uncertainties"):
            fields.setdefault(key, [])
    if not motion_task:
        return
    framing = fields.get("framing", "")
    motion = fields.get("performance_prompt", "").strip()
    if motion and not edited:
        fields["performance_prompt"] = framed_motion(motion, framing)
    if not target_traits:
        return
    target = fields.get("target_prompt", "").strip()
    if not motion and target and ignore:
        fields["performance_prompt"] = transferred_scene_text(target, [target_traits])
    elif motion and (
        (not target and (ignore or final))
        or (not edited and (target.split() == motion.split() or unconfirmed_piercing(target, target_traits)))
    ):
        # Reuse the observed movement and known target without asking for
        # another performance when the model copied source details.
        neutral = transferred_scene_text(motion, [target_traits])
        if neutral:
            fields["target_prompt"] = framed_motion(neutral, framing, target_traits, recover=True)
            return fields["target_prompt"]
        fields.pop("target_prompt", None)
    elif target and not edited:
        fields["target_prompt"] = framed_motion(target, framing, target_traits)


def scene_contract_issue(text, expected_ids, task_name=None, *, check_content=True):
    try:
        value = parse_scene_response(text)
    except (ValueError, AttributeError):
        return "response must be complete JSON"
    if not isinstance(value, dict):
        return "response must be one JSON object"
    if any(
        type(value.get(key)) is not int or value[key] != expected
        for key, expected in zip(("scene_id", "window_id"), expected_ids)
    ):
        return "scene_id/window_id must match the supplied context"
    mode = SCENE_TASK_MODES.get(task_name, value.get("description_mode"))
    fields = ("framing", "camera_motion", "start_pose", "end_pose")
    # Task-marked generation uses performance_prompt; the separate appearance
    # audit can be absent or retained as metadata without correction inference.
    if mode not in ("motion", "full"):
        fields += ("appearance",)
    if any(not isinstance(value.get(key), str) or not value[key].strip() for key in fields):
        return "all observation strings need visible facts or an explicit uncertainty, not blank placeholders"
    if any(
        not isinstance(value.get(key), list) or any(not isinstance(item, str) for item in value[key])
        for key in ("actions", "gaze_expression", "uncertainties")
    ):
        return "actions, gaze_expression and uncertainties must be lists of strings"
    if not isinstance(value.get("performance_prompt"), str) or not value["performance_prompt"].strip():
        return performance_prompt_issue(value.get("performance_prompt"))
    if not check_content:
        return None
    if mode == "motion" and "appearance" in value:
        return "omit the appearance field entirely; image-to-video needs no source appearance audit"
    issue = performance_prompt_issue(value.get("performance_prompt"))
    issues = [issue] if issue else []
    if (
        mode == "full"
        and "appearance" in value
        and (not isinstance(value["appearance"], str) or not value["appearance"].strip())
    ):
        issues.append("Appearance audit is blank or not text; retained for review. Generation uses performance_prompt.")
    if mode == "motion" and _MOTION_SOURCE_CUE.search(value["performance_prompt"]):
        issues.append(
            "Source mouth, hair or clothing detail in performance_prompt. Review the part prompt before rendering."
        )
    for key in ("start_pose", "end_pose"):
        if _MOVEMENT_IN_POSE.search(value[key]):
            issues.append(
                f"{key} describes movement into a pose; describe only the position already present "
                "in that boundary frame. Put movement in actions only if visible between frames, "
                "and do not invent preparation or restart a gesture already underway"
            )
    for key in (
        "framing",
        "camera_motion",
        "start_pose",
        "end_pose",
        "actions",
        "gaze_expression",
        "performance_prompt",
    ):
        entry = value.get(key)
        entries = entry if isinstance(entry, list) else [entry]
        if mode != "full" and any(isinstance(item, str) and _APPEARANCE_IN_MOTION.search(item) for item in entries):
            issues.append(
                f"{key} contains source appearance or gendered wording; omit those details and use the subject/they/their with neutral body motion, camera geometry or expression in {key}"
            )
    return "; ".join(issues) or None


def tag_scene_description(text, task_name, issue=None, review_issue=None):
    """Record the actual selected task policy, never trust a model-supplied mode."""
    try:
        value = parse_scene_response(text)
    except (ValueError, AttributeError):
        return text
    if not isinstance(value, dict):
        return text
    value["description_mode"] = SCENE_TASK_MODES[task_name]
    value.pop("contract_error", None)
    value.pop("review_warnings", None)
    if issue:
        value["contract_error"] = issue
    elif review_issue:
        value["review_warnings"] = [review_issue]
    return json.dumps(value, ensure_ascii=False)


def encode_scene_evidence(value, evidence):
    """Optional review copies must fit within the scene collector's response limit."""
    result = json.dumps({**value, "input_evidence": evidence}, ensure_ascii=False)
    if len(result) <= _MAX_SCENE_JSON:
        return result
    has_original_windows = any("model_camera_wording" in window for window in evidence.get("windows", ()))
    if not has_original_windows and "synthesis_model_camera_wording" not in evidence:
        return result
    compact = {key: data for key, data in evidence.items() if key != "synthesis_model_camera_wording"}
    compact["windows"] = [
        {key: data for key, data in window.items() if key != "model_camera_wording"} for window in evidence["windows"]
    ]
    compact["model_camera_wording_omitted_for_size"] = True
    return json.dumps({**value, "input_evidence": compact}, ensure_ascii=False)


def attach_input_evidence(
    text, *, positions, image, handling, longest_side, every_nth, omitted_positions=(), camera_window=None
):
    """Attach measured request metadata; never ask the model to invent it."""
    try:
        value = parse_scene_response(text)
    except (ValueError, AttributeError):
        return text
    if not isinstance(value, dict) or image is None:
        return text
    if len(positions) != len(image):
        raise ValueError("Scene evidence positions must match the sent image count")
    evidence = {
        "positions": list(positions),
        "image_count": len(image),
        "width": image.shape[2],
        "height": image.shape[1],
        "image_handling": handling,
        "longest_side": longest_side,
        "every_nth": every_nth,
        "omitted_black_positions": list(omitted_positions),
    }
    if not len(image) and omitted_positions:
        evidence["skipped_reason"] = "all_black"
    if camera_window:
        evidence["windows"] = [camera_window]
    return encode_scene_evidence(value, evidence)
