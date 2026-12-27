"""Public V3 nodes and deferred bindings for the Character Studio editor."""
from contextlib import suppress
import json

from comfy.model_management import InterruptProcessingException
from comfy_api.latest import io
from comfy_execution.graph_utils import ExecutionBlocker, GraphBuilder, is_link

from ...core import CATEGORY
from ...core.character import studio
from ...core.character.studio_config import RENDERS, ROLES, SHOT_RENDERS, defaults, editor_spec, parse
from ...core.character.studio_store import restore, runs
from ...core.image.image_helpers import unwrap_value
from ...server.events.studio import send_checkpoint

_INPUTS = io.Custom("RVTOOLS_CHARACTER_STUDIO_INPUTS")
_OUTPUTS = io.Custom("RVTOOLS_CHARACTER_STUDIO_OUTPUTS")
_ID = "Character Studio (Pipe) [RvTools]"


class CharacterStudioInputs(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Character Studio Inputs [RvTools]", display_name="Character Studio Inputs",
            category=CATEGORY.MAIN.value + CATEGORY.CHARACTER.value,
            description="Connect a model, optional folder and size overrides. Import references on New Run or by role.",
            inputs=[
                io.Custom("PIPE").Input("model_pipe", optional=True, lazy=True, raw_link=True,
                                        tooltip="Qwen Image 2.1 Smart Model Loader with CLIP and VAE. Only used for sampling."),
                io.Custom("PIPE").Input("folder_pipe", optional=True, tooltip="Destination for new projects. Use input in Resolution copies the folder dimensions."),
                *[(io.Mask if key == "mask" else io.Image).Input(
                    key, optional=True, lazy=True, raw_link=True,
                    tooltip="One photo per shot, as an image batch or list." if key == "poses" else
                    "Original scene coordinates. White selects the placement area." if key == "mask" else
                    f"Import a {key} image for review.") for key in ROLES],
                *[io.Int.Input(key, optional=True, force_input=True, min=32, max=8192,
                               tooltip=f"Override Studio {key} in pixels, with or without Smart Folder.")
                  for key in ("width", "height")],
            ], outputs=[_INPUTS.Output("pipe")])

    @classmethod
    def execute(cls, **fields):
        return io.NodeOutput(fields)


class CharacterStudio(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id=_ID, display_name="Character Studio (Pipe)", category=CATEGORY.MAIN.value + CATEGORY.CHARACTER.value,
            description="Prepare and approve references, review shots and generate takes. Ordinary queues pass gallery picks downstream.",
            inputs=[_INPUTS.Input("pipe", optional=True, lazy=True),
                    io.String.Input("configuration", default=json.dumps(defaults()), socketless=True,
                                    extra_dict={"widgetType": "RVTOOLS_CHARACTER_STUDIO", "editorSpec": editor_spec()})],
            outputs=[_OUTPUTS.Output("pipe")], is_output_node=True, is_input_list=True, enable_expand=True,
            accept_all_inputs=True, hidden=[io.Hidden.unique_id])

    @classmethod
    def validate_inputs(cls, configuration):
        try:
            parse(unwrap_value(configuration))
        except (ValueError, KeyError, TypeError, RecursionError, AttributeError) as error:
            return str(error)
        return True

    @classmethod
    def fingerprint_inputs(cls, **kwargs):
        return float("nan")

    @classmethod
    def check_lazy_status(cls, configuration, pipe=None, **kwargs):
        _, request = parse(unwrap_value(configuration))
        if request.get("action", "output") in ("load", "list", "output"):
            return []
        return ["pipe"] if isinstance(pipe, tuple) and pipe == (None,) else []

    @classmethod
    def execute(cls, configuration, pipe=None, **resolved):
        raw = unwrap_value(configuration)
        state, request = parse(raw)
        action = request.get("action", "output")
        if action == "output":
            if not state["run"]:
                return io.NodeOutput(ExecutionBlocker(None))
            return io.NodeOutput(studio.outputs(state))
        result = {"token": request.get("token", "")}
        if action == "load":
            state = restore(request["run"], request.get("revision", 0))
            # Expose existing renders as reusable edit sources on older runs
            # before a change in the editor clears the current candidates.
            studio.invalidate(state)
        elif action == "list":
            result["runs"] = runs()
        else:
            inputs = dict(unwrap_value(pipe, {}) or {})
            target, uploads = request.get("target", ""), request.get("uploads")
            needed = set()
            if action in RENDERS:
                needed.add("model_pipe")
            elif action == "new" or action == "import" and not uploads:
                needed.update([target] if target else ROLES)
            links = {k: inputs[k] for k in needed if is_link(inputs.get(k))}
            if links:
                # Expand this same role with only the required links. No worker node in the menu.
                graph = GraphBuilder()
                base = {key: inputs[key] for key in ("folder_pipe", "width", "height") if key in inputs}
                worker = graph.node(_ID, configuration=raw, pipe=base, **links)
                worker.set_override_display_id(str(cls.hidden.unique_id))
                return io.NodeOutput(worker.out(0), expand=graph.finalize())
            for key, value in resolved.items():
                if key in needed:
                    inputs[key] = value if key == "poses" else unwrap_value(value)
            before = state["revision"]
            try:
                studio.perform(state, action, inputs, target=target, uploads=uploads, owner=cls.hidden)
            except (InterruptProcessingException, Exception):
                if action in SHOT_RENDERS and state["revision"] > before:
                    # Preserve the host's interrupt/error even if the client disconnected.
                    with suppress(Exception):
                        send_checkpoint(state["run"], state["revision"], result["token"])
                raise
        if action != "list":
            result["state"] = state
        return io.NodeOutput(ExecutionBlocker(None), ui={"rvtools_studio": [result]})


class CharacterStudioOutputs(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Character Studio Outputs [RvTools]", display_name="Character Studio Outputs",
            category=CATEGORY.MAIN.value + CATEGORY.CHARACTER.value,
            description="One image, mask, prompt, seed and shot ID per gallery pick. Explicit picks follow take and shot order.",
            inputs=[_OUTPUTS.Input("pipe")],
            outputs=[
                io.Image.Output("images", is_output_list=True),
                *[io.Image.Output(key) for key in ("face", "outfit", "front", "rear")],
                io.Mask.Output("masks", is_output_list=True), io.String.Output("prompts", is_output_list=True),
                io.Int.Output("seeds", is_output_list=True), io.String.Output("shot_ids", is_output_list=True),
                io.String.Output("run_path"), io.String.Output("project_json"),
                io.String.Output("project_path", tooltip="Project folder containing sources, approvals and takes."),
                io.String.Output("refined_path", tooltip="Connect to Generation Data output_path to save finished images in the project's refined folder."),
            ])

    @classmethod
    def execute(cls, pipe):
        # A sampler with an empty image list and a connected model would try
        # to repeat the last image. Allow other, available outputs to flow.
        blocker = ExecutionBlocker(None)
        return io.NodeOutput(*(blocker if v is None or isinstance(v, list) and not v else v for v in pipe))
