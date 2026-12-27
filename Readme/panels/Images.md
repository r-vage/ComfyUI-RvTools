# Images, layers and selections

[All node previews](../Visual_Tour.md)　/　[Node catalog](../Nodes.md)　/　[Build the sign](../tours/Images.md)

[image.json](../../workflows/image.json) starts with a plain background. Drop an image on Load Image to try the same lettering over a photograph. Keep both versions connected to the comparer while you work.

[Load Image](#load-image) · [Text Image with FX](#text-image-with-fx) · [Image with FX](#image-with-fx) · [Image Resize](#image-resize) · [Image Filter Adjustments Advanced](#image-filter-adjustments-advanced) · [Image Comparer](#image-comparer) · [Image Selector](#image-selector) · [IO Slice & Dice](#io-slice--dice) · [Tile Split](#tile-split)

## Load Image

Drop [the lighthouse print](../images/lighthouse.webp) onto the preview. It has pixels and dimensions, but no embedded generation settings. Try a PNG with generation data to see which fields are available.

[![Load Image with numbered notes for Outputs, Select a picture, Metadata, Choose fields, Check the source](../images/controls/load-image.webp)](../images/controls/load-image.webp)

<details>
<summary>Read the numbered notes for Load Image</summary>

1. **Outputs**　Use image for the picture, mask for a masked edit and pipe to pass generation information along.
2. **Select a picture**　Pick an input file here or drop one directly onto the preview.
3. **Metadata**　Enable Metadata to inspect the generation settings stored with the picture.
4. **Choose fields**　Select the available sampler, prompt or seed fields to reuse. Missing fields are marked unavailable.
5. **Check the source**　Verify the picture and dimensions before feeding the image to a model. This print is 768 × 512.

</details>

## Text Image with FX

Connect a background to `background_image`. The first node writes **NORTH PIER**. A second copy uses the first result as its background and adds the departure time.

[![Text Image with FX with numbered notes for Picture and mask, Effects, Text, Type settings, Glow](../images/controls/text-image-with-fx.webp)](../images/controls/text-image-with-fx.webp)

<details>
<summary>Read the numbered notes for Text Image with FX</summary>

1. **Picture and mask**　Use the image output for the next layer. The mask lets you work on the lettering separately.
2. **Effects**　Enable Glow for the blue halo. Stroke adds an outline and Shadow casts a shadow behind the letters.
3. **Text**　Change NORTH PIER and run again. A connected text_input lets the same design display different titles.
4. **Type settings**　Adjust font size, scale and opacity. Check that the longest title still fits the frame.
5. **Glow**　Expand the active effect to tune its spread. Compare the edges at full size.

</details>

## Image with FX

Connect a picture to `background_image` and a smaller graphic to `input_image`. Use the optional mask to control which part of the graphic shows.

[![Image with FX with numbered notes for Layer order, Effects, Scale and opacity, Placement](../images/controls/image-with-fx.webp)](../images/controls/image-with-fx.webp)

<details>
<summary>Read the numbered notes for Image with FX</summary>

1. **Layer order**　The foreground sits over the background. The image output carries the combined result.
2. **Effects**　Enable Glow or Shadow to separate the graphic from a busy background.
3. **Scale and opacity**　At 100% the source fits inside the background. Lower Scale to make a smaller overlay.
4. **Placement**　Choose an anchor first. Use the offsets to leave a margin at the edges.

</details>

## Image Resize

In the sign example a 768 × 384 image becomes 512 × 256. Set **Longest** to 512 and keep the original proportions. Check the returned width and height after rounding.

[![Image Resize with numbered notes for Scale to, Target, Fit and method, Alignment](../images/controls/image-resize.webp)](../images/controls/image-resize.webp)

<details>
<summary>Read the numbered notes for Image Resize</summary>

1. **Scale to**　Choose the dimension that should drive the resize. Longest works for both wide and tall frames.
2. **Target**　Set the long edge in pixels. Original keeps the source aspect ratio.
3. **Fit and method**　Keep ratio preserves proportions and can give a smaller result than the target. Lanczos is used here.
4. **Alignment**　Use Divisible by to round the output to a multiple your next model accepts.

</details>

## Image Filter Adjustments Advanced

Compare the original and the adjusted version in **Image Comparer**. Start with a neutral image, move one slider and inspect highlights and shadow detail before combining effects.

[![Image Filter Adjustments Advanced with numbered notes for Processing options, Color and light, Fine adjustments, LUT and solarize](../images/controls/image-filter-adjustments-advanced.webp)](../images/controls/image-filter-adjustments-advanced.webp)

<details>
<summary>Read the numbered notes for Image Filter Adjustments Advanced</summary>

1. **Processing options**　Enable only the passes you plan to use. For Color match, supply a reference on image_ref.
2. **Color and light**　Open this section for the basic corrections. Its summary shows Neutral before any changes.
3. **Fine adjustments**　Change contrast or saturation in small steps and check how the picture compares to the original.
4. **LUT and solarize**　Apply a look after the basic corrections. Leave this section off for a clean comparison.

</details>

## Image Comparer

Wire the original to `image_a` and the edited image to `image_b`. In [image.json](../../workflows/image.json), look for the small amber lettering on the finished side.

[![Image Comparer with numbered notes for Two inputs, Display and output, Compare an edge, Dimensions](../images/controls/image-comparer.webp)](../images/controls/image-comparer.webp)

<details>
<summary>Read the numbered notes for Image Comparer</summary>

1. **Two inputs**　Follow the two incoming wires to check which version is A and which is B.
2. **Display and output**　Slide or Click changes how you compare. A or B chooses which image goes downstream.
3. **Compare an edge**　Move the divider across a letter to see changes in size and glow.
4. **Dimensions**　Read both sizes at the bottom. Here the second version is smaller than the first.

</details>

## Image Selector

Insert the selector between the lettering node and Creator Inputs in a copy of [timeline.json](../../workflows/timeline.json). Pick two pictures and inspect the resulting image order.

[![Image Selector with numbered notes for Paired outputs, Manual review, Choose thumbnails, Confirm](../images/controls/image-selector.webp)](../images/controls/image-selector.webp)

<details>
<summary>Read the numbered notes for Image Selector</summary>

1. **Paired outputs**　Use images for the selection. Send indices to IO Slice & Dice to select matching records.
2. **Manual review**　Turn Auto confirm off when you want to decide which images go through during the queue.
3. **Choose thumbnails**　Click a thumbnail to change the selection. The numbered markers show the selected order.
4. **Confirm**　Check the count, then confirm to release the selected pictures to the rest of the graph.

</details>

## IO Slice & Dice

Connect **Image Selector → indices** here and supply the full original image list. Include a matching list of filenames and prompts so the chosen pictures stay paired with the right text. [See the batch rules](../Workflows.md#select-a-batch).

[![IO Slice & Dice with numbered notes for Indices, Source images, Matching text, Filenames](../images/controls/io-slice-dice.webp)](../images/controls/io-slice-dice.webp)

<details>
<summary>Read the numbered notes for IO Slice &amp; Dice</summary>

1. **Indices**　Index 0 selects the first picture. Supply several indices to keep a subset in a specific order.
2. **Source images**　Provide the original batch or list of batches. Keep batches separate when they have different lengths.
3. **Matching text**　Use one prompt per image, one per source batch or a single shared prompt.
4. **Filenames**　The same indices choose the matching names. Check this output before saving captions.

</details>

## Tile Split

Process the tiles in sequence. Send every result and the original `tile_pipe` to **Tile Assembly**. If the results are latents, use **Tile Decode & Assembly**.

[![Tile Split with numbered notes for Keep the layout, Grid, Overlap and alignment](../images/controls/tile-split.webp)](../images/controls/tile-split.webp)

<details>
<summary>Read the numbered notes for Tile Split</summary>

1. **Keep the layout**　The images output contains the tiles. Keep tile_pipe for assembly.
2. **Grid**　Two columns and three rows split this image into six pieces. Keep all six in order.
3. **Overlap and alignment**　Leave room at tile edges for blending. With a VAE connected, alignment 0 uses its spatial ratio.

</details>

[↑ Images, layers and selections](#images-layers-and-selections)　·　[All node previews](../Visual_Tour.md)　·　[Next · Folders, sizes and output →](Files.md)
