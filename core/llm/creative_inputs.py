"""Gather visual evidence before composing one story or song from a sequence."""

import re
from contextlib import contextmanager
from contextvars import ContextVar

from .task_library import handler
from .task_stages import render
from .task_operations import IMAGE_PROMPT_HANDLERS

observing = ContextVar("rvtools_llm_creative_visual_observation", default=False)

_STORY_REQUEST = re.compile(
    r"(?:^|[.!?;:\n。！？])\s*(?:(?:could|can|would)\s+you\s+)?(?:please\s+)?"
    r"(?:write|tell|invent|create|generate|craft|develop|imagine|make(?:\s+up)?)\s+"
    r"(?:(?:me|us|a|an|one|the|some|short|little|brief|original|new|cinematic|visual|"
    r"fictional|connected|continuous|fantasy|adventure)\s+){0,6}(?:story|stories|narrative|plot)\b"
    r"|(?:^|[。！？\n])\s*(?:请|请你)?(?:编写|讲述|创作|编|写)(?:一个|一段|一则|个)?(?:简短的?|短篇|小)?故事",
    re.IGNORECASE,
)


def requests_story(prompt):
    return bool(_STORY_REQUEST.search(prompt or ""))


def uses_visual_support(task):
    return handler(task) in {"story", "h3_story", *IMAGE_PROMPT_HANDLERS, "song_lyrics", "music3", "yue2"}


@contextmanager
def visual_support_request(enabled, *, instruction):
    if not enabled:
        yield
        return
    from .tasks import push_system_prompt_override, reset_system_prompt_override

    override = push_system_prompt_override(instruction)
    token = observing.set(True)
    try:
        yield
    finally:
        reset_system_prompt_override(override)
        observing.reset(token)


def supported_prompt(task, original, observations, *, h3_story=False):
    return render(task, "story_support" if h3_story else "support", prompt=original or "", observations=observations)
