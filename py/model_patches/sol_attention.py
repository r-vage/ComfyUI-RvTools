"""Sol-Attn and MiniMax H3 V3 nodes. No GPU backend is imported during discovery."""

from comfy_api.latest import io

from ...core import CATEGORY


def _schema(name, description, *controls, graph=False):
    outputs = [io.Model.Output()]
    if graph:
        outputs = [io.Model.Output(display_name="model"), io.Image.Output(display_name="tau_graph")]
    return io.Schema(
        node_id=f"{name} [RvTools]",
        display_name=name,
        category=CATEGORY.MAIN.value + CATEGORY.MODEL_PATCHES.value,
        description=description,
        inputs=[io.Model.Input("model"), io.Boolean.Input("enabled", default=True), *controls],
        outputs=outputs,
    )


def _tau(name="tau", default=1.3):
    return io.Float.Input(
        name,
        default=default,
        min=0.0,
        max=4.0,
        step=0.05,
        tooltip="Higher thresholds let Sol approximate more blocks. This can improve speed and reduce fidelity.",
    )


def _limits(step):
    return [
        io.Int.Input(
            "min_tokens",
            default=4096,
            min=256,
            max=131072,
            step=step,
            tooltip="Use the previous attention backend below this token count.",
        ),
        io.Boolean.Input(
            "strict", default=False, tooltip="Raise kernel errors while checking a new GPU or Triton build."
        ),
    ]


def _precision():
    return [
        io.Combo.Input(
            "thresh_type",
            options=["diag", "exact"],
            default="diag",
            tooltip="Use diagonal statistics or compute the full second moment for more precise routing.",
        ),
        io.Boolean.Input("int8_qk", default=False, tooltip="Quantize queries and key residuals in exact blocks."),
        io.Boolean.Input(
            "int8_pv", default=False, tooltip="Also quantize the probability × value product. Requires int8_qk."
        ),
    ]


def _conditioning():
    return [
        io.Combo.Input(
            "sink_conditioning",
            options=["exact_kv", "exact_kv_and_rows", "off"],
            default="exact_kv",
            tooltip="Keep conditioning keys and values exact. Optionally keep their query rows dense too.",
        ),
        io.String.Input(
            "dense_blocks",
            default="",
            multiline=False,
            dynamic_prompts=False,
            tooltip="Keep selected blocks on the previous backend. Use zero-based indices or ranges like 0-3,47,-1. Negative indices count from the end.",
        ),
    ]


class SolAttentionPatch(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return _schema(
            "Sol-Attn (sparse attention)",
            "Use approximate Triton attention for BF16 self-attention on supported NVIDIA GPUs. "
            "Masked calls, unsupported shapes, and precision opt-outs use the existing backend.",
            _tau(),
            *_limits(64),
            *_precision(),
        )

    @classmethod
    def execute(cls, model, enabled, tau, min_tokens, strict, thresh_type, int8_qk, int8_pv):
        from ...core.models.sol_attention.attention import patch_attention

        return io.NodeOutput(patch_attention(model, enabled, tau, min_tokens, strict, thresh_type, int8_qk, int8_pv))


class MiniMaxH3ChunkFeedForward(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return _schema(
            "MiniMax H3 Chunk FeedForward",
            "Split feed-forward activations across token chunks to lower peak VRAM. Works without Triton.",
            io.Int.Input(
                "chunks",
                default=2,
                min=1,
                max=64,
                step=1,
                tooltip="One bypasses the patch. More chunks can reduce throughput.",
            ),
            io.Int.Input(
                "min_tokens",
                default=8192,
                min=256,
                max=131072,
                step=256,
                tooltip="Leave shorter feed-forward calls unchanged.",
            ),
        )

    @classmethod
    def execute(cls, model, enabled, chunks, min_tokens):
        from ...core.models.sol_attention.minimax import patch_feed_forward

        return io.NodeOutput(patch_feed_forward(model, enabled, chunks, min_tokens))


class MiniMaxH3FusedModulation(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return _schema(
            "MiniMax H3 Fused Modulation",
            "Fuse segmented AdaLN and gated residual updates with Triton, preserving BF16 rounding and "
            "attention callbacks. Per-token modulation uses the original block.",
        )

    @classmethod
    def execute(cls, model, enabled):
        from ...core.models.sol_attention.minimax import patch_fused_modulation

        return io.NodeOutput(patch_fused_modulation(model, enabled))


class MiniMaxH3MemoryEfficientSolAttentionPatch(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return _schema(
            "MiniMax H3 Memory Efficient Sol Attention Patch",
            "Read the fused H3 projection directly to avoid extra query, key and value copies. Requires Triton. "
            "If the conditioning layout cannot be verified, protected calls use the previous backend.",
            _tau(),
            *_limits(256),
            *_precision(),
            *_conditioning(),
        )

    @classmethod
    def execute(
        cls, model, enabled, tau, min_tokens, strict, thresh_type, int8_qk, int8_pv, sink_conditioning, dense_blocks
    ):
        from ...core.models.sol_attention.minimax import patch_memory_attention

        return io.NodeOutput(
            patch_memory_attention(
                model,
                enabled,
                tau,
                min_tokens,
                strict,
                thresh_type,
                int8_qk,
                int8_pv,
                sink_conditioning,
                dense_blocks,
            )
        )


class MiniMaxH3ScheduledSolAttentionPatch(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return _schema(
            "MiniMax H3 Scheduled Sol Attention Patch",
            "Adjust the H3 Sol threshold as the sampler's sigma decreases. Requires Triton. "
            "Connect tau_graph to Preview Image to see the schedule.",
            _tau("tau_start"),
            _tau("tau_end", 0.8),
            io.Combo.Input(
                "curve",
                options=["linear", "cosine", "sqrt", "smoothstep", "exponential", "step"],
                default="linear",
                tooltip="Shape of the transition from tau_start to tau_end.",
            ),
            *_limits(256),
            io.Float.Input(
                "dense_percent",
                default=0.0,
                min=0.0,
                max=0.9,
                step=0.05,
                tooltip="Use the previous attention backend for this initial fraction of the sigma range.",
            ),
            *_precision(),
            *_conditioning(),
            graph=True,
        )

    @classmethod
    def execute(
        cls,
        model,
        enabled,
        tau_start,
        tau_end,
        curve,
        min_tokens,
        strict,
        dense_percent,
        thresh_type,
        int8_qk,
        int8_pv,
        sink_conditioning,
        dense_blocks,
    ):
        from ...core.models.sol_attention.minimax import patch_scheduled_attention

        return io.NodeOutput(
            *patch_scheduled_attention(
                model,
                enabled,
                tau_start,
                tau_end,
                curve,
                min_tokens,
                strict,
                dense_percent,
                thresh_type,
                int8_qk,
                int8_pv,
                sink_conditioning,
                dense_blocks,
            )
        )


class MiniMaxH3DiffAidTextModulation(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return _schema(
            "MiniMax H3 Diff-Aid Text Modulation (Experimental)",
            "Scale language features in native H3 blocks while keeping the packed stream in place. "
            "This experiment uses no trained Aid weights and has no established quality benefit.",
            io.String.Input(
                "block_indices",
                default="1,13,25,37,50",
                multiline=False,
                dynamic_prompts=False,
                tooltip="Comma-separated H3 block numbers starting at one.",
            ),
            io.Float.Input(
                "strength",
                default=0.2,
                min=-1.0,
                max=1.0,
                step=0.01,
                tooltip="Scale language features by 1 + strength. Zero bypasses the patch.",
            ),
            io.Float.Input(
                "sigma_start",
                default=0.0,
                min=0.0,
                max=1.0,
                step=0.001,
                tooltip="Lower active bound relative to this run's highest sigma.",
            ),
            io.Float.Input(
                "sigma_end",
                default=1.0,
                min=0.0,
                max=1.0,
                step=0.001,
                tooltip="Upper active bound relative to this run's highest sigma.",
            ),
            io.Float.Input(
                "sigma_ramp",
                default=0.0,
                min=0.0,
                max=0.5,
                step=0.001,
                advanced=True,
                tooltip="Smooth the fade outside the active sigma window. Zero uses hard boundaries.",
            ),
            io.Combo.Input(
                "token_weight_mode",
                options=["none", "linear", "exponential"],
                default="none",
                tooltip="Weight the language tokens in order, skipping visual and audio rows.",
            ),
            io.Float.Input(
                "token_tail",
                default=0.35,
                min=0.0,
                max=1.0,
                step=0.01,
                advanced=True,
                tooltip="Last language token's relative weight when weighting is active.",
            ),
            io.Boolean.Input(
                "cond_only",
                default=True,
                advanced=True,
                tooltip="Apply only to a confirmed conditional branch. Unknown or mixed branches bypass.",
            ),
        )

    @classmethod
    def execute(
        cls,
        model,
        enabled,
        block_indices,
        strength,
        sigma_start,
        sigma_end,
        sigma_ramp,
        token_weight_mode,
        token_tail,
        cond_only,
    ):
        from ...core.models.sol_attention.text_modulation import patch_text_modulation

        return io.NodeOutput(
            patch_text_modulation(
                model,
                enabled,
                block_indices,
                strength,
                sigma_start,
                sigma_end,
                sigma_ramp,
                token_weight_mode,
                token_tail,
                cond_only,
            )
        )
