"""Model-local sparse self-attention adapted from ComfyUI-sol-attn.

The NVIDIA Sana kernel expects unmasked BF16 self-attention with 128-wide
heads. Preserve the existing backend for incompatible calls and opt-outs.
See THIRD_PARTY_NOTICES.md for attribution.
"""

import inspect
from functools import cache

import torch

from ...runtime.logger import log

SUPPORTED_ARCHES = {(8, 6), (8, 9), (9, 0), (10, 0), (12, 0), (12, 1)}


@cache
def _backend():
    # A missing optional runtime must not block registration, FFN, or text modulation.
    try:
        from ....extern.sol_kernel.fwd import sol_attn
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"
    return sol_attn, None


def require_backend():
    kernel, error = _backend()
    if kernel is None:
        raise RuntimeError(f"Sol-Attn requires a compatible Triton runtime. Backend import failed: {error}")
    return kernel


def _attention_arguments(mask=None, attn_precision=None, skip_reshape=False, skip_output_reshape=False, **kwargs):
    """ComfyUI's trailing attention arguments, shared across its backends."""


_ATTENTION_SIGNATURE = inspect.signature(_attention_arguments)


class _Unsupported(Exception):
    pass


class _DispatchLog:
    def __init__(self):
        self.active = False
        self.fallbacks = set()

    def hit(self):
        if not self.active:
            log.info("Sol-Attn", "active")
            self.active = True

    def miss(self, reason):
        if reason not in self.fallbacks:
            self.fallbacks.add(reason)
            log.info("Sol-Attn", f"dense fallback: {reason}")


def _make_override(
    tau: float,
    min_tokens: int,
    strict: bool,
    fallback_override=None,
    thresh_type: str = "diag",
    int8_qk: bool = False,
    int8_pv: bool = False,
):
    dispatch_log = _DispatchLog()

    def override(func, q, k, v, heads, *args, **kwargs):
        # Bind outside the fallback catch: duplicate/extra positional arguments
        # are caller errors, even when strict kernel checking is disabled.
        bound = _ATTENTION_SIGNATURE.bind(*args, **kwargs)
        bound.apply_defaults()
        mask = bound.arguments["mask"]
        skip_reshape = bound.arguments["skip_reshape"]
        skip_output_reshape = bound.arguments["skip_output_reshape"]

        try:
            options = kwargs.get("transformer_options") or {}
            if kwargs.get("low_precision_attention", True) is False or options.get("low_precision_attention") is False:
                raise _Unsupported("low_precision_attention=False")
            if bound.arguments["attn_precision"] == torch.float32:
                raise _Unsupported("float32 attention precision requested")
            if mask is not None:
                raise _Unsupported("attention mask present")
            if not skip_reshape or q.dim() != 4:
                raise _Unsupported("not the 4D skip_reshape path")

            b, h, n, d = q.shape
            if heads != h:
                raise _Unsupported(f"heads argument {heads} != tensor heads {h}")
            if d != 128:
                raise _Unsupported(f"head_dim {d} != 128")
            if k.shape != q.shape or v.shape != q.shape:
                raise _Unsupported("q/k/v shape mismatch (cross-attention?)")
            if any(x.dtype != torch.bfloat16 for x in (q, k, v)):
                raise _Unsupported("q/k/v must use bfloat16")
            if q.device.type != "cuda" or k.device != q.device or v.device != q.device:
                raise _Unsupported("q/k/v must share a CUDA device")
            if any(x.requires_grad for x in (q, k, v)):
                raise _Unsupported("autograd requested")
            arch = torch.cuda.get_device_capability(q.device)
            if arch not in SUPPORTED_ARCHES:
                raise _Unsupported(f"unsupported SM{arch[0]}{arch[1]}")
            if n < min_tokens:
                raise _Unsupported(f"{n} tokens < minimum {min_tokens}")

            sol_attn = require_backend()
            # Comfy hands us BHSD; Sol-Attn wants BTHD, contiguous.
            qt = q.transpose(1, 2).contiguous()
            kt = k.transpose(1, 2).contiguous()
            vt = v.transpose(1, 2).contiguous()

            out = sol_attn(
                qt,
                kt,
                vt,
                scale=kwargs.get("scale", None),
                tau=tau,
                thresh_type=thresh_type,
                int8_qk=int8_qk,
                int8_pv=int8_pv,
            )  # (B, T, H, D)

            dispatch_log.hit()
            if skip_output_reshape:
                return out.transpose(1, 2)  # (B, H, T, D)
            return out.reshape(b, n, h * d)  # (B, T, H*D)

        except _Unsupported as e:
            dispatch_log.miss(str(e))
        except Exception as e:
            if strict:
                raise
            dispatch_log.miss(f"{type(e).__name__}: {e}")

        if fallback_override is not None:
            return fallback_override(func, q, k, v, heads, *args, **kwargs)
        return func(q, k, v, heads, *args, **kwargs)

    override._sol_attn_fallback = fallback_override
    return override


def patch_attention(
    model, enabled, tau, min_tokens=4096, strict=False, thresh_type="diag", int8_qk=False, int8_pv=False
):
    if not enabled:
        return model
    m = model.clone()
    opts = dict(m.model_options.get("transformer_options", {}))
    fallback_override = opts.get("optimized_attention_override")
    if hasattr(fallback_override, "_sol_attn_fallback"):
        fallback_override = fallback_override._sol_attn_fallback
    opts["optimized_attention_override"] = _make_override(
        float(tau),
        int(min_tokens),
        bool(strict),
        fallback_override,
        thresh_type,
        bool(int8_qk),
        bool(int8_pv),
    )
    m.model_options["transformer_options"] = opts
    log.info("Sol-Attn", f"patched (tau={float(tau):.2f}, min_tokens={int(min_tokens)}, strict={bool(strict)})")
    return m
