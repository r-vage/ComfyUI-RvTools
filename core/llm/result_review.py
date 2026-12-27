"""One private, execution-bound correction at a time. Never broadcast a draft."""

import re
import secrets
import sys
import threading
import time
from queue import Empty, Queue

from .generation_control import check_cancelled

_pending = {}
_lock = threading.Lock()


def unusable(text, original="", *, lyrics=False):
    text = str(text or "").strip()
    if not text or text.startswith(("{", "[{", "~~~", "\x60\x60\x60")):
        return True
    if original and " ".join(text.casefold().split()) == " ".join(original.casefold().split()):
        return True
    if lyrics and "\n" in text:
        # First-person lines and trailing ellipses are normal in songs.
        return bool(
            re.search(
                r"(?i)^(?:unfortunately[,\s]+)?(?:i(?:['’]m| am) (?:sorry[,!]|unable to\b)|"
                r"i (?:can(?:not|['’]t)|won['’]t) (?:help|assist|provide|fulfill|comply|write|generate|create)\b|"
                r"as an ai\b|(?:please )?(?:return|output|write) (?:only|exactly)\b|you are (?:a|an|the) )",
                text,
            )
        )
    return bool(
        re.search(
            r"(?i)^(?:unfortunately[,\s]+)?(?:i(?:['’]m| am) (?:sorry|unable to)\b|sorry[,!]|"
            r"i (?:can(?:not|['’]t)|won['’]t|apologi[sz]e)\b|"
            r"as an ai\b|(?:please )?(?:return|output|write) (?:only|exactly)\b|"
            r"you are (?:a|an|the) |format recovery|here (?:is|are) (?:the|your) instructions)"
            r"|\b(?:scene_id|window_id)\s*[:=]|(?:\.\.\.|…|[,;:]|\b(?:and|then|while|with|the))\s*$",
            text,
        )
    )


def submit_review(key, action, text):
    if (
        not isinstance(key, str)
        or not isinstance(action, str)
        or action not in ("ready", "correct", "ignore", "retry", "cancel")
    ):
        raise ValueError("Invalid review action.")
    if not isinstance(text, str) or len(text) > 65536:
        raise ValueError("Drafts must be at most 65,536 characters.")
    with _lock:
        queue = _pending.get(key)
        if queue is None or queue.full():
            raise LookupError("This review is no longer active.")
        queue.put_nowait((action, text))


def review(draft, reason, validate, retry, *, ignore=None):
    """Wait only for a connected editing client which acknowledges this request."""
    # Importing server in a headless client would start ComfyUI's device discovery.
    prompt_server = getattr(sys.modules.get("server"), "PromptServer", None)
    server = getattr(prompt_server, "instance", None)
    sid = getattr(server, "client_id", None)
    unavailable = f"{reason} Interactive review unavailable. Open the workflow in ComfyUI to correct the draft."
    if not sid or sid not in getattr(server, "sockets", {}):
        raise ValueError(unavailable)
    while True:
        key = secrets.token_hex(24)
        queue = Queue(maxsize=2)
        with _lock:
            _pending[key] = queue
        try:
            server.send_sync(
                "rvtools.llm.result-review",
                {
                    "key": key,
                    "reason": reason,
                    "draft": str(draft or "")[:65536],
                },
                sid,
            )
            deadline = time.monotonic() + 8
            while True:
                check_cancelled()
                if sid not in server.sockets or time.monotonic() > deadline:
                    raise ValueError(unavailable)
                try:
                    action, text = queue.get(timeout=0.25)
                except Empty:
                    continue
                if action == "ready":
                    deadline = time.monotonic() + 1800
                    continue
                break
        finally:
            with _lock:
                _pending.pop(key, None)
            server.send_sync("rvtools.llm.close-review", {"key": key}, sid)
        if action == "cancel":
            from comfy.model_management import InterruptProcessingException

            raise InterruptProcessingException()
        draft = retry() if action == "retry" else text
        try:
            if action == "ignore":
                if not draft.strip():
                    raise ValueError("Enter a result or retry. The draft is empty.")
                # Structured consumers must still get their expected type and identifiers.
                return ignore(draft) if ignore is not None else draft
            return validate(draft)
        except ValueError as error:
            reason = str(error)
