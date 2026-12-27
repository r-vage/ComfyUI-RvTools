"""Compose individual stills from the task's templates and ordered sources."""

import re

from .generation_control import check_cancelled
from .h3_story import plan_story_beats
from .photo_subject import missing_traits, split_traits
from .prompt_flow import planning_prompt
from .result_review import review
from .settings_pipe import append_user_guidance
from .task_stages import render
from ..runtime.logger import log

_DRAFT = re.compile(r"(?im)^[ \t#*_]*(?:<think>|thinking process\s*[*_]*[:：])")


def _ordered_scenes(scenes):
    return "Scene directions in order:\n" + "\n".join(f"{i}. {item}" for i, item in enumerate(scenes, 1))


def prepare(prompts, guidance, *, separate_shots=None):
    """Treat a real list as ordered scene cues. A multiline string is still one brief."""
    items = [prompts] if isinstance(prompts, str) else prompts
    if len(items) <= 1:
        return append_user_guidance(items[0] if items else "", guidance), ()
    if not any(item.strip() for item in items):
        return guidance, ()
    scenes = tuple(item.strip() or "Invent a connecting moment." for item in items)
    if separate_shots in (0, len(scenes)):
        # With appearance supplied separately, a later pose must not bleed into an earlier shot.
        return guidance, scenes
    return append_user_guidance(_ordered_scenes(scenes), guidance), scenes


def _answer(task, generate, request):
    """Only an absent answer needs recovery. Leave creative choices to the author."""

    def ask(prompt):
        text = (generate(prompt)[0] or "").strip()
        return "" if _DRAFT.search(text) else text

    def retry():
        return ask(request + "\n\n" + render(task, "retry"))

    def nonempty(text):
        if not text.strip() or _DRAFT.search(text):
            raise ValueError(f"{task.name} needs a final answer. Enter text or retry.")
        return text.strip()

    text = ask(request) or retry()
    return text or review("", f"{task.name} returned no final answer.", nonempty, retry, ignore=nonempty)


def _sentence(text):
    return text + "." if text and not text.endswith((".", "!", "?", "。", "！", "？")) else text


def _picture_detail(reply, opening_words):
    """Keep only the continuation if the writer copied the entire shared opening."""
    if not opening_words:
        return reply
    # Allow line breaks in the copied text and preserve the rest of the reply verbatim.
    size = len(opening_words)
    parts = reply.split(maxsplit=size)
    if parts[:size] != opening_words:
        return reply
    return parts[size] if len(parts) > size else ""


def write(task, brief, count, scenes, generate, write_text, *, has_reference=False, profile=None):
    """Read shared sources once. Simple mode sends the original picture with each cue."""
    if type(count) is not int or count < 0:
        raise ValueError("Story clips must be a nonnegative integer (0 = automatic).")
    narrative = task.handler == "image_narrative"
    simple = task.definition.get("series_mode") == "simple"
    brief = (brief or "").strip()
    cues = _ordered_scenes(scenes) if scenes else ""
    assignment = brief.removeprefix(cues).strip().removeprefix("Additional user guidance:\n") if cues else brief
    traits = [] if narrative else split_traits(assignment)[1]
    subject = wardrobe = notes = setting = opening = ""
    if profile is not None:
        subject, wardrobe, setting = profile.subject, profile.wardrobe, profile.setting
        opening = _sentence(subject)
        if profile.assigned_outfit or not narrative:
            opening = f"{opening} {_sentence(wardrobe)}".strip()
        else:
            notes = wardrobe
    elif not simple and count != 1:
        with planning_prompt(render(task, "subject")):
            description = _answer(task, generate, brief)
        if narrative:
            subject, _, notes = description.partition("|")
            subject, notes = subject.strip(), notes.strip()
        else:
            subject = ", ".join(part.strip() for part in description.split("|") if part.strip() not in ("", "-"))
        opening = _sentence(subject)

    source = ""
    if opening or notes or setting:
        source = render(
            task, "source", subject=subject, wardrobe=wardrobe, setting=setting, notes=notes, opening=opening
        )

    moments = scenes
    if not simple and count != 1 and (narrative or not scenes or count and count != len(scenes)):
        target = count or (len(scenes) if narrative else 0)
        plan = "\n\n".join(filter(None, (brief, source)))
        moments = plan_story_beats(
            plan, target, write_text, direction=render(task, "outline", total=target or "auto"), stills=True
        )
        if not moments:
            log.warning(task.name, "No numbered outline. Using the supplied directions.", notify=True)
            moments = scenes

    total = count or len(moments) or (1 if simple else 3)
    output = []
    last = ""
    use_input = profile is None and (count == 1 or simple and has_reference)
    writer = generate if use_input else write_text
    single = count == 1 and not simple
    stage = "simple" if simple else "single" if single else "picture"
    # A detail-only template needs the writer's complete reply.
    opening_words = opening.split() if "{opening}" in render(task, "assemble") else []
    for i in range(total):
        check_cancelled()
        moment = moments[i] if i < len(moments) else ""
        if narrative and moments != scenes and len(scenes) == total:
            moment = f"{scenes[i]}\n{moment}".strip()
        previous = (moments[i - 1] if narrative and i <= len(moments) else last) if i else ""
        following = moments[i + 1] if i + 1 < len(moments) else ""
        values = dict(index=i + 1, total=total, previous=previous, next=following)
        continuity = ""
        if not simple and (previous or narrative and following):
            continuity = render(task, "continuity", **values)
        values.update(
            prompt=assignment if len(scenes) == total and not single else brief,
            moment=moment,
            source=source,
            opening=opening,
            subject=subject,
            continuity=continuity,
        )
        reply = _answer(task, writer, render(task, stage, **values))
        last = _picture_detail(reply, opening_words)
        if not narrative:
            local = split_traits(scenes[i])[1] if len(scenes) == total else []
            extra = missing_traits(traits + local, opening, last)
            values["opening"] = f"{opening} {_sentence(extra)}".strip()
        output.append(render(task, "assemble", detail=last, **values))
    return output
