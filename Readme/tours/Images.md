# 02　Design the departure sign

[← Prompts](Prompts.md)　/　[All walkthroughs](README.md)　/　[Next · Wireless routing →](Routing.md)

**Node previews**　[Images](../panels/Images.md) · [Files and sizes](../panels/Files.md)

## Make the sign

Open [image.json](../../workflows/image.json) and press **Run**. Move across **Image Comparer**. One side shows a large glowing title. The other adds the night ferry's departure time and reduces the image to 512 × 256.

![Empty Image, two lettering layers, a resize and the live comparison](../images/sign.webp)

| [Text Image with FX](../images/effects.webp) | [Image Comparer](../images/compare.webp) |
|:---|:---|
| ![Oswald Bold, white lettering and the Glow section](../images/effects.webp) | ![Slider exposing a section of the original and the finished sign](../images/compare.webp) |
| Change **NORTH PIER** to **WEST QUAY**. Open **Glow** to tune the blue halo. The next node draws the smaller amber line over the first result. | Move the divider in **Slide** or switch to **Click**. Use **Output** to choose which version travels onward when you connect another node. |

The [typefaces](../../fonts/README.md) come with the pack. To use your own background, replace **Empty Image** with **Load Image → image**. Wire it to the first `background_image` input. Keep the second layer connected to the first.

## Fit the picture

| [Load Image](../images/load.webp) | [Image Resize](../images/resize.webp) |
|:---|:---|
| ![Load Image showing the finished ferry sign and its dimensions](../images/load.webp) | ![Image Resize with Longest, 512 pixels and Keep ratio](../images/resize.webp) |
| Drop a local file on the preview. Check the dimensions beneath it. The [vision examples](Vision.md) already have this alternate input wired. | Choose **Longest**, enter `512` and keep the original ratio. Our 2:1 frame becomes 512 × 256. Change the divisor when a downstream model needs multiples of a particular size. |

For a shared target, use **Resolution Pipe**. Select the aspect first, then the pixel or megapixel preset. Check the dimensions below the divisor after rounding. For an existing picture, **Image Filter Adjustments Advanced** can change light, color and detail before comparison.

| Shared canvas size | Fine adjustments |
|:---|:---|
| ![Resolution Pipe reporting the computed width and height](../images/resolution.webp) | ![Image Filter Adjustments Advanced with Color and Light, LUT and Lens sections](../images/adjust.webp) |

## Select frames from a batch

Feed the **images** input of **Image Selector** from **Load Files From Folder** or the lettering output of [timeline.json](../../workflows/timeline.json). In the latter graph, insert the selector between the lettering node and Creator Inputs.

| Choose a range | Choose individual frames |
|:---|:---|
| ![Load Files From Folder in Single mode with range and sorting options](../images/files.webp) | ![Image Selector showing numbered NORTH PIER, DEPARTURE and OPEN SEA cards](../images/selector.webp) |
| Add one location per line. Set the sort order before choosing an index or range. Run a small range first. | Turn off **Auto confirm** for a manual pass. Pick the thumbnails and click **Confirm**. Use `indices` to carry a selection into matching prompts or filenames. |

## Keep the result

| [Smart Folder](../images/folder.webp) | [Save Images](../images/save.webp) |
|:---|:---|
| ![Smart Folder image mode with output root and date controls](../images/folder.webp) | ![Save Images output, format and metadata sections](../images/save.webp) |
| Select **Image**, choose a root and decide whether to add the date or seed. Connect its pipe to `pipe_opt` on Save Images. | Connect the comparison or selection to `images`. Check the format and metadata before running. For matching captions, connect `files` to **Save Prompt → filename_opt**. |

[Batch and folder wiring](../Workflows.md#images-prompts-and-folders)　·　[Next · Control optional branches →](Routing.md)
