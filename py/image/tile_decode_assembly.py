# Tile Decode & Assembly [RvTools]
# Combines VAE tiled decode + list→batch conversion + tile assembly in a single node.
# Accepts latent tiles from sampler, decodes each with tiled VAE, assembles into final image.
# Pair with Tile Split [RvTools] — connected via the tile_pipe output.

import torch  # type: ignore
from comfy_api.latest import io  # type: ignore

from ...core.ui.operation_panel import OperationPanel
from ...core import CATEGORY
from ...core.runtime.logger import log
from ...core.image.image_helpers import unwrap_value
from ...core.image.tiles import assemble_tiles, tile_groups

_LOG_PREFIX = "TileDecodeAssy"
_TILE_PIPE_TYPE = "RVTOOLS_TILE_PIPE"


class ImageTileDecodeAssembly(OperationPanel, io.ComfyNode):
    PANEL_KIND = "tile_decode"

    @classmethod
    def operation_schema(cls):
        return io.Schema(
            node_id="Tile Decode & Assembly [RvTools]",
            display_name="Tile Decode & Assembly",
            category=CATEGORY.MAIN.value + CATEGORY.IMAGE_TRANSFORMS.value,
            inputs=[
                io.Latent.Input(
                    "samples",
                    tooltip="Latent tile samples from sampler. "
                    "Accepts both batch and list — list is auto-converted to batch.",
                ),
                io.Vae.Input("vae", tooltip="VAE for tiled decoding."),
                io.Custom(_TILE_PIPE_TYPE).Input("tile_pipe", tooltip="Tile pipe from Tile Split node."),
                io.Int.Input(
                    "tile_size",
                    default=0,
                    min=0,
                    max=4096,
                    step=32,
                    tooltip="VAE decode tile size in pixels. "
                    "0 = auto from pipe (uses tile dimensions — optimal, no internal tiling). "
                    "Set manually to reduce VRAM (e.g. 512 for SD/SDXL, 1024 for Flux2).",
                ),
                io.Int.Input(
                    "overlap",
                    default=0,
                    min=0,
                    max=4096,
                    step=32,
                    tooltip="VAE decode tile overlap in pixels. "
                    "0 = auto (tile_size // 8, min 32). "
                    "Higher = less color banding, more VRAM. "
                    "Only used when tile_size < tile dimensions.",
                ),
                io.Int.Input(
                    "padding",
                    default=128,
                    min=0,
                    max=512,
                    step=8,
                    tooltip="Image-level gradient blend width at tile seams.",
                ),
            ],
            outputs=[
                io.Image.Output("image", tooltip="Reconstructed full image.", is_output_list=True),
            ],
            is_input_list=True,
            description="All-in-one: VAE tiled decode + list→batch + tile assembly. "
            "Eliminates VAE Decode (Tiled), IMAGE_LIST_TO_BATCH, and Tile Assembly nodes. "
            "Connect tile_pipe from Tile Split.",
        )

    @classmethod
    def execute_operation(cls, samples, vae, tile_pipe, tile_size, overlap, padding):
        vae = unwrap_value(vae, None)
        tile_size = unwrap_value(tile_size, 0)
        overlap = unwrap_value(overlap, 0)
        padding = unwrap_value(padding, 128)

        # Flatten samples/latents
        latents = []

        def _flatten_samples(item):
            if isinstance(item, list):
                for sub in item:
                    _flatten_samples(sub)
            elif isinstance(item, dict) and "samples" in item:
                t = item["samples"]
                if t.is_nested:
                    t = torch.stack(t.unbind())
                for i in range(t.shape[0]):
                    latents.append(t[i : i + 1, ...])

        _flatten_samples(samples)

        assembled_images = []
        for tile_pipe_i, slice_latents in tile_groups(tile_pipe, latents):
            grid_size = tile_pipe_i["grid_size"]
            latent = torch.cat(slice_latents, dim=0)

            # Auto tile_size: use tile dimensions from pipe (decode each tile whole)
            curr_tile_size = tile_size
            if curr_tile_size <= 0:
                pipe_tile_size = tile_pipe_i.get("tile_size")
                if pipe_tile_size:
                    curr_tile_size = max(pipe_tile_size[0], pipe_tile_size[1])
                else:
                    curr_tile_size = 1024

            curr_overlap = overlap
            if curr_overlap <= 0:
                curr_overlap = max(32, curr_tile_size // 8)

            if curr_tile_size < curr_overlap * 4:
                curr_overlap = curr_tile_size // 4

            temporal_compression = vae.temporal_compression_decode()
            if temporal_compression is not None:
                temporal_size = max(2, 64 // temporal_compression)
                temporal_overlap = max(1, min(temporal_size // 2, 8 // temporal_compression))
            else:
                temporal_size = None
                temporal_overlap = None

            compression = vae.spacial_compression_decode()

            log.msg(
                _LOG_PREFIX,
                f"Decoding grid {grid_size[0]}x{grid_size[1]} ({latent.shape[0]} tiles) — VAE tile_size={curr_tile_size}, overlap={curr_overlap}",
            )

            images = vae.decode_tiled(
                latent,
                tile_x=curr_tile_size // compression,
                tile_y=curr_tile_size // compression,
                overlap=curr_overlap // compression,
                tile_t=temporal_size,
                overlap_t=temporal_overlap,
            )

            if len(images.shape) == 5:
                images = images.reshape(-1, images.shape[-3], images.shape[-2], images.shape[-1])

            assembled_images.append(assemble_tiles(images, tile_pipe_i, padding))

        return io.NodeOutput(assembled_images)
