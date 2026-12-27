from comfy_api.latest import io  # type: ignore

from ...core import CATEGORY, purge_vram
from ...core.runtime.logger import log

_LOG_PREFIX = "IfAElseB"
_MISSING = object()


def _condition(value):
    # Wildcard connections can carry tensors or valid falsy data such as 0 and "".
    return value if isinstance(value, bool) else value is not None


def _items(values):
    # The scheduler marks pending links with (None,) and returns [] for an
    # empty list producer. Both need a slot to keep other inputs aligned.
    if isinstance(values, (tuple, list)):
        return values or (None,)
    return (values,)


class RouterIfElse(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        type_template = io.MatchType.Template("any_type")
        return io.Schema(
            node_id="IF A Else B [RvTools]",
            display_name="IF A Else B",
            category=CATEGORY.MAIN.value + CATEGORY.ROUTER.value,
            is_input_list=True,
            inputs=[
                io.MatchType.Input(
                    "on_true",
                    template=type_template,
                    lazy=True,
                    optional=True,
                    tooltip="Return this value when the condition is true, or None if disconnected.",
                ),
                io.MatchType.Input(
                    "on_false",
                    template=type_template,
                    lazy=True,
                    optional=True,
                    tooltip="Return this value when the condition is false, or None if disconnected.",
                ),
                io.Boolean.Input(
                    "boolean",
                    default=False,
                    tooltip="Choose the true or false branch. For non-Boolean values, only None selects false.",
                ),
                io.Boolean.Input(
                    "Purge_VRAM",
                    default=False,
                    tooltip="Unload models and clear unused VRAM once per run after the selected input is ready.",
                ),
            ],
            outputs=[
                io.MatchType.Output(type_template, id="output", is_output_list=True, tooltip="The output value."),
            ],
            hidden=[io.Hidden.unique_id, io.Hidden.dynprompt],
        )

    @classmethod
    def check_lazy_status(cls, on_true=_MISSING, on_false=_MISSING, boolean=False, Purge_VRAM=False):
        # A disconnected input is omitted. A resolved [] or [None] is ready.
        choices = {_condition(value) for value in _items(boolean)}
        branches = (("on_true", True, on_true), ("on_false", False, on_false))
        return [
            key for key, choice, value in branches
            if choice in choices and (value is None or (isinstance(value, tuple) and value == (None,)))
        ]

    @classmethod
    def execute(cls, on_true=None, on_false=None, boolean=False, Purge_VRAM=False):
        # ComfyUI cannot repeat the last element of an empty input. Map whole
        # lists here, preserving the usual repeat-last rule for nonempty ones.
        conditions, purge = _items(boolean), _items(Purge_VRAM)
        yes, no = _items(on_true), _items(on_false)
        if any(purge):
            purge_vram()
        count = max(len(conditions), len(purge), len(yes), len(no))
        result = []
        for i in range(count):
            branch = yes if _condition(conditions[min(i, len(conditions) - 1)]) else no
            result.append(branch[min(i, len(branch) - 1)])
        log.debug(_LOG_PREFIX, f"Routed {count} value(s)")
        return io.NodeOutput(result)
