"""Validate tile groups before assembly or decoding and blend without losing alpha."""

from PIL import Image

from .image_helpers import pil2tensor, tensor2pil


def tile_groups(tile_pipe, tiles):
    """Match every input to one grid, including a list of multi-image splits."""
    layouts = []

    def collect(value):
        if isinstance(value, (list, tuple)):
            for item in value:
                collect(item)
        elif value is not None and value != {}:
            if not isinstance(value, dict):
                raise ValueError("Expected a tile pipe from Tile Split.")
            grid = value.get("grid_size")
            if not isinstance(grid, (list, tuple)) or len(grid) != 2 or not all(type(n) is int and n > 0 for n in grid):
                raise ValueError("Expected positive column and row counts in the tile pipe.")
            positions = value.get("positions")
            if not isinstance(positions, (list, tuple)) or len(positions) != grid[0] * grid[1]:
                raise ValueError("The number of tile positions does not match the grid.")
            layouts.append(value)

    collect(tile_pipe)
    if not layouts and tiles:
        raise ValueError("Connect the tile pipe from Tile Split.")
    total = sum(len(layout["positions"]) for layout in layouts)
    if len(tiles) != total:
        raise ValueError(f"Incorrect tile count. Expected {total} tiles from Tile Split, received {len(tiles)}.")
    start = 0
    for layout in layouts:
        end = start + len(layout["positions"])
        yield layout, tiles[start:end]
        start = end


def _create_gradient_mask(size, direction):
    mask = Image.new("L", size)
    if direction == "horizontal":
        for i in range(size[0]):
            value = int(255 * (1 - i / size[0]))
            mask.paste(value, (i, 0, i + 1, size[1]))
    else:
        for i in range(size[1]):
            value = int(255 * (1 - i / size[1]))
            mask.paste(value, (0, i, size[0], i + 1))
    return mask


def _blend_tiles(tile1, tile2, overlap_size, direction, padding):
    blend_size = min(padding, overlap_size)

    if blend_size == 0:
        if direction == "horizontal":
            result = Image.new(tile1.mode, (tile1.width + tile2.width - overlap_size, tile1.height))
            result.paste(tile1.crop((0, 0, tile1.width - overlap_size, tile1.height)), (0, 0))
            result.paste(tile2, (tile1.width - overlap_size, 0))
        else:
            result = Image.new(tile1.mode, (tile1.width, tile1.height + tile2.height - overlap_size))
            result.paste(tile1.crop((0, 0, tile1.width, tile1.height - overlap_size)), (0, 0))
            result.paste(tile2, (0, tile1.height - overlap_size))
        return result

    offset_total = overlap_size - blend_size

    if direction == "horizontal":
        offset_left = offset_total // 2
        offset_right = offset_total - offset_left

        mask = _create_gradient_mask((blend_size, tile1.height), "horizontal")
        crop1 = tile1.crop(
            (
                tile1.width - overlap_size + offset_left,
                0,
                tile1.width - offset_right,
                tile1.height,
            )
        )
        crop2 = tile2.crop((offset_left, 0, offset_left + blend_size, tile2.height))

        if crop1.size != crop2.size:
            raise ValueError(f"Blend crop mismatch: {crop1.size} vs {crop2.size}")

        blended = Image.composite(crop1, crop2, mask)
        result = Image.new(tile1.mode, (tile1.width + tile2.width - overlap_size, tile1.height))
        result.paste(
            tile1.crop((0, 0, tile1.width - overlap_size + offset_left, tile1.height)),
            (0, 0),
        )
        result.paste(blended, (tile1.width - overlap_size + offset_left, 0))
        result.paste(
            tile2.crop((offset_left + blend_size, 0, tile2.width, tile2.height)),
            (tile1.width - offset_right, 0),
        )
    else:
        offset_top = offset_total // 2
        offset_bottom = offset_total - offset_top

        mask = _create_gradient_mask((tile1.width, blend_size), "vertical")
        crop1 = tile1.crop(
            (
                0,
                tile1.height - overlap_size + offset_top,
                tile1.width,
                tile1.height - offset_bottom,
            )
        )
        crop2 = tile2.crop((0, offset_top, tile2.width, offset_top + blend_size))

        if crop1.size != crop2.size:
            raise ValueError(f"Blend crop mismatch: {crop1.size} vs {crop2.size}")

        blended = Image.composite(crop1, crop2, mask)
        result = Image.new(tile1.mode, (tile1.width, tile1.height + tile2.height - overlap_size))
        result.paste(
            tile1.crop((0, 0, tile1.width, tile1.height - overlap_size + offset_top)),
            (0, 0),
        )
        result.paste(blended, (0, tile1.height - overlap_size + offset_top))
        result.paste(
            tile2.crop((0, offset_top + blend_size, tile2.width, tile2.height)),
            (0, tile1.height - offset_bottom),
        )

    return result


def assemble_tiles(tiles, layout, padding):
    """Blend one complete row-major grid of HWC tiles."""
    positions = layout["positions"]
    if len(tiles) != len(positions):
        raise ValueError(f"Incorrect decoded tile count. Expected {len(positions)} images, received {len(tiles)}.")
    columns, rows = layout["grid_size"]
    result = None
    for row in range(rows):
        offset = row * columns
        strip = tensor2pil(tiles[offset].unsqueeze(0))
        for index in range(offset + 1, offset + columns):
            overlap = positions[index - 1][2] - positions[index][0]
            picture = tensor2pil(tiles[index].unsqueeze(0))
            strip = _blend_tiles(strip, picture, overlap, "horizontal", padding)
        if result is None:
            result = strip
        else:
            overlap = positions[offset - columns][3] - positions[offset][1]
            result = _blend_tiles(result, strip, overlap, "vertical", padding)
    return pil2tensor(result)
