"""Preserve authored H3 and collect only missing semantic content."""

import re

from .h3_story import story_visual
from .result_review import review, unusable
from .task_library import get_task
from .task_stages import render as render_stage
from .tasks import get_system_prompt, push_system_prompt_override, reset_system_prompt_override

FIELDS = ("integrated_multimodal_description", "overall_soundscape", "non_diegetic_music")
LABELS = re.compile(r"(?im)^[ \t]*(" + "|".join(FIELDS) + r"):[ \t]*")
SHOTS = re.compile(r"(?i)\[\s*shot\s+\d+\s*\]")
SILENT = re.compile(r"(?i)^(?:n/?a|none|no (?:sounds?|audio|(?:background )?music)|silence|silent)\.?$")
SOUND_REQUEST = re.compile(
    r"(?i)\b(?:matching\s+(?:sounds?|soundscape|audio|foley)|"
    r"(?:include|add|with|describe|generate|create) (?:\w+ ){0,3}(?:sound effects|soundscape|foley))\b"
)
SOUND_PLACEHOLDER = re.compile(
    r"(?i)(?:(?:sound|audio|sfx)\s*:\s*)?matching\s+(?:sounds?|sound effects|soundscape|audio|foley)[.!]?"
)
SOUND_HEADING = re.compile(
    r"(?im)^[ \t]*(?:[-*] )?(?:\*\*)?(?:(?:overall[ _-])?sound(?:s|scape| effects| design)?|audio|sfx|foley)"
    r"(?:\*\*)?[ \t]*:(?:\*\*)?[ \t]*"
)
MUSIC_HEADING = re.compile(
    r"(?im)^[ \t]*(?:[-*] )?(?:\*\*)?(?:non[ _-]diegetic[ _-]music|(?:background )?music)"
    r"(?:\*\*)?[ \t]*:(?:\*\*)?[ \t]*"
)


def _audio_headings(text):
    # A standalone audio heading is a field even when the writer uses plain English.
    text = SOUND_HEADING.sub("overall_soundscape: ", str(text or "").strip())
    return MUSIC_HEADING.sub("non_diegetic_music: ", text)


def _empty_sound(value):
    return not value or SILENT.fullmatch(value) or SOUND_PLACEHOLDER.fullmatch(value.strip("\"' *"))


def visual_issue(visual, brief=""):
    shots = SHOTS.split(visual)
    if len(shots) > 1 and not shots[0].strip():
        shots.pop(0)
    seen = set()
    for shot in shots:
        signature = tuple(re.findall(r"\w+", shot.casefold()))
        if not signature or unusable(shot, brief) or SILENT.fullmatch(shot.strip()):
            return "missing or incomplete visual action"
        if signature in seen:
            return "repeated shot"
        seen.add(signature)
    return ""


def complete(
    generate, brief, normalize, *, task_name=None, story_mode=False, previous=(), initial=None, direction=None
):
    task = get_task(task_name) if task_name else None
    brief = str(brief or "")
    # A planned clip's short beat can omit directions from the original user brief.
    audio = str(direction or brief)
    silent_audio = bool(
        re.search(r"(?i)\b(?:no|without) (?:any )?(?:matching )?(?:audio|sounds?)\b(?! effects)", audio)
    )
    mute = silent_audio or bool(
        re.search(
            r"(?i)\b(?:(?:no|without) (?:a |any )?(?:background |non[- ]diegetic )?(?:music|score|soundtrack)|silent film)\b",
            audio,
        )
    )
    score = not mute and (
        story_mode
        or re.search(
            r"(?i)\b(?:original score|(?:add|include|with|compose|write|create) (?:an? )?(?:\w+ ){0,3}(?:music|score|soundtrack))\b",
            audio,
        )
    )
    sound = not silent_audio and bool(SOUND_REQUEST.search(audio))
    prior = {
        tuple(re.findall(r"\w+", part.casefold()))
        for clip in previous
        for part in SHOTS.split(LABELS.split(clip)[2] if LABELS.match(clip) else clip)
        if part.strip()
    }
    accepted = {}

    def collect(text, wanted, *, edited=False):
        raw = _audio_headings(text)
        labels = list(LABELS.finditer(raw))
        fields = {}
        duplicate = set()
        for i, match in enumerate(labels):
            key = match[1].lower()
            body = raw[match.end() : labels[i + 1].start() if i + 1 < len(labels) else None].strip()
            if key in fields:
                if key == FIELDS[1] and not silent_audio:
                    if _empty_sound(body):
                        continue
                    if _empty_sound(fields[key]):
                        fields[key] = body
                        continue
                duplicate.add(key)
            fields[key] = body
        prose = FIELDS[0] not in fields
        if not labels:
            fields[wanted[0] if len(wanted) == 1 else FIELDS[0]] = raw
        elif prose and raw[: labels[0].start()].strip():
            fields[FIELDS[0]] = raw[: labels[0].start()].strip()
        result = {} if edited else accepted.copy()
        for key in wanted:
            value = fields.get(key, "")
            if key in duplicate:
                continue
            if key == FIELDS[0]:
                clean = story_visual(value)
                if (
                    visual_issue(clean, "" if edited or labels else brief)
                    or unusable(value, "" if edited or labels else brief)
                    or any(
                        tuple(re.findall(r"\w+", part.casefold())) in prior
                        for part in SHOTS.split(clean)
                        if part.strip()
                    )
                ):
                    continue
                result[key] = clean
            elif key not in fields and (
                (key == FIELDS[2] and not score) or (key == FIELDS[1] and not sound and prose and FIELDS[0] in fields)
            ):
                result[key] = "N/A"
            elif not unusable(value):
                silent = SILENT.fullmatch(value)
                if key == FIELDS[2] and ((score and silent) or (mute and not silent)):
                    continue
                if key == FIELDS[1]:
                    if (sound and silent) or (silent_audio and not silent):
                        continue
                    if SOUND_PLACEHOLDER.fullmatch(value.strip("\"' *")):
                        continue
                    if prose and FIELDS[0] not in fields and re.search(r"(?i)\[shot(?: \d+)?\]", value):
                        # Audio-first drafts sometimes run directly into unlabeled visual shots.
                        continue
                if re.search(r"(?i)\b(?:no music|silence)\b.+\b(?:score|music plays|melody)\b", value):
                    continue
                result[key] = value
        return result

    def render(fields):
        return "\n\n".join(f"{key}: {fields.get(key, '')}" for key in FIELDS)

    def missing():
        return [key for key in FIELDS if key not in accepted]

    def generate_with(instruction):
        token = push_system_prompt_override(instruction)
        try:
            return generate()
        finally:
            reset_system_prompt_override(token)

    def retry():
        wanted = missing()
        instruction = render_stage(task, "h3_retry", accepted=render(accepted), missing=", ".join(wanted))
        if prior:
            instruction += "\nDo not repeat a previous shot. Complete this clip’s new action."
        if silent_audio:
            instruction += "\nThe user requested no audio. Use N/A for soundscape and music."
        elif sound and FIELDS[1] in wanted:
            instruction += "\n" + render_stage(task, "sound_direction")
        if FIELDS[2] in wanted and not silent_audio:
            if score:
                instruction += "\nDescribe the requested musical score."
            elif mute:
                instruction += "\nThe user requested no music. Use N/A for non_diegetic_music only."
        return generate_with(instruction)

    if initial is not None:
        text, data = initial
    elif sound and task_name:
        instruction = (
            get_system_prompt(task_name)
            + "\n\nWrite the visual action first. "
            + render_stage(task, "sound_direction")
            + " Finish with a separate non_diegetic_music: line. Use N/A there unless music is requested."
        )
        text, data = generate_with(instruction)
    else:
        text, data = generate()
    accepted.update(collect(text, FIELDS))
    if not missing():
        normalized = normalize(_audio_headings(text))
        if (
            accepted[FIELDS[0]] in " ".join(normalized.split())
            and tuple(m[1].lower() for m in LABELS.finditer(normalized)) == FIELDS
            and normalized.startswith("integrated_multimodal_description: [Shot 1]")
        ):
            return normalized, data
        return render(accepted), data
    text, data = retry()
    accepted.update(collect(text, missing()))
    if not missing():
        return render(accepted), data

    def validate(draft):
        fields = collect(draft, FIELDS, edited=True)
        if len(fields) != len(FIELDS):
            raise ValueError(
                "Correct missing, repeated or conflicting content in "
                + ", ".join(key for key in FIELDS if key not in fields)
            )
        return render(fields)

    reason = "Incomplete H3 result after one retry. Check " + ", ".join(missing())

    def keep_fields(text):
        parts = LABELS.split(_audio_headings(text))
        if tuple(key.lower() for key in parts[1::2]) != FIELDS or not all(item.strip() for item in parts[2::2]):
            raise ValueError("Supply the three H3 fields in order. Use N/A for silent audio.")
        return render(dict(zip(FIELDS, (value.strip() for value in parts[2::2]), strict=True)))

    return review(
        render(accepted), reason, validate, lambda: render(collect(retry()[0], missing())), ignore=keep_fields
    ), data
