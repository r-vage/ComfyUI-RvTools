"""One-way shot requests for the embedded writer or a connected Smart LM branch."""
from bisect import bisect_left
from dataclasses import dataclass
from fractions import Fraction
from functools import partial
from itertools import pairwise
import json

from comfy_api.latest import io

from ..image.image_helpers import picture_key
from ..llm.lm_io import LMResult, effective_format
from ..llm.settings_pipe import merge_lm_prompt_pipe
from ..llm.task_library import get_task, task_scope
from ..scene.scene_analysis import (
    ScenePlan, _scene_ranges, collect_scene_description, get_scene_job, performance_instruction, prepare_scene_jobs,
    target_shot_instruction,
)
from ..scene.scene_motion_text import visible_motion
from . import ltx_timeline, wan_native
from .creator_planner import playback_duration, project
from .creator_preprocessing import analysis_mask, analysis_source, working_fps
from .creator_state import VIDEO_DESCRIPTION, edges, footage_duration
from .video_stream import video_frame_source

ANALYSIS = {"analyze", "changed", "inspect"}
IMAGE_DESCRIPTION = "builtin.detailed-description"
LIP_SYNC = ("H3 lip-sync", "WAN InfiniteTalk")
WRITING = ANALYSIS | {"generate", "missing", "rewrite", "draft"}
WRITER_DEFAULTS = {"context_size": 8192, "max_tokens": 4096}
_MOTION_INSTRUCTIONS = (
    "Describe only what is visible inside this crop. Start with one short sentence about the exact "
    "framing using body landmarks and frame edges. Omit the background from every field. "
    "Then give the existing pose, observed gestures in order and the camera path. "
    "Leave articulation to the recording. Omit whole-face expression labels and directions to freeze "
    "the face, keep a pose or remain still. Reserve static for the camera. "
    "Leave everything outside the crop and all missing or uncertain details "
    "out of that paragraph. Use uncertainties for limitations. A cut is not a gesture."
)
_TARGET_INSTRUCTIONS = (
    " Start target_prompt with the same opening crop. Next give one target detail visible inside it, "
    "then the pose, action and ending from the footage. Keep hidden features hidden. "
    "Omit mouth movement, facial holds, the portrait pose, both backgrounds, opinions and mood."
)


def matching_task(family):
    if family in wan_native.FPS or family.startswith("WAN"):
        return "builtin.wan-2-2-scene-5s"
    if family == ltx_timeline.FAMILY:
        return "builtin.ltx-2-3-i2v"
    if "H3" in family:
        return "builtin.minimax-h3-scene"
    return "builtin.refine-expand-prompt"


def sample_shots(video, state, selected):
    return analysis_source(state, video, partial(_sample, state, selected))


def _sample(state, selected, video, transform):
    source = video_frame_source(video)
    times = (*source.timing.timestamps, source.timing.duration)
    length = footage_duration(state, times[-1])
    fps = working_fps(state)
    interval = Fraction(1, fps) if fps else None
    if fps and all(step == interval for step in source.timing.durations):
        # Match the frame shown at each shot start, including when a partial
        # final frame makes the working file slightly longer than the edit.
        cuts = project(state["shots"], fps)
        step = playback_duration(state, times[-1], cuts[-1], fps) * fps / cuts[-1]
        frames = [int(t * step) for t in cuts[:-1]] + [bisect_left(times, length)]
    else:
        cuts = edges(state["shots"])
        frames = [bisect_left(times, t * length / cuts[-1]) for t in cuts]
    if any(a >= b for a, b in pairwise(frames)):
        raise ValueError("A shot has no source frame. Adjust cuts before analysis.")
    ranges = _scene_ranges(frames, times)
    # Keep only requested intervals. The scene engine indexes this local plan from zero.
    scenes = tuple({**ranges[i], "scene_id": j} for j, i in enumerate(selected))
    d = state["detection"]
    return prepare_scene_jobs(ScenePlan(source, {}, scenes), sampling="fps", samples_per_scene=d["samples"],
                              sample_fps=d["sample_fps"], max_frames=d["samples"], overlap=0,
                              transform_samples=partial(transform, source=source) if transform else None)


@dataclass(frozen=True)
class Writer:
    state: dict
    action: str
    selected: list
    pictures: dict
    video: object
    family: str

    def parameters(self, analyze, footage):
        setup = self.state.get("analysis_lm" if analyze else "draft_lm", {})
        values = {**setup, "merge_user_prompt": False, "system_prompt": ""}
        if analyze:
            task = self.state.get("analysis_task", VIDEO_DESCRIPTION)
            if not footage:
                if getattr(get_task(task), "handler", None) == "scene_transfer":
                    raise ValueError("Add a video and enable Describe to combine its motion with the assigned picture.")
                task = IMAGE_DESCRIPTION
        elif self.action == "rewrite":
            task = "builtin.refine-expand-prompt"
        else:
            task = self.state.get("draft_task", "auto")
            if task == "loader":
                return values
            if task == "auto":
                task = matching_task(self.family)
        definition = get_task(task)
        if not definition:
            raise ValueError(f"Restore the missing Smart LM task {task}, or change it in Smart LM setup.")
        if footage and definition.handler not in ("scene_description", "scene_motion", "scene_transfer"):
            raise ValueError("Choose scene description or motion analysis with or without target appearance in Smart LM setup.")
        if definition.handler == "scene_transfer" and not analyze:
            raise ValueError("Choose Scene Motion with Target Appearance under Analyze sources in Setup.")
        # The scene collector needs the observation and its picture binding, even for a task set to Text.
        preferred = "Scene observation" if footage else definition.definition.get("result_format", "Task default")
        return {**values, "task": task, "result_format": effective_format(definition, preferred)}

    @property
    def ids(self):
        return [self.state["shots"][i]["id"] for i in self.selected]

    def run(self, generate):
        with task_scope():
            return self._run(generate)

    def write_drafts(self, owner):
        """Collect the entire response before changing any shot. The accepted prompt stays intact."""
        from ..llm.panel_configuration import default_configuration
        from ..llm.smart_lm_engine import SmartLMEngine

        analyze = self.action in ANALYSIS
        role = "analysis" if analyze else "draft"
        if not self.state.get(role + "_lm", {}).get("model"):
            raise ValueError(f"Choose a model for {role} in Creator's Smart LM Setup.")
        if not analyze and self.state.get("draft_task") == "loader" and self.action != "rewrite":
            raise ValueError("Choose a draft task in Setup or use the connected Smart LM Loader.")

        # Scope the execution identity to this queue, just like a ComfyUI execution clone.
        class Session(SmartLMEngine):
            hidden = owner
            reference_cache = {}

        config = default_configuration(Session._panel_spec())
        config["parameters"].update(WRITER_DEFAULTS, media_mode="Frames", image_handling="frame_sequence", max_image_side=512,
                                    keep_model_loaded=self.state.get("writer_keep_loaded", True))
        raw = json.dumps(config)
        output = self.run(lambda request: Session.execute([raw], pipe_opt=[request]))
        skipped = []
        for index, text in zip(self.selected, output.result[0].text, strict=True):
            if not text.strip():
                skipped.append(index)
                continue
            row = self.state["shots"][index]
            row["draft"] = text
            if analyze:
                row["original"] = text
                row["analysis_key"] = row["source_key"]
        return skipped

    def _run(self, generate):
        analyze = self.action in ANALYSIS
        footage = analyze and self.video is not None and self.state["video"]["describe"]
        parameters = self.parameters(analyze, footage)
        definition = get_task(parameters["task"]) if footage else None
        handler = definition.handler if definition else None
        raw = bool(definition and definition.raw_output)
        transfer = handler == "scene_transfer"
        motion = handler in ("scene_motion", "scene_transfer")
        if transfer:
            for position in self.selected:
                ref = self.state["shots"][position].get("image")
                if ref and ref not in self.pictures:
                    raise ValueError(f"Shot {position + 1} has a missing reference. Replace it or choose No reference.")
        jobs = sample_shots(self.video, self.state, self.selected) if footage else None
        observations, texts, ui = (), [], {}
        try:
            for index, position in enumerate(self.selected):
                row = self.state["shots"][position]
                picture = self.pictures.get(row.get("image"))
                target = [picture] if transfer and picture is not None else None
                if jobs:
                    source, prompt = get_scene_job(jobs, index)
                    foreground = analysis_mask(self.state)
                    if raw:
                        # The task supplies its own instructions. Keep scene IDs in the writer.
                        prompt = self.state.get("brief", "")
                    elif motion or foreground:
                        context = json.loads(prompt)
                        if motion:
                            # The general scene checklist primes the model to invent off-camera gestures.
                            context["instructions"] = _MOTION_INSTRUCTIONS
                            if target:
                                context["instructions"] += _TARGET_INSTRUCTIONS
                        if foreground:
                            context["instructions"] += (
                                " The background was removed. Ignore the artificial black fill and mask edges. "
                                "Describe only the visible foreground. Omit the setting and do not invent surroundings.")
                        prompt = json.dumps(context, ensure_ascii=False)
                    request = merge_lm_prompt_pipe(user_prompt=prompt, frame_source=source, images=target)
                elif analyze:
                    if picture is None:
                        raise ValueError("Assign a picture or enable video descriptions for the selected shots.")
                    request = merge_lm_prompt_pipe(images=[picture], user_prompt="")
                else:
                    cue = row["prompt"] or row.get("original", "")
                    prior = texts[-1] if texts and self.state["mode"] == "story" else ""
                    prompt = "\n".join(filter(None, (self.state["brief"], f"Previous shot: {prior}" if prior else "",
                        f"Shot {position + 1} of {len(self.state['shots'])}, {row['duration']:g} seconds.", cue)))
                    request = merge_lm_prompt_pipe(user_prompt=prompt, story_clips=1,
                        images=[picture] if picture is not None and self.action != "rewrite" else None)
                request["parameters"].update(parameters)
                result = generate(request)
                ui.update(result.ui or {})
                replies = result.result[0].fields()[4]
                if jobs and not raw:
                    observations = collect_scene_description(jobs, index, replies, observations)
                    records = observations[-1]["observations"]
                    if transfer:
                        expected = picture_key(picture) if picture is not None else ""
                        if any(item.get("target_image_key") != expected for item in records):
                            raise ValueError(f"Shot {position + 1} returned a different target. Check the reference picture.")
                    text = target_shot_instruction(records) if target else performance_instruction(records)
                    if motion:
                        text = visible_motion(text, keep_appearance=bool(target), lip_sync=self.family in LIP_SYNC)
                        if not text and self.state.get("writer_mode") != "creator":
                            raise ValueError(f"Shot {position + 1} has no usable motion description. Review its frames or use Analyze shot.")
                    texts.append(text)
                elif len(replies) == 1:
                    texts.append(replies[0])
                else:
                    raise ValueError("Smart LM must return one direction for each requested shot.")
        finally:
            if jobs:
                jobs.cache.cleanup()
        return io.NodeOutput(LMResult([], texts), ui=ui)


def writer_request(state, action, selected_id, pictures, video, family):
    if action not in WRITING:
        return None
    selected = []
    for i, row in enumerate(state["shots"]):
        if row.get("locked"):
            continue
        if action in ("rewrite", "draft", "inspect") and row["id"] != selected_id:
            continue
        if action == "missing" and row["prompt"].strip():
            continue
        if action == "changed" and row.get("analysis_key") == row.get("source_key"):
            continue
        selected.append(i)
    return Writer(state, action, selected, pictures, video, family) if selected else None
