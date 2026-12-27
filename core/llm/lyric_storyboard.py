"""Resolve a lyric storyboard against the same clip-relative subtitles the writer saw."""

import hashlib
import json
import math
import re
from fractions import Fraction

from .h3_story import plan_story_beats
from .result_review import review, unusable
from .task_stages import render

_TIMESTAMP = r"(\d{2,}):([0-5]\d):([0-5]\d)[,.](\d{3})"
_INTERVAL = re.compile(_TIMESTAMP + r"\s+-->\s+" + _TIMESTAMP)
EDIT_POINT_TYPE = "RVTOOLS_LYRIC_EDIT_POINTS"
_END_OF_SONG = "END OF SONG"
_END_OF_STORYBOARD = "END OF STORYBOARD"
_TABLE = re.compile(r"^(MEASURED EDIT POINTS|UNTIMED LYRIC BEATS|MANUAL EDIT POINTS)\.[^\n]*\n", re.MULTILINE)
_MANUAL_BATCH = 6


def _milliseconds(hours, minutes, seconds, millis):
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(millis)


def _subtitle_anchors(srt):
    anchors = {}
    previous_start = 0
    for block in re.split(r"\n[ \t]*\n+", srt.replace("\r\n", "\n").replace("\r", "\n").strip().lstrip("\ufeff")):
        lines = block.splitlines()
        if not lines:
            continue
        cue_id = lines[0].strip()
        match = _INTERVAL.fullmatch(lines[1].strip()) if len(lines) >= 3 else None
        if not re.fullmatch(r"[1-9]\d*", cue_id) or not match or not any(line.strip() for line in lines[2:]):
            raise ValueError("Supply the numbered, clip-relative SRT from the lyric review.")
        if cue_id in anchors:
            raise ValueError(f"SRT cue {cue_id} occurs more than once.")
        parts = match.groups()
        start, end = _milliseconds(*parts[:4]), _milliseconds(*parts[4:])
        if start < previous_start or end <= start:
            raise ValueError(f"SRT cue {cue_id} needs an ordered, positive time interval.")
        anchors[cue_id] = {"cue": start, "after": end, "text": " ".join(line.strip() for line in lines[2:])}
        previous_start = start
    return anchors


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"The lyric storyboard needs nonempty text for {label}.")
    return " ".join(value.split())


def _duration_frames(duration):
    if duration is None:
        return 0
    if not math.isfinite(duration) or duration < 0:
        raise ValueError("Excerpt duration must be finite and at least zero.")
    return math.ceil(Fraction(str(duration)) * 24)


def _edit_points(cues, duration):
    # Subtitle ends and subsequent starts often share a frame. Present one edit there.
    end_frame = _duration_frames(duration)
    points = {0: (0, ["Opening"])}

    def add(ms, detail):
        frame = round(Fraction(ms * 24, 1000))
        if not end_frame or frame < end_frame:
            points.setdefault(frame, (ms, []))[1].append(detail)

    # A short breath between subtitle lines does not need its own cutaway. Offer
    # extra gap anchors only when a shot can fit; keep every distinct vocal start.
    gap_minimum_ms = 2000
    previous_end = 0
    for number, cue in cues.items():
        start, end = cue["cue"], cue["after"]
        if start - previous_end >= gap_minimum_ms:
            if previous_end:
                add(previous_end, f"Gap before line {number}")
            add((previous_end + start) // 2, f"Middle of gap before line {number}")
        add(start, f"Line {number} through {end / 1000:.3f}s: {cue['text']}")
        previous_end = max(previous_end, end)
    if cues and duration:
        end_ms = round(duration * 1000)
        if end_ms - previous_end >= gap_minimum_ms:
            add(previous_end, "Last timed lyric ends")
            add((previous_end + end_ms) // 2, "Middle of the tail after the last timed lyric")
    return [point for _, point in sorted(points.items())]


def _manual_points(cut_times, duration):
    end = _duration_frames(duration)
    points = {"start": 0}
    previous = 0
    for i, item in enumerate(cut_times.split(","), 1):
        try:
            ms = round(Fraction(item.strip()) * 1000)
        except (ValueError, ZeroDivisionError) as error:
            raise ValueError("Manual cut times must be comma-separated seconds.") from error
        frame = round(Fraction(ms * 24, 1000))
        if frame <= previous or (end and frame >= end):
            raise ValueError(f"Manual cut {i} must advance by at least one frame and fall inside the excerpt.")
        points[f"M{i}"] = ms
        previous = frame
    return points


def _source_id(brief):
    return hashlib.sha256(brief.strip().encode("utf-8")).hexdigest()


class EditPoints(dict):
    """Preserve the public mapping while binding new writer replies to this source."""

    def __init__(self, brief, points):
        super().__init__(points)
        self.source_id = _source_id(brief)


def prepared_edit_points(brief):
    """Recognize a complete, already prepared sheet from an imported workflow."""
    table = _TABLE.search(brief)
    if not table or not brief.endswith("\n" + _END_OF_SONG):
        return None
    points = {}
    for line in brief[table.end() :].splitlines():
        row = re.match(r"^(start|[ELM][1-9]\d*) \| (?:([0-9]+\.[0-9]{3})s)?", line)
        if row:
            points[row[1]] = round(float(row[2]) * 1000) if row[2] else None
    return EditPoints(brief, points) if "start" in points else None


def prepare_storyboard(lyrics="", srt="", duration=0.0, cut_times=""):
    """Supply one compact brief with every legal edit position and the actual tail length."""
    _duration_frames(duration)
    length = ""
    if duration:
        low, high = math.ceil(duration / 14), math.ceil(duration / 8)
        count = str(low) if low == high else f"{low}–{high}"
        length = (
            f"Excerpt duration: {duration:g} seconds. Suggested pacing: {count} shots for this length. "
            "Use a different count when requested or justified by the story.\n"
        )
    manual = (cut_times or "").strip()
    # With explicit timing, subtitles can supply missing words but never replace the edit map.
    sheet = (lyrics or "").strip()
    cues = {} if manual and sheet else _subtitle_anchors(srt or "")
    if cues and not manual:
        if sheet:
            length += f"Writer brief:\n{sheet}\n\n"
        points = _edit_points(cues, duration)
        named = [
            ("start" if index == 0 else f"E{index}", ms, " / ".join(details))
            for index, (ms, details) in enumerate(points)
        ]
        choices = {key: ms for key, ms, _ in named}
        rows = [f"{key} | {ms / 1000:.3f}s | {detail}" for key, ms, detail in named]
        header = "MEASURED EDIT POINTS"
    elif manual:
        if not sheet:
            sheet = "\n".join(cue["text"] for cue in cues.values())
        if not sheet:
            raise ValueError("Supply the lyric sheet or reviewed subtitles for the manual edit.")
        choices = _manual_points(manual, duration)
        prefix = f"Excerpt duration: {duration:g} seconds.\n" if duration else ""
        rows = [f"{key} | {ms / 1000:.3f}s" for key, ms in choices.items()]
        brief = (
            prefix + "Song lyrics:\n" + sheet + "\n\n"
            "MANUAL EDIT POINTS. Write one distinct shot for every listed interval in order. "
            "The times are editorial cuts. The lyric sheet supplies the story.\n"
            + "\n".join(rows)
            + "\n"
            + _END_OF_SONG
        )
        return brief, EditPoints(brief, choices)
    else:
        if not sheet:
            raise ValueError("Supply the whole lyric sheet or the clip-relative SRT for the storyboard.")
        # Keep each occurrence, including repeated choruses. Stanza breaks and section
        # labels start a new pair, so the end of one section never swallows the next.
        pairs = []
        for stanza in re.split(r"\n\s*\n|(?=^\s*\[[^\]\n]+\]\s*$)", sheet, flags=re.MULTILINE):
            lines = [line.strip() for line in stanza.splitlines() if line.strip()]
            for i in range(0, len(lines), 2):
                pairs.append(" / ".join(lines[i : i + 2]))
        choices = {"start": None}
        rows = ["start | Establish the story. The first lyric can belong to this opening shot."]
        for i, words in enumerate(pairs, 1):
            key = f"L{i}"
            choices[key] = None
            rows.append(f"{key} | {words}")
        header = "UNTIMED LYRIC BEATS"
    brief = (
        length + header + ". Choose a subset of these exact IDs, in order. "
        "One shot per selected ID. Begin at start and finish the story by the last available ID. "
        "Use the pacing suggestion and let shots carry across unselected rows. "
        f"The final available ID is {next(reversed(choices))}. Give each selected ID a distinct action from one camera.\n"
        + "\n".join(rows)
        + "\n"
        + _END_OF_SONG
    )
    return brief, EditPoints(brief, choices)


_ECHOED_TIME = re.compile(r"^\d+(?:\.\d+)?s(?:\s*\|\s*|\s+|$)", re.IGNORECASE)


def _storyboard_lines(raw):
    """Keep the action when a writer echoes an edit time and wraps the shot."""
    lines = []
    waiting = False
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        if waiting and "|" not in line and line not in (_END_OF_SONG, _END_OF_STORYBOARD, "```"):
            lines[-1] += line
            waiting = False
            continue
        key, bar, payload = line.partition("|")
        waiting = False
        if bar and re.fullmatch(r"start|[ELM]\d+", key.strip(), re.IGNORECASE):
            shot = _ECHOED_TIME.sub("", payload.strip()).strip()
            line = f"{key.strip()} | {shot}"
            waiting = not shot
        lines.append(line)
    return lines


def _read_storyboard(storyboard, *, selected=None, earlier=None, check_content=True):
    raw = (storyboard or "").strip()
    fence = re.fullmatch(r"```(?:json|text|plaintext)?\s*\n(.*?)\n\s*```", raw, flags=re.IGNORECASE | re.DOTALL)
    raw = fence[1].strip() if fence else raw
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
        except ValueError as error:
            raise ValueError(
                "Expected complete JSON or a GLOBAL | direction line followed by one ID | shot per line. Review the storyboard reply."
            ) from error
    else:
        lines = _storyboard_lines(raw)
        if lines and lines[-1] in (_END_OF_SONG, _END_OF_STORYBOARD):
            lines.pop()
        rows = [line.partition("|") for line in lines]
        if not rows or rows[0][0].strip().upper() != "GLOBAL" or any(not separator for _, separator, _ in rows):
            raise ValueError("Expected GLOBAL | direction, then one ID | shot per line. Review the storyboard reply.")
        data = {
            "global_direction": rows[0][2],
            "scenes": [{"from": anchor, "shot": shot} for anchor, _, shot in rows[1:]],
        }
    if not isinstance(data, dict) or not isinstance(data.get("scenes"), list) or not data["scenes"]:
        raise ValueError("The lyric storyboard needs a global_direction and a nonempty scenes array.")
    direction = _text(data.get("global_direction"), "global_direction")
    if check_content and unusable(direction):
        raise ValueError("Complete the global direction before using the storyboard.")
    shots = []
    seen = dict(earlier or {})
    for number, scene in enumerate(data["scenes"], 1):
        if not isinstance(scene, dict):
            raise ValueError(f"Scene {number} needs a from anchor and a shot.")  # noqa: TRY004 -- malformed model output
        anchor = _text(scene.get("from"), f"scene {number} from").lower()
        if selected is not None and anchor not in selected:
            continue
        shot = _ECHOED_TIME.sub("", _text(scene.get("shot"), f"scene {number} shot")).strip()
        # A returning location is useful. A verbatim shot under a new ID is a decoder loop.
        signature = _shot_words(shot)
        if not signature or (check_content and unusable(shot)):
            raise ValueError(f"Scene {number} needs a visible action.")
        if check_content and signature in seen:
            raise ValueError(f"Shot {anchor} repeats the description at {seen[signature]}. Give it a distinct action.")
        seen[signature] = anchor
        shots.append((anchor, shot))
    return direction, shots


def _shot_words(shot):
    return tuple(re.findall(r"\w+", shot.casefold()))


def split_storyboard(storyboard, edit_points=None, *, check_content=True):
    """Return one global direction, a Comfy prompt list and measured cuts in seconds."""
    if storyboard.startswith("SOURCE | "):
        header, _, storyboard = storyboard.partition("\n")
        if header[9:] != getattr(edit_points, "source_id", None):
            raise ValueError("The storyboard and its edit points must come from the same song and timing.")
    direction, shots = _read_storyboard(storyboard, check_content=check_content)
    positions = {key.lower(): (index, ms) for index, (key, ms) in enumerate((edit_points or {}).items())}
    if "m1" in positions and [anchor for anchor, _ in shots] != list(positions):
        raise ValueError("Match every manual cut once, in order, from start through the final M ID.")
    prompts, cuts = [], []
    previous_index = 0
    for number, (anchor, shot) in enumerate(shots, 1):
        if number == 1:
            if anchor != "start":
                raise ValueError("The first scene must use start so the opening is covered.")
        else:
            if positions:
                if anchor not in positions:
                    raise ValueError(
                        f"Scene {number} uses an unavailable edit ID ({anchor!r}). Choose an ID from the same song brief."
                    )
                index, ms = positions[anchor]
                if ms is not None:
                    cuts.append(f"{ms // 1000}.{ms % 1000:03d}".rstrip("0").rstrip("."))
            else:
                draft = re.fullmatch(r"p([1-9]\d*)", anchor)
                if not draft:
                    raise ValueError(
                        f"Scene {number} needs P1, P2, … for a standalone draft. For a prepared song, connect edit_points."
                    )
                index = int(draft[1])
            if index <= previous_index:
                raise ValueError(
                    f"Scene {number} repeats or reverses an edit ID ({anchor!r}). Use each chosen ID once in time order."
                )
            previous_index = index
        prompts.append(
            f"integrated_multimodal_description: [Shot 1] {shot}\n\noverall_soundscape: N/A\n\nnon_diegetic_music: N/A"
        )
    return direction, prompts, ", ".join(cuts)


def _checked_reply(generate, request, validate, task):
    for attempt in range(2):
        result, data = generate(request)
        try:
            return validate(result), data
        except ValueError as error:
            if attempt:
                return review(
                    result,
                    f"Invalid storyboard after a retry. {error}",
                    validate,
                    lambda prompt=request: generate(prompt)[0],
                    ignore=lambda text: validate(text, check_content=False),
                ), data
            request += "\n\n" + render(task, "storyboard_retry", error=error)


def _manual_batch(text, group, earlier, *, check_content=True):
    expected = [key.lower() for key, _ in group]
    style, shots = _read_storyboard(text, selected=expected, earlier=earlier, check_content=check_content)
    if [key for key, _ in shots] != expected:
        raise ValueError("Use exactly these IDs in order: " + ", ".join(expected) + ".")
    return style, [(key, shot) for (key, _), (_, shot) in zip(group, shots, strict=True)]


def _film_events(source, units, generate, task, *, manual=False, cast=""):
    if units <= _MANUAL_BATCH:
        return cast, []
    count = min(36, units) if manual else min(12, math.ceil(units / 3))
    preface = (
        ""
        if cast
        else (
            " Start line 1 with '1. Cast:' and list established visual identifiers "
            "and standing filming constraints. Begin the opening image on line 2."
        )
    )
    rules = (
        render(task, "film")
        + preface
        + " Give memories and imagined moments entire shots. Leave dialogue to the recording. "
        "The final numbered line is the single camera view to hold through the end of the song."
    )
    for attempt in range(2):
        length = count if cast else count + 1
        beats = plan_story_beats(source, length, generate, direction=rules)
        if beats:
            if not cast and beats[0].casefold().startswith("cast:"):
                return beats[0].partition(":")[2].strip(), beats[1:]
            return cast, beats
        if not attempt:
            count = min(count, max(3, math.ceil(units / 3)))
            source += "\n\nFollow the numbered format exactly, one complete sentence per line."
    raise ValueError(
        "The lyric writer could not outline the song in numbered events after a retry. Review the song brief."
    )


def _assigned_events(events, rows, offset, end):
    assigned = {}
    for i in range(offset, end):
        assigned.setdefault(i * len(events) // len(rows), []).append(rows[i][0])
    return "\n".join(f"{', '.join(ids)}: {events[index]}" for index, ids in assigned.items())


def _write_intervals(generate, brief, group, seen, direction, task):
    """Keep good intervals even if a later record is lost or duplicated."""
    accepted = {}
    prefix = brief.partition("IDs to write in this reply:")[0]

    def read(raw, pending):
        nonlocal direction
        rows = _storyboard_lines(raw)
        if raw.strip().startswith("{"):
            try:
                style, shots = _read_storyboard(raw)
                rows = ["GLOBAL | " + style, *(key + " | " + shot for key, shot in shots)]
            except ValueError:
                return
        if rows and rows[0].upper().startswith("GLOBAL |"):
            style = rows.pop(0).partition("|")[2].strip()
            if not unusable(style):
                direction = direction or style
        if rows and all("|" not in row for row in rows):
            if len(rows) != len(pending):
                return
            rows = [f"{key} | {line}" for (key, _), line in zip(pending, rows, strict=True)]
        for key, _ in pending:
            found = [
                line.partition("|")[2].strip() for line in rows if line.partition("|")[0].strip().lower() == key.lower()
            ]
            if len(found) != 1 or unusable(found[0]) or not _shot_words(found[0]):
                continue
            signature = _shot_words(found[0])
            if signature not in seen and all(_shot_words(shot) != signature for shot in accepted.values()):
                accepted[key] = found[0]

    request = brief
    pending = group
    for _ in range(2):
        read(generate(request)[0], pending)
        pending = [(key, line) for key, line in group if key not in accepted]
        if not pending and direction:
            return direction, [(key, accepted[key]) for key, _ in group]
        request = (
            prefix
            + render(task, "interval_retry", missing="intervals" if direction else "GLOBAL direction and intervals")
            + "\n"
            + "\n".join(line for _, line in pending)
        )

    def draft():
        return "\n".join(["GLOBAL | " + direction, *(f"{key} | {accepted.get(key, '')}" for key, _ in group)])

    def retry():
        read(generate(request)[0], pending)
        return draft()

    return review(
        draft(),
        "Incomplete or repeated storyboard intervals after a retry.",
        lambda text: _manual_batch(text, group, seen),
        retry,
        ignore=lambda text: _manual_batch(text, group, seen, check_content=False),
    )


def write_lyric_storyboard(request, generate, *, task=None):
    text, data = _write_storyboard(request, generate, task)
    if _TABLE.search(request):
        source = request.partition("\n" + _END_OF_SONG)[0] + "\n" + _END_OF_SONG
        text = f"SOURCE | {_source_id(source)}\n{text}"
    return text, data


def _write_storyboard(request, generate, task):
    """Keep the text socket editable and validate the model response before it reaches a timeline."""
    if not isinstance(request, str) or not request.strip():
        raise ValueError("Supply the song lyrics or the prepared edit points to the lyric writer.")
    guidance = request.partition("\n\nAdditional user guidance:\n")[2]
    notes = {
        label.casefold(): value.strip()
        for label, value in re.findall(
            r"^(Cast|Style|Closing shot):[ \t]*(\S[^\n]*)$", guidance, flags=re.MULTILINE | re.IGNORECASE
        )
    }
    table = _TABLE.search(request)
    rows = []
    extra = ""
    if table:
        body, end, extra = request[table.end() :].partition("\n" + _END_OF_SONG)
        if end:
            rows = [(m[1], line) for line in body.splitlines() if (m := re.match(r"^(start|[ELM][1-9]\d*) \|", line))]
    if not rows or table[1] != "MANUAL EDIT POINTS":
        available = dict.fromkeys(key for key, _ in rows)
        units = len(rows) or len(request.splitlines())
        cast, events = _film_events(request, units, generate, task, cast=notes.get("cast", ""))
        if events:
            request = (
                f"Standing visual direction: {cast}\nFilm these events in order. Choose edit IDs from the song below.\n"
                + "\n".join(events)
                + "\n\n"
                + request
            )

        def verify(text, *, check_content=True):
            if "style" in notes or "closing shot" in notes:
                style, shots = _read_storyboard(text, check_content=check_content)
                if "closing shot" in notes:
                    shots[-1] = (shots[-1][0], notes["closing shot"])
                text = "\n".join(
                    [
                        "GLOBAL | " + notes.get("style", style),
                        *(f"{key if key == 'start' else key.upper()} | {shot}" for key, shot in shots),
                    ]
                )
            split_storyboard(text, available, check_content=check_content)
            return text

        return _checked_reply(generate, request, verify, task)

    # Plan with the whole song. Repeating the whole treatment in every small batch
    # invites a model to retell the opening, breakup and ending in each batch.
    context = request[: table.start()].strip()
    source = (context + "\n\n" + extra.strip()).strip()
    cast, events = _film_events(source, len(rows), generate, task, manual=True, cast=notes.get("cast", ""))
    lyrics = context.partition("Song lyrics:\n")[2] or context
    lyric_lines = [line.strip() for line in lyrics.splitlines() if line.strip() and line.strip().casefold() != "lyrics"]
    direction = notes.get("style", "")
    written = []
    # Reserve the actual closing image. A last expansion must not restart a flashback.
    last_view = notes.get("closing shot") or (events[-1] if events else "")
    closing = (rows[-1][0], last_view) if last_view else None
    to_write = rows[:-1] if closing else rows
    seen = {_shot_words(closing[1]): closing[0].lower()} if closing else {}
    for offset in range(0, len(to_write), _MANUAL_BATCH):
        group = to_write[offset : offset + _MANUAL_BATCH]
        end = offset + len(group)
        # Manual cuts carry no transcript. Give each batch a successive passage for story development.
        passage = "\n".join(
            lyric_lines[offset * len(lyric_lines) // len(rows) : math.ceil(end * len(lyric_lines) / len(rows))]
        )
        context_for_shots = f"Use these details for subjects visible in this shot: {cast}" if events else source
        continuity = f"\nLast completed shot: {written[-1][1]}" if written and not events else ""
        action = (
            (
                "\nEvents to stage at these IDs. Show the action once, then its consequence or the other person's response.\n"
                + _assigned_events(events[:-1], to_write, offset, end)
            )
            if events
            else ""
        )
        ending = (
            "This batch reaches the ending."
            if end == len(rows)
            else "The song continues after this batch. Leave the ending for later."
        )
        brief = (
            f"{context_for_shots}{continuity}\nShared photographic style: {direction}\n"
            f"Song passage for this part of the story (approximate, without timed subtitles):\n{passage}\n\n"
            f"ASSIGNED SHOTS {offset + 1}–{end} of {len(rows)}. {ending} "
            "Write GLOBAL | lens, light and texture only, then one continuous shot per ID with these exact labels. "
            "Write ID | action on one line. Leave out the times. "
            "Film each assigned action in its specified location. The lyric passage sets the mood. Begin with the first ID "
            f"printed here and stop after the last.{action}\n"
            "IDs to write in this reply:\n" + "\n".join(line for _, line in group)
        )
        style, added = _write_intervals(generate, brief, group, seen, direction, task)
        direction = direction or style
        written.extend(added)
        seen.update((_shot_words(shot), key.lower()) for key, shot in added)
    if closing:
        written.append(closing)
    return "\n".join(["GLOBAL | " + direction, *(f"{key} | {shot}" for key, shot in written)]), {}
