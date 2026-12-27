"""Image assignment and cut timing shared by scene analysis and H3 prompt export."""

from bisect import bisect_left, bisect_right
from fractions import Fraction
from itertools import accumulate

H3_FPS = 24.0
PER_SOURCE = "Per source clip"
IN_ORDER = "In order at scene cuts"
CYCLE = "Cycle at scene cuts"
EQUAL_TIME = "Equal time at scene cuts"
MANUAL = "At manual cuts only"
IMAGE_ASSIGNMENTS = (PER_SOURCE, IN_ORDER, CYCLE, EQUAL_TIME, MANUAL)


class SceneCutTimes(str):
    """Keep the manual subset of a detected cut list on the STRING socket."""

    def __new__(cls, text, manual=()):
        value = super().__new__(cls, text)
        value.manual = frozenset(Fraction(t) for t in manual)
        return value


def scene_image_indices(starts, total, count, assignment, sources, manual_cuts):
    """Assign one input picture per retained scene on the output frame clock."""
    if assignment not in IMAGE_ASSIGNMENTS:
        raise ValueError("Unknown timeline image assignment.")
    if not count:
        return (None,) * len(starts)
    if assignment == PER_SOURCE:
        return tuple(source % count for source in sources)
    if assignment == MANUAL:
        return tuple(min(index, count - 1) for index in accumulate(map(int, manual_cuts)))
    if assignment == EQUAL_TIME:
        # Reserve one whole scene for each remaining image. Ties use the earlier cut.
        groups = min(len(starts), count)
        switches = []
        earliest = 1
        for i in range(1, groups):
            latest = len(starts) - (groups - i)
            target = Fraction(i * total, groups)
            right = bisect_left(starts, target, earliest, latest)
            cut = min(range(max(earliest, right - 1), right + 1), key=lambda j: abs(starts[j] - target))
            switches.append(cut)
            earliest = cut + 1
        return tuple(bisect_right(switches, i) for i in range(len(starts)))
    if assignment == CYCLE:
        return tuple(i % count for i in range(len(starts)))
    return tuple(min(i, count - 1) for i in range(len(starts)))


def scene_image_report(metadata):
    starts = metadata.get("scene_images")
    if not isinstance(starts, list) or not starts or any(type(i) is not int or i < 0 for i in starts):
        return ""
    ends = metadata.get("scene_end_images")
    if isinstance(ends, list) and len(ends) == len(starts) and all(type(i) is int and i >= 0 for i in ends):
        slots = [f"{a + 1}→{b + 1}" for a, b in zip(starts, ends)]
    else:
        slots = [str(i + 1) for i in starts]
    return f"Scene images ({metadata.get('image_assignment', PER_SOURCE)}) · " + ", ".join(slots)


def source_spans(video, duration, *, timing=None):
    """Use loader provenance or, when supplied, the clip spans of a native video playlist."""
    rows = getattr(video, "rvtools_source_clips", None)
    if not rows:
        if getattr(timing, "spans", ()):
            times = (*timing.timestamps, duration)
            return tuple((identity, times[first], times[first + count]) for identity, first, count in timing.spans)
        return (("video", Fraction(), duration),)
    spans = tuple((str(row["id"]), Fraction(row["start"]), Fraction(row["end"])) for row in rows)
    previous = Fraction()
    for _, start, end in spans:
        if start != previous or end <= start:
            raise ValueError("Source clip timing must be contiguous and positive.")
        previous = end
    # Encoders may round the tail to the output frame grid.
    if abs(previous - duration) > Fraction(1, 2):
        raise ValueError("Source clip timing does not match the loaded video.")
    return spans
