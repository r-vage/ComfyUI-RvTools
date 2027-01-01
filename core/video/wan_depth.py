"""Use WanVideoWrapper's optional depth network with Comfy's native TI2V sampler."""

import torch

from . import wan_native
from .wan_render import _check_model


def _load(name):
    from comfy import model_management as mm
    from comfy.model_patcher import ModelPatcher
    from nodes import NODE_CLASS_MAPPINGS

    loader = NODE_CLASS_MAPPINGS.get("WanVideoControlnetLoader")
    if loader is None:
        raise ValueError("Wan 2.2 5B Depth requires WanVideoControlnetLoader from WanVideoWrapper.")
    name = wan_native.resolve_file("controlnet", name, "controlnet").relative_path
    device = mm.get_torch_device()
    precision = "bf16" if mm.should_use_bf16(device=device) else "fp16" if mm.should_use_fp16(device=device) else "fp32"
    module, = loader().loadmodel(model=name, base_precision=precision, quantization="disabled",
                                 load_device="offload_device")
    if module.controlnet_blocks[0].out_features != 3072:
        raise ValueError("Select the 5B depth ControlNet with 3072 output channels.")
    # Diffusers exposes a read-only device property. Comfy manages residency
    # on the owning module and transfers its registered children together.
    owner = torch.nn.Module()
    owner.network = module
    return ModelPatcher(owner, device, mm.unet_offload_device())


class DepthGuide:
    """Keep control residuals local to one diffusion call, including batched CFG."""

    def __init__(self, patch, images, text, settings):
        self.patch = patch
        self.control = images[..., :3].permute(3, 0, 1, 2).unsqueeze(0).contiguous() * 2 - 1
        self.text = text
        self.stride = settings["depth_stride"]
        self.strength = settings["strength"]

    def apply(self, executor, x, timestep, context, clip_fea, time_dim_concat, transformer_options, **kwargs):
        module = self.patch.model.network
        dtype = module.dtype
        batch = len(x)
        # Both CFG branches use the positive text to predict the same motion.
        control = self.control.to(x.device, dtype).expand(batch, -1, -1, -1, -1)
        text = self.text.to(x.device, dtype).expand(batch, -1, -1)
        residuals, = module(hidden_states=x.to(dtype), timestep=timestep, encoder_hidden_states=text,
                            controlnet_states=control, return_dict=False)
        options = {**transformer_options, "rvtools_depth": residuals}
        return executor(x, timestep, context, clip_fea, time_dim_concat, options, **kwargs)

    def __call__(self, args):
        block, offset = divmod(args["block_index"], self.stride)
        residuals = args["transformer_options"]["rvtools_depth"]
        if not offset and block < len(residuals):
            image = args["img"]
            residual = residuals[block].to(image)
            if residual.shape != image.shape:
                raise ValueError("Wan 5B depth tokens do not match the sampled video size.")
            return {"img": torch.add(image, residual, alpha=self.strength)}
        return args

    def models(self):
        return [self.patch]


def depth_models(model, second, resources, settings, images, text):
    from comfy.patcher_extension import WrappersMP

    for target in (model, second):
        if target is not None:
            _check_model(target, wan_native.SMALL, wan_native.FIRST)
    if "depth_patch" not in resources:
        resources["depth_patch"] = _load(settings["depth_model"])
    guide = DepthGuide(resources["depth_patch"], images, text, settings)

    def attach(target):
        patched = target.clone()
        patched.add_wrapper_with_key(WrappersMP.DIFFUSION_MODEL, "rvtools.depth", guide.apply)
        patched.set_model_double_block_patch(guide)
        return patched

    return attach(model), attach(second) if second is not None else None
