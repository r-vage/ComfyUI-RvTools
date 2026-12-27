from __future__ import annotations
from comfy_api.latest import io  # type: ignore
from ...core import CATEGORY
from ...core.runtime.lazy_switch import select_switch_input
from ...core.runtime.logger import log

_LOG_PREFIX = "AnyMultiSwitch"


class RouterAnyMultiSwitch(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        type_template = io.MatchType.Template("any_type")
        return io.Schema(
            node_id="Any Multi-Switch [RvTools]",
            display_name="Any Multi-Switch",
            category=CATEGORY.MAIN.value + CATEGORY.ROUTER.value,
            description="Multi-switch for ANY inputs. Returns the first non-None input. Inputs update automatically when inputcount changes.",
            is_input_list=True,
            inputs=[
                io.Int.Input(
                    "inputcount",
                    default=2,
                    min=1,
                    max=64,
                    step=1,
                    socketless=True,
                    tooltip="Number of ANY inputs to expose. Inputs update automatically.",
                ),
                io.MatchType.Input(
                    "any_1",
                    template=type_template,
                    optional=True,
                    tooltip="Any input #1 (highest priority). Leave empty to bypass.",
                ),
                io.MatchType.Input(
                    "any_2",
                    template=type_template,
                    optional=True,
                    tooltip="Any input #2 (used if #1 is empty).",
                ),
            ],
            outputs=[
                io.MatchType.Output(type_template, id="*", is_output_list=True, tooltip="The selected output."),
            ],
            hidden=[io.Hidden.unique_id],
        )

    @classmethod
    def execute(cls, inputcount, **kwargs):
        tag = f"{_LOG_PREFIX} #{cls.hidden.unique_id}"

        key, value, _ = select_switch_input(inputcount, kwargs)
        if key is not None:
            log.debug(tag, f"Passing slot {key}")
            return io.NodeOutput(value)

        # All inputs are None/empty — pass through None
        log.debug(tag, "All slots disconnected or empty, passing None")
        return io.NodeOutput([None])
