"""Plan once, keep review text distinct from drafts, and bind pictures by stable shot ID."""
from uuid import uuid4

from .shot_planner import plan_shots
from .studio_config import seed_number
from .studio_store import read
from ..llm.settings_pipe import merge_lm_prompt_pipe
from ..llm.task_library import get_task, task_scope


def _generate(owner, setup, request):
    from ..llm.panel_configuration import default_configuration
    from ..llm.smart_lm_engine import SmartLMEngine

    class Session(SmartLMEngine):
        hidden = owner
        reference_cache = {}

    import json
    config = default_configuration(Session._panel_spec())
    config["parameters"].update(image_handling="individual_images", keep_model_loaded=False, multi_task_mode=False)
    request["parameters"].update(setup, merge_user_prompt=False, system_prompt="", result_format="Text")
    if not setup["model"] or not get_task(setup["task"]):
        raise ValueError("Choose an available Smart LM vision model and task.")
    result = Session.execute([json.dumps(config)], pipe_opt=[request])
    return result.result[0].text


def _pictures(root, key):
    return [read(root, key)] if key else None


def new_shot(state, index, prompt="", reference="", seed=None):
    base = seed_number(state["seed"])
    policy = state["policy"]
    if policy == "shared" or policy == "automatic" and state["source"] in ("single", "series"):
        seed = base
    if seed is None:
        seed = (base + index) % 2**64
    return dict(id=uuid4().hex, prompt=prompt, draft="", seed=str(seed), reference=reference,
                selected=True, pick=-1, takes=[])


@task_scope()
def plan(state, root, owner):
    mode = state["source"]
    if mode == "planner":
        shots = plan_shots(project=state["name"], count=state["count"], seed=seed_number(state["seed"]),
                           selection=state["distance"], body_mode=state["body"],
                           pose_category=state.get("pose_category", "all"), expression=state.get("expression", "random"))
        return [new_shot(state, i, prompt, seed=seed) for i, (prompt, seed) in enumerate(shots)]
    if mode == "references":
        refs = state["sources"].get("poses", [])
        if not refs:
            raise ValueError("Import pose references first.")
        return [new_shot(state, i, reference=key) for i, key in enumerate(refs)]
    lines = [text.strip() for text in state["manual"].splitlines() if text.strip()]
    if mode == "series":
        approved = state["approved"]
        request = merge_lm_prompt_pipe(
            user_prompt=lines or state["single"], story_clips=state["count"],
            images=_pictures(root, state["sources"].get("scene")),
            face_image=_pictures(root, approved.get("face")), outfit_image=_pictures(root, approved.get("outfit")))
        setup = dict(state["language"]["series"], task="builtin.image-story")
        drafts = _generate(owner, setup, request)
        if len(drafts) != state["count"]:
            raise ValueError("Photo Series returned a different number of prompts. Review the requested count.")
        return [dict(new_shot(state, i), draft=text) for i, text in enumerate(drafts)]
    prompts = [state["single"].strip()] if mode == "single" else lines
    if not 1 <= len(prompts) <= 100 or not all(prompts):
        raise ValueError("Enter 1–100 nonempty shot directions.")
    return [new_shot(state, i, text) for i, text in enumerate(prompts)]


@task_scope()
def analyze(state, root, owner, target):
    setup = dict(state["language"]["poses"], task="builtin.direct-chat")
    rows = [s for s in state["shots"] if (s["id"] == target if target else s["selected"]) and s["reference"]]
    if not rows:
        raise ValueError("Select a shot with a reference image to analyze.")
    for shot in rows:
        request = merge_lm_prompt_pipe(user_prompt=state["instruction"], images=_pictures(root, shot["reference"]))
        replies = _generate(owner, setup, request)
        shot["draft"] = replies[0].strip() if len(replies) == 1 else ""


@task_scope()
def describe(state, root, owner):
    picture = _pictures(root, state["sources"].get("scene"))
    if not picture:
        raise ValueError("Import a scene to describe.")
    request = merge_lm_prompt_pipe(images=picture, user_prompt=(
        "Describe only the environment, perspective, surfaces, surroundings and lighting as an image prompt. "
        "Leave out the people and their clothing. Return one paragraph."))
    replies = _generate(owner, state["language"]["scene"], request)
    if len(replies) != 1 or not replies[0].strip():
        raise ValueError("No scene description was returned.")
    state["scene"] = replies[0].strip()
