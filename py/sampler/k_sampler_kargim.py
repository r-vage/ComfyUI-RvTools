"""Kargim's native sampler controls and sockets from Eclipse 4.4.28."""

from comfy.samplers import KSampler
from comfy_api.latest import io

from ...core import CATEGORY
from ...core.runtime.seed_cache import automatic_fingerprint
from ...core.sampling.sampler_execution import sample_advanced


class SamplerKSamplerKargim(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="KSampler (Kargim) [RvTools]",
            display_name="KSampler (Kargim)",
            category=CATEGORY.MAIN.value + CATEGORY.SAMPLER.value,
            description=(
                "Sample and decode an image or latent. Supply the model, VAE and conditioning directly or through "
                "a PIPE. Connected inputs take priority. Each output is also available in the updated pipe."
            ),
            is_output_node=True,
            inputs=[
                io.Custom("PIPE").Input(
                    "pipe",
                    optional=True,
                    tooltip="Optional model, VAE, conditioning, latent or image and sampler settings.",
                ),
                io.Boolean.Input(
                    "allow_overwrite",
                    default=False,
                    label_on="yes",
                    label_off="no",
                    tooltip="Use supplied pipe values for steps, CFG, sampler, scheduler, denoise and seed. "
                    "Wired values always win. Tiling and preview stay local.",
                ),
                io.Model.Input("model", optional=True, tooltip="Denoising model. Overrides the pipe model."),
                io.Vae.Input("vae", optional=True, tooltip="VAE for encoding and decoding. Overrides the pipe VAE."),
                io.Int.Input("steps", default=8, min=1, max=10000, tooltip="Number of denoising steps."),
                io.Float.Input(
                    "cfg", default=1.0, min=0.0, max=100.0, step=0.1, tooltip="Classifier-free guidance scale."
                ),
                io.Combo.Input(
                    "sampler_name", options=KSampler.SAMPLERS, default="res_multistep", tooltip="Sampling algorithm."
                ),
                io.Combo.Input("scheduler", options=KSampler.SCHEDULERS, default="simple", tooltip="Noise schedule."),
                io.Conditioning.Input(
                    "positive", optional=True, tooltip="Overrides positive conditioning from the pipe."
                ),
                io.Conditioning.Input(
                    "negative", optional=True, tooltip="Overrides negative conditioning from the pipe."
                ),
                io.Latent.Input(
                    "latent", optional=True, tooltip="Denoise this latent in place of the pipe's latent or image."
                ),
                io.Image.Input(
                    "image", optional=True, tooltip="Encode this image before sampling. Takes priority over the latent."
                ),
                io.Float.Input(
                    "denoise", default=1.0, min=0.0, max=1.0, step=0.01, tooltip="Amount of denoising to apply."
                ),
                io.Boolean.Input(
                    "tiled_decode",
                    default=False,
                    label_on="enable",
                    label_off="disable",
                    tooltip="Use tiles for VAE encoding and decoding to reduce peak memory use.",
                ),
                io.Int.Input("tile_size", default=512, min=64, max=4096, step=32, tooltip="VAE tile size in pixels."),
                io.Combo.Input(
                    "preview_mode",
                    options=["Preview", "None"],
                    default="Preview",
                    tooltip="Show live sampling and the decoded result. None hides both and keeps the image output.",
                ),
                io.Int.Input(
                    "seed",
                    default=42,
                    min=-3,
                    max=2**64 - 1,
                    control_after_generate=True,
                    tooltip="Use -1 for random, -2 to increment the last queued seed or -3 to decrement it.",
                ),
            ],
            outputs=[
                io.Custom("PIPE").Output(
                    "pipe", tooltip="Updated pipe with the sampled latent, image, size and settings."
                ),
                io.Model.Output("model", tooltip="The resolved model."),
                io.Vae.Output("vae", tooltip="The resolved VAE."),
                io.Conditioning.Output("positive", tooltip="The resolved positive conditioning."),
                io.Conditioning.Output("negative", tooltip="The resolved negative conditioning."),
                io.Latent.Output("latent", tooltip="The denoised latent."),
                io.Image.Output("image", tooltip="The decoded image."),
            ],
            hidden=[io.Hidden.prompt, io.Hidden.extra_pnginfo, io.Hidden.unique_id],
        )

    @classmethod
    def fingerprint_inputs(cls, seed=0, **_inputs):
        return automatic_fingerprint() if seed in (-1, -2, -3) else seed

    @classmethod
    def execute(
        cls,
        steps,
        cfg,
        sampler_name,
        scheduler,
        denoise,
        seed,
        model=None,
        vae=None,
        positive=None,
        negative=None,
        preview_mode="Preview",
        tiled_decode=False,
        tile_size=512,
        latent=None,
        image=None,
        pipe=None,
        allow_overwrite=False,
    ):
        return sample_advanced(
            steps,
            cfg,
            sampler_name,
            scheduler,
            denoise,
            seed,
            model=model,
            vae=vae,
            positive=positive,
            negative=negative,
            preview_mode=preview_mode,
            tiled_decode=tiled_decode,
            tile_size=tile_size,
            latent=latent,
            image=image,
            pipe=pipe,
            allow_overwrite=allow_overwrite,
            prompt=cls.hidden.prompt,
            extra_pnginfo=cls.hidden.extra_pnginfo,
            unique_id=cls.hidden.unique_id,
        )
