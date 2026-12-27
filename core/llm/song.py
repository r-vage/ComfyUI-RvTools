"""Provider-neutral lyric sheets, protected JSON and execution-local song state."""

import json
import re
from contextvars import ContextVar

from ..models.minimax_music3 import _HEADINGS, _unique_fields, unfence_song_json
from .result_review import review, unusable
from .task_library import get_task, handler
from .task_stages import render
from .tasks import get_system_prompt, push_system_prompt_override, reset_system_prompt_override

active_source: ContextVar = ContextVar("rvtools_llm_song_source", default=None)


def normalize_lyric_sheet(text):
    """Unwrap a generated final metadata label without changing sung words."""
    return re.sub(r"(?im)^[ \t]*\[Structure:?\][ \t]*(?:\r?\n[ \t]*)?([^\r\n]+)[ \t\r\n]*\Z", r"Structure: \1", text)


_SECTIONS = (
    "Final Chorus",
    "Pre-Chorus",
    "Guitar Solo",
    "Instrumental",
    "Breakdown",
    "Interlude",
    "Refrain",
    "Chorus",
    "Verse",
    "Bridge",
    "Intro",
    "Outro",
    "Hook",
    "Solo",
)
_SECTION = "(?:" + "|".join(name.replace("-", "[- ]") for name in _SECTIONS) + ")"
_LABEL = re.compile(rf"^({_SECTION})(\s*\d+)?(.*)$", re.IGNORECASE)
_COUNT = r"(once|twice|three times|[1-9]\d?\s*(?:times|x)?)"
_REPEAT = re.compile(rf"^(?:repeat\s+{_COUNT}|x\s*([1-9]\d?))$", re.IGNORECASE)
_PRODUCTION = re.compile(
    r"\b(?:BPM|tuning|tempo|meter|instrumental|no vocals|no singing)\b|\b\d+/\d+\b|"
    r"^(?:Title|Style|Genre|Key|Production|Vocal Details|Arrangement):",
    re.IGNORECASE,
)


def _source_error(detail: str, task_name: str) -> ValueError:
    return ValueError(f"{task_name} source parsing error: {detail}")


def _label(line: str, task_name: str):
    """Return a canonical section, performance hint, and explicit repeat count."""
    text = line.strip()
    if text.startswith(("**", "__")) and text.endswith(text[:2]):
        text = text[2:-2].strip()
    wrapped = text.startswith(("[", "("))
    if wrapped:
        if not text.endswith("]" if text[0] == "[" else ")"):
            raise _source_error("unclosed section label or standalone direction.", task_name)
        text = text[1:-1].strip()
    else:
        text = text.removesuffix(":")
    leading_repeat = text.lower().startswith("repeat ") and (
        wrapped or re.match(rf"repeat\s+(?:the\s+)?{_SECTION}\b", text, re.IGNORECASE)
    )
    if leading_repeat:
        instruction = re.fullmatch(rf"repeat\s+({_SECTION}(?:\s*\d+)?)\s+{_COUNT}", text, re.IGNORECASE)
        if instruction:
            text = f"{instruction[1]} repeat {instruction[2]}"
            leading_repeat = False
        else:
            text = text[7:]
    match = _LABEL.fullmatch(text)
    if not match:
        if wrapped or leading_repeat:
            raise _source_error("unrecognized section or ambiguous standalone direction.", task_name)
        return None
    name, number, suffix = match.groups()
    name = next(n for n in _SECTIONS if n.lower().replace("-", " ") == name.lower().replace("-", " "))
    name += f" {number.strip()}" if number else ""
    suffix = suffix.strip()
    if leading_repeat:
        suffix = "repeat " + suffix
    repeat = _REPEAT.fullmatch(suffix)
    if repeat:
        count = repeat[1] or repeat[2]
        count = {"once": 1, "twice": 2, "three times": 3}.get(count.lower(), count)
        if isinstance(count, str):
            count = int(re.match(r"\d+", count)[0])
        return name, "", count
    if not suffix:
        return name, "", None
    if wrapped and suffix.startswith(("-", "—", "–", ":")):
        hint = suffix[1:].strip()
        if not hint or re.search(r"\brepeat\b|\bx\s*\d", hint, re.IGNORECASE):
            raise _source_error("ambiguous repeat instruction in section hint.", task_name)
        return name, hint, None
    if wrapped or leading_repeat:
        raise _source_error("ambiguous section label or repeat instruction.", task_name)
    return None


def parse_sheet(source: str, task_name: str) -> str:
    blocks = []
    references = {}
    header = []
    current = None
    body = []
    ended = False

    def finish():
        nonlocal current, body
        if current is None:
            return
        # Normalize section spacing only; never strip or rewrite sung lines.
        while body and not body[0].strip():
            body.pop(0)
        while body and not body[-1].strip():
            body.pop()
        if not body and not re.match(r"(?:Intro|Outro|Instrumental|.*Solo|Interlude)\b", current):
            raise _source_error("section has no lyrics; supply words or an explicit counted repeat.", task_name)
        block = f"[{current}]" + ("\n" + "\n".join(body) if body else "")
        blocks.append(block)
        references.setdefault(current, set()).add(block)
        current, body = None, []

    for line in source.splitlines():
        stripped = line.strip()
        if ended:
            if stripped:
                raise _source_error("Structure summary must be the final line.", task_name)
            continue
        if stripped.lower().startswith("structure:"):
            finish()
            ended = True
            continue
        label = _label(line, task_name) if stripped else None
        if label:
            finish()
            name, _hint, count = label
            if count is not None:
                candidates = references.get(name, set())
                if len(candidates) != 1:
                    raise _source_error(
                        "repeat must name one previously defined section with identical words.", task_name
                    )
                blocks.extend([next(iter(candidates))] * count)
            else:
                current = name
            continue
        if re.match(
            rf"(?:repeat\s+(?:the\s+)?{_SECTION}\b|repeat\s*$|again\s*$|x\s*\d|\.{{3}}$|…$)",
            stripped,
            re.IGNORECASE,
        ):
            raise _source_error("ambiguous repeat instruction; supply a section and explicit count.", task_name)
        if current is not None:
            body.append(line)
        elif blocks and stripped:
            raise _source_error("text after a repeat has no section.", task_name)
        elif stripped:
            header.append(line)
    finish()
    if not blocks:
        raise _source_error("expected usable lyric sections or caption/lyrics JSON after Song Lyrics.", task_name)
    # One title and production metadata may precede sections. Never discard prose.
    if sum(not bool(_PRODUCTION.search(line)) for line in header) > 1:
        raise _source_error("unrecognized text before lyric sections; use a title and production header.", task_name)
    lyrics = "\n\n".join(blocks)
    if not re.sub(r"(?m)^\[[^\]\n]+\]$", "", lyrics).strip():
        if instrumental_only("\n".join(header)) or all(block == "[Instrumental]" for block in blocks):
            return ""
        raise _source_error("empty sheet must explicitly identify instrumental music.", task_name)
    return lyrics


def resolve_sheet(source: str, previous_task: str | None, task_name: str) -> str | None:
    """Return retained lyrics, or None for a concept that needs composition."""
    recognizable = re.search(
        rf"(?im)^\s*(?:\*\*|__)?[\[(]\s*(?:Repeat\s+)?{_SECTION}\b|"
        rf"^\s*(?:\*\*|__)?{_SECTION}(?:\s*\d+)?\s*(?:[:—–-]|(?:\*\*|__)?\s*$|repeat\b|x\s*\d)|"
        rf"^\s*Repeat\s+{_SECTION}\b|^\s*Structure:",
        source,
    )
    if not recognizable:
        labeled = re.search(r"(?im)^\s*(?:song )?lyrics\s*:[ \t]*\r?\n?", source)
        if labeled:
            words = source[labeled.end() :].strip("\r\n")
            if not words.strip():
                raise _source_error("supply the lyrics after the label.", task_name)
            return words
        lines = [line for line in source.splitlines() if line.strip()]
        if (
            len(lines) >= 2
            and not previous_task
            and not _PRODUCTION.search(lines[0])
            and not re.search(r"(?i)\b(?:write|compose|generate|create|make|song about|lyrics for)\b", source)
        ):
            return source.strip("\r\n")
    if handler(previous_task) == "song_lyrics" or recognizable:
        return parse_sheet(source, task_name)
    return None


def protected_song_json(text: str) -> str | None:
    """Protect structured song values from prose cleanup, even if fields are invalid."""
    if not isinstance(text, str):
        return None
    # Remove outer reasoning/chat wrappers only, never tags inside JSON strings.
    candidate = text.strip()
    candidate = re.sub(r"^(?:<\|[^|]+\|>\s*)+", "", candidate)
    candidate = re.sub(
        r"^(?:(?:<(think|thinking|reasoning|summary)>.*?</\1>|"
        r"\[(THINK|THINKING|REASONING|SUMMARY)\].*?\[/\2\])\s*)+",
        "",
        candidate,
        flags=re.DOTALL | re.IGNORECASE,
    )
    candidate = re.sub(r"(?:\s*<\|[^|]+\|>)+$", "", candidate)
    candidate = unfence_song_json(candidate)

    # Models may apologize or introduce JSON even after a corrective retry.
    # Decode one complete object rather than matching braces inside lyric strings.
    # Refuse arrays, nested wrappers, multiple objects and malformed leading JSON;
    # never skip ahead to a later object that happens to satisfy the contract.
    opening = re.search(r"[{}\[\]]", candidate)
    if opening is None or opening[0] != "{":
        return None
    start = opening.start()
    try:
        value, end = json.JSONDecoder().raw_decode(candidate, start)
    except (ValueError, TypeError):
        return None
    if re.search(r"[{}\[\]]", candidate[end:]):
        return None
    if isinstance(value, dict) and ("caption" in value or "style" in value or "lyrics" in value):
        # Keep the original bytes, including duplicate fields: the strict parser
        # must still reject them, and decoded caption/lyrics must stay unchanged.
        return candidate[start:end]
    return None


_INSTRUMENTAL = re.compile(
    r"(?i)\b(?:instrumental|no vocals?|no singing)\b"
    # A quiet section still allows lyrics elsewhere in the song.
    r"(?!\s+(?:(?:only\s+)?(?:in|during|for|until|on|throughout)\s+)?"
    r"(?:(?:the|its|an?|first|opening|last|\d+)\s+)*"
    r"(?:(?:piano|guitar|drum|synth|bass|orchestral)\s+)?"
    r"(?:intro|outro|break|interlude|solo|bridge|verse|chorus|section|bar|measure|second)s?\b)"
)
_SUNG_PART = re.compile(
    r"(?i)\b(?:sung|sings?|singing)\s+(?:(?:a|the|an?|first|second|final)\s+)?"
    r"(?:verses?|chorus(?:es)?|hook|refrain|lyrics?)\b"
)


def instrumental_only(text, *, leading=False):
    """Music 3 requires the instrumental choice at the start of Vocal Details."""
    marker = _INSTRUMENTAL.match(text.lstrip()) if leading else _INSTRUMENTAL.search(text)
    return bool(marker) and not _SUNG_PART.search(text)


def generate_song(task_name, source, generate, logger, *, brief=""):
    """Keep accepted words immutable. Ask for direction independently of lyric writing."""
    from .music3 import Music3Source

    task = get_task(task_name)
    music = isinstance(source, Music3Source)
    key = "caption" if music else "style"
    labels = _HEADINGS if music else ("style",)
    accepted = {}
    instrumental = source.lyrics == "" or (source.lyrics is None and instrumental_only(brief))
    words = "" if instrumental else source.lyrics
    base = get_system_prompt(source.prompt_key if source.mode == "convert" else task_name)
    logger.info("Smart LM Loader", f"{task_name} mode: {source.mode}")  # noqa: PLE1205

    def request(rule):
        override = push_system_prompt_override(f"{base}\n\n{source.instruction()} {rule}")
        try:
            return generate()
        finally:
            reset_system_prompt_override(override)

    def decode(text):
        candidate = protected_song_json(text) or unfence_song_json(text)
        if candidate.startswith(("{", "[")) and not re.match(r"^\[[^\W\d_][^\]\n]*\]", candidate):
            try:
                value = json.loads(candidate, object_pairs_hook=_unique_fields)
            except ValueError:
                return {}
            if (
                not isinstance(value, dict)
                or set(value) - {key, "lyrics"}
                or any(not isinstance(item, str) for item in value.values())
            ):
                return {}
            return value
        return {key: candidate}

    def matches_vocals(direction):
        return instrumental_only(direction, leading=music and instrumental) == instrumental

    def collect(text, *, composing=False):
        nonlocal words, instrumental
        value = decode(text)
        if source.mode == "convert" and "lyrics" in value and value["lyrics"] != words:
            return
        lyrics = value.get("lyrics")
        direction = value.get(key, "")
        if (
            composing
            and lyrics is None
            and (direction.startswith("[") or "\n" in direction)
            and "Global Metadata:" not in direction
        ):
            lyrics, direction = direction, ""
        if not brief and words is None and lyrics == "":
            vocals = re.search(r"(?im)^Vocal Details:\s*(.*)$", direction) if music else None
            if instrumental_only(vocals[1] if vocals else direction, leading=True):
                words, instrumental = "", True
        sung = re.sub(r"(?m)^\s*\[.*?\]\s*$", "", lyrics or "").strip()
        if (
            words is None
            and sung
            and not unusable(lyrics, brief, lyrics=True)
            and ("\n" in lyrics or len(sung.split()) > 1 or not sung.isascii())
        ):
            words = lyrics
        if not direction or unusable(direction, brief) and not (music and "Global Metadata:" in direction):
            return
        if music:
            parts = re.split(r"(?im)^[ \t]*(Global Metadata|Vocal Details|Arrangement)\s*:[ \t]*", direction)
            pending = [name for name in labels if name not in accepted]
            if len(parts) == 1:
                blocks = re.split(r"\n\s*\n", direction)
                if len(blocks) != len(pending):
                    return
                fields = zip(pending, blocks, strict=True)
            else:
                fields = zip(parts[1::2], parts[2::2], strict=True)
        else:
            fields = [(key, re.sub(r"(?i)^style:\s*", "", direction))]
        for name, body in fields:
            if not unusable(body) and name.title() not in accepted:
                if name.casefold() in ("style", "vocal details") and not matches_vocals(body):
                    continue
                accepted.setdefault(name.title() if music else key, body.strip())

    def draft():
        direction = (
            "\n\n".join(f"{name}: {accepted.get(name, '')}" for name in labels) if music else accepted.get(key, "")
        )
        return json.dumps({key: direction, "lyrics": words or ""}, ensure_ascii=False)

    def validate(text, *, ignore=False):
        value = decode(text)
        if words is not None and value.get("lyrics", words) != words:
            raise ValueError("Keep the accepted lyrics unchanged.")
        if source.mode == "convert":
            value.pop("lyrics", None)
        song = source.assemble(json.dumps(value, ensure_ascii=False))
        sections = (
            re.split(r"(?m)^(?:Global Metadata|Vocal Details|Arrangement):", song[key])[1:] if music else [song[key]]
        )
        if (not song["lyrics"].strip()) != instrumental or not matches_vocals(sections[1] if music else sections[0]):
            raise ValueError("Keep the accepted lyrics and vocal or instrumental choice.")
        if not ignore and any(unusable(body) for body in sections):
            raise ValueError("Complete the musical direction.")
        return json.dumps(song, ensure_ascii=False)

    def ask(missing, correction=False):
        rule = render(task, "song_retry") + " " if correction else ""
        if missing:
            rule += (
                render(task, "song_direction", missing=", ".join(missing))
                + " "
                + (
                    "Use each requested section name followed by a colon on its own line. "
                    if music
                    else "Return style prose. "
                )
                + ("Instrumental, no vocals." if instrumental else "Match the sung language and performance.")
            )
            sections = re.findall(r"(?m)^[ \t]*(\[[^\]\r\n]+\])[ \t]*$", words or "")
            if sections:
                rule += "\nUse only these song sections in order: " + " ".join(sections) + "."
            if words and source.mode == "compose":
                rule += "\nAccepted lyrics:\n" + words
        else:
            rule += render(task, "song_words")
        result, data = request(rule)
        collect(result, composing=not missing)
        return data

    token = active_source.set(source)
    try:
        if words is None:
            data = ask([])
            if words is None:
                data = ask([], True)
        if words is not None:
            for attempt in range(2):
                missing = [label for label in labels if label not in accepted]
                if not missing:
                    return validate(draft()), data
                data = ask(missing, bool(attempt) or bool(accepted))
            if len(accepted) == len(labels):
                return validate(draft()), data

        def retry():
            ask([] if words is None else [name for name in labels if name not in accepted], True)
            return draft()

        issue = "The vocal song is missing lyrics." if words is None else "Complete the missing musical direction."
        return review(
            draft(),
            f"{task_name} output invalid after corrective retry. {issue}",
            validate,
            retry,
            ignore=lambda text: validate(text, ignore=True),
        ), data
    finally:
        active_source.reset(token)
