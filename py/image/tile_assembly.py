# Tile Assembly [RvTools]
# Reassembles processed tiles into a single image with smooth gradient blending.
# Pair with Tile Split [RvTools] — connected via the tile_pipe output.

from comfy_api.latest import io  # type: ignore

from ...core.ui.operation_panel import OperationPanel
from ...core import CATEGORY
from ...core.image.image_helpers import unwrap_value, flatten_images
from ...core.image.tiles import assemble_tiles, tile_groups

_TILE_PIPE_TYPE = "RVTOOLS_TILE_PIPE"


class ImageTileAssembly(OperationPanel, io.ComfyNode):
    PANEL_KIND = "tile_assembly"

    @classmethod
    def operation_schema(cls):
        return io.Schema(
            node_id="Tile Assembly [RvTools]",
            display_name="Tile Assembly",
            category=CATEGORY.MAIN.value + CATEGORY.IMAGE_TRANSFORMS.value,
            inputs=[
                io.Image.Input("tiles", tooltip="Batch of processed tile images."),
                io.Custom(_TILE_PIPE_TYPE).Input(
                    "tile_pipe",
                    tooltip="Tile pipe from Tile Split node (positions, original size, grid size).",
                ),
                io.Int.Input(
                    "padding",
                    default=64,
                    min=0,
                    max=512,
                    step=8,
                    tooltip="Gradient blend width in pixels at tile overlaps.",
                ),
            ],
            outputs=[
                io.Image.Output("image", tooltip="Reconstructed full image.", is_output_list=True),
            ],
            is_input_list=True,
            description="Reassemble tiles into a single image with smooth gradient blending. "
            "Connect tile_pipe from Tile Split to carry positions and grid metadata.",
        )

    @classmethod
    def execute_operation(cls, tiles, tile_pipe, padding):
        padding = unwrap_value(padding, 64)

        images = [tile[0] for tile in flatten_images(tiles)]
        return io.NodeOutput([assemble_tiles(group, layout, padding) for layout, group in tile_groups(tile_pipe, images)])
