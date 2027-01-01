"""Per-execution media and timing, kept out of the serializable model settings."""

from dataclasses import dataclass

from .lyric_storyboard import prepare_storyboard, prepared_edit_points, split_storyboard
from .result_formats import DEFAULT

RESULT_TYPE = "RVTOOLS_LM_RESULT"
MEDIA_KEYS = ("images", "frame_source", "video", "face_image", "outfit_image")
TIMING_KEYS = ("srt", "duration", "cut_times")
RUNTIME_KEYS = (*MEDIA_KEYS, "seed_input", *TIMING_KEYS, "lora_stack")


def runtime_inputs(values):
    """Preserve whole image/video lists and lazy frame handles. Timing is shared."""
    if not isinstance(values, dict) or values.keys() - set(RUNTIME_KEYS):
        raise ValueError("pipe_opt contains unknown loader inputs.")
    result = {}
    for key, value in values.items():
        if isinstance(value, (tuple, list)) and key not in MEDIA_KEYS and key != "lora_stack":
            if len(value) > 1:
                raise ValueError(f"Supply a single {key} for the writer.")
            value = value[0] if value else None
        if value is None:
            continue
        if key in ("srt", "cut_times") and not isinstance(value, str):
            raise TypeError(f"{key} must be text.")
        if key == "duration" and type(value) not in (int, float):
            raise TypeError("Duration must be a number of seconds.")
        result[key] = value
    return result


@dataclass
class StoryboardTiming:
    srt: str = ""
    duration: float = 0.0
    cut_times: str = ""
    edit_points: dict | None = None

    def prepare(self, prompts):
        # A sheet arriving from String List still describes one edit.
        sheet = "\n".join(prompts) if isinstance(prompts, list) else prompts
        if self.edit_points is not None:
            raise ValueError("Supply one lyric sheet per timeline.")
        self.edit_points = prepared_edit_points(sheet)
        if self.edit_points is not None:
            return sheet
        brief, self.edit_points = prepare_storyboard(sheet, self.srt, self.duration, self.cut_times)
        return brief


def effective_format(task, choice):
    if task.raw_output:
        return "Text"
    if task.handler == "lyric_storyboard":
        return "Lyric storyboard"
    if choice != DEFAULT:
        return choice
    return {"scene": "Scene observation", "h3": "H3", "h3_clips": "H3", "music3": "Music 3", "yue2": "YuE2"}.get(
        task.output, "Text"
    )


@dataclass(frozen=True)
class LMResult:
    images: list
    text: list
    appearance: dict | None = None
    result_format: str = "Text"
    timing: StoryboardTiming | None = None

    def fields(self):
        timing = self.timing
        if self.result_format == "Lyric storyboard":
            if len(self.text) != 1:
                raise ValueError("A lyric storyboard needs one complete writer result.")
            # Author review already handled wording. Keep timeline and source checks here.
            direction, scenes, cuts = split_storyboard(
                self.text[0], timing.edit_points if timing else None, check_content=False
            )
        else:
            direction, scenes, cuts = "", self.text, timing.cut_times if timing else ""
        return self.images, self.text, self.appearance, self.result_format, scenes, cuts, direction
