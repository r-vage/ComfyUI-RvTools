"""Rebalance H3's held video context on Geiru's lighting blocks, local to one Studio part."""
import torch


LIGHTING_BLOCKS = (31, 32, 33, *range(36, 45), 47)
BALANCE = 10.0
# 39 pixel frames occupy 12 temporal slots. Slot zero is fixed, slots 1..11 have
# denoise weights 1.0 down to 0.0. Only the five below 0.5 share the anchor budget.
HELD = 12
CONTEXT_START = 7


def _dense(q, k, v):
    logits = q.float() @ k.float().transpose(-1, -2)
    logits.mul_(q.shape[-1] ** -0.5)
    return logits.softmax(-1) @ v.float(), logits.logsumexp(-1)


def _flash(q, k, v):
    # PyTorch's fused kernel returns the row log-normalizers alongside the output.
    result = torch.ops.aten._scaled_dot_product_flash_attention.default(q, k, v, 0., False)
    return result[0], result[1]


def _efficient(q, k, v):
    result = torch.ops.aten._scaled_dot_product_efficient_attention.default(q, k, v, None, True)
    return result[0], result[1][..., :q.shape[-2]]


def _kernel(q, k, v):
    if q.is_cuda:
        backend = torch.backends.cuda
        params = backend.SDPAParams(q, k, v, None, 0., False, False)
        if backend.can_use_flash_attention(params):
            return _flash
        if backend.can_use_efficient_attention(params):
            return _efficient
    return _dense


def _balance(q, k, v, anchor, context, kernel):
    full, total = kernel(q, k, v)
    still, a = kernel(q, k[:, :, anchor], v[:, :, anchor])
    motion, c = kernel(q, k[:, :, context], v[:, :, context])
    # Reweight the anchor by 10 within A+C. All other keys (including prompt,
    # image references, audio and the visible video) keep their exact mass.
    pa, pc = (a - total).exp_(), (c - total).exp_()
    delta = (BALANCE - 1) * pa * pc / (BALANCE * pa + pc).clamp_min_(1e-30)
    return full.float().addcmul_(still.float() - motion.float(), delta.unsqueeze(-1))


def attention(func, q, k, v, heads, mask=None, *, transformer_options, skip_reshape=False, **kwargs):
    layout = transformer_options.get("minimax_h3_layout")
    if (layout is None or mask is not None or not skip_reshape or q.ndim != 4
            or q.shape != k.shape or q.shape != v.shape or q.shape[1] != heads):
        raise ValueError("H3 anti-drift needs native packed H3 attention.")
    start, end, kind = layout.segments[-1]
    frames = layout.signature[1]
    if kind != "video" or end != q.shape[2] or frames <= HELD or (end - start) % frames:
        raise ValueError("H3 anti-drift could not locate the target video in the packed sequence.")
    stride = (end - start) // frames
    anchor = slice(start, start + stride)
    context = slice(start + CONTEXT_START * stride, start + HELD * stride)
    kernel = _kernel(q, k, v)
    # Keep temporary storage bounded even for long clips and non-CUDA devices.
    out = q.new_empty(q.shape[0], end, heads, q.shape[-1])
    group = 2
    rows = (max(1, 4_194_304 // (group * end)) if kernel is _dense else 16384)
    for head in range(0, heads, group):
        span = slice(head, head + group)
        for offset in range(0, end, rows):
            queries = slice(offset, offset + rows)
            mixed = _balance(q[:, span, queries], k[:, span], v[:, span], anchor, context, kernel)
            out[:, queries, span] = mixed.transpose(1, 2)
    return out.flatten(2)


def _block(existing):
    def run(args, extra):
        def dense(inputs):
            options = {**inputs["transformer_options"], "optimized_attention_override": attention}
            return extra["original_block"]({**inputs, "transformer_options": options, "attention": None})

        if existing is None:
            return dense(args)
        return existing(args, {**extra, "original_block": dense})

    return run


def patch(model):
    """Keep the original loader and any unselected attention blocks untouched."""
    clone = model.clone()
    replacements = clone.model_options["transformer_options"].get("patches_replace", {}).get("dit", {})
    for index in LIGHTING_BLOCKS:
        path = f"diffusion_model.blocks.{index}.attn.forward"
        forward = clone.get_model_object(path)
        if hasattr(forward, "_minimax_h3_sol_fallback"):
            clone.add_object_patch(path, forward._minimax_h3_sol_fallback)
        previous = replacements.get(("double_block", index))
        clone.set_model_patch_replace(_block(previous), "dit", "double_block", index)
    return clone
