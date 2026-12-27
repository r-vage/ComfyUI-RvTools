"""Typed relays. Keep wildcard/list and purge behavior in the two Any nodes."""

from comfy_api.latest import io

from ...core import CATEGORY


def _passer(label, kind, slot, **options):
    primitive = slot == "input"
    name = f"{label} Passer"

    class TypedPasser(io.ComfyNode):
        @classmethod
        def define_schema(cls):
            if primitive:
                incoming = kind.Input(slot, force_input=True, **options)
                outgoing = kind.Output("output")
            else:
                template = io.MatchType.Template(slot, [kind])
                incoming = io.MatchType.Input(slot, template=template)
                outgoing = io.MatchType.Output(template, id=slot)
            incoming.tooltip = f"Pass through {label}." + (
                " Returns False when disconnected." if kind is io.Boolean else ""
            )
            return io.Schema(
                node_id=f"{name} [RvTools]",
                display_name=name,
                category=CATEGORY.MAIN.value + CATEGORY.ROUTER_TYPED.value,
                inputs=[incoming],
                outputs=[outgoing],
            )

        @classmethod
        def execute(cls, **inputs):
            value = inputs.get(slot)
            return io.NodeOutput(False if value is None and kind is io.Boolean else value)

    TypedPasser.__name__ = TypedPasser.__qualname__ = name.replace(" ", "")
    return TypedPasser


TYPED_PASSERS = (
    _passer("Boolean", io.Boolean, "input", optional=True),
    _passer("Float", io.Float, "input", default=0.0, min=-3.4028235e38, max=3.4028235e38, step=0.1),
    _passer("Int", io.Int, "input", default=0, min=-2147483648, max=2147483647, step=1),
    _passer("String", io.String, "input"),
    _passer("Model", io.Model, "model"),
    _passer("Clip", io.Clip, "clip"),
    _passer("VAE", io.Vae, "vae"),
    _passer("SEGS", io.SEGS, "segs"),
    _passer("Audio", io.Audio, "audio"),
    _passer("Basic Pipe", io.Custom("BASIC_PIPE"), "pipe"),
    _passer("Conditioning", io.Conditioning, "conditioning"),
    _passer("ControlNet", io.ControlNet, "control_net"),
    _passer("Detailer Pipe", io.Custom("DETAILER_PIPE"), "pipe"),
    _passer("Image", io.Image, "image"),
    _passer("Latent", io.Latent, "latent"),
    _passer("Mask", io.Mask, "mask"),
    _passer("WAN Model", io.Custom("WANVIDEOMODEL"), "model"),
    _passer("Pipe", io.Custom("PIPE"), "pipe"),
)
