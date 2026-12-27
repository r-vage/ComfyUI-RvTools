# Folders, sizes and output

[All node previews](../Visual_Tour.md)　/　[Node catalog](../Nodes.md)　/　[Build the sign](../tours/Images.md)

Smart Folder collects output options in a pipe. Use **Pipe Out Smart Folder** when a node needs an individual value such as width or FPS. To set dimensions alone, use [Resolution Pipe](#resolution-pipe).

[Load Files From Folder](#load-files-from-folder) · [Smart Folder](#smart-folder) · [Smart Folder in Video mode](#smart-folder-in-video-mode) · [Resolution Pipe](#resolution-pipe) · [Save Images](#save-images) · [Save Prompt](#save-prompt)

## Load Files From Folder

Start with two pictures in a folder and inspect the `files` output alongside the thumbnails. Confirm the sort order before selecting a range.

[![Load Files From Folder with numbered notes for Selection, Options, Files and folders, Index and after run, Sorting](../images/controls/load-files-from-folder.webp)](../images/controls/load-files-from-folder.webp)

<details>
<summary>Read the numbered notes for Load Files From Folder</summary>

1. **Selection**　Use Single to inspect one item, Range for a group or Step to move through a sequence.
2. **Options**　Include subfolders when needed. Turn on Metadata to read generation information.
3. **Files and folders**　Enter one image, video or folder path per line. Start with a short list while checking your setup.
4. **Index and after run**　The index picks the starting item. Fixed keeps it there when you queue again.
5. **Sorting**　Choose the order before setting the index. This example sorts by name in ascending order.

</details>

## Smart Folder

Select **Image** and connect `pipe` to **Save Images → pipe_opt**. Pin **Output folder** to keep it open while adjusting size. Switch to [Video](#smart-folder-in-video-mode) for timing controls.

[![Smart Folder with numbered notes for Include, Root folder, Date and time, Image size, Seed](../images/controls/smart-folder.webp)](../images/controls/smart-folder.webp)

<details>
<summary>Read the numbered notes for Smart Folder</summary>

1. **Include**　Turn on the fields to share. Here Date/time, Size and Seed are active.
2. **Root folder**　Choose the location under ComfyUI output. This example starts in images.
3. **Date and time**　Choose the date pattern and where to add it. Postfix adds it after the root.
4. **Image size**　Set the aspect and resolution together. The summary shows the dimensions after alignment.
5. **Seed**　Expand this section to choose the seed carried in the same pipe.

</details>

## Smart Folder in Video mode

For portrait video, select **9:16**, **720p** and **32**. This produces 736 × 1280. Leave Creator's size controls on **Inherit** to use the incoming dimensions. [Compare the preset families](../Workflows.md#choose-a-video-size).

[![Smart Folder in Video mode with numbered notes for Video mode, Include, Resolved size, Divisible by, Context and loop](../images/controls/smart-folder-in-video-mode.webp)](../images/controls/smart-folder-in-video-mode.webp)

<details>
<summary>Read the numbered notes for Smart Folder in Video mode</summary>

1. **Video mode**　Switch to Video for timing and context controls. The image size has its own saved selection.
2. **Include**　Enable Size to show Video size. Context shares the model window and overlap.
3. **Resolved size**　Read the actual width and height here. Video presets use a pixel budget, so the short edge can differ from 720.
4. **Divisible by**　Set 32 to match Creator alignment. Check the size summary after adjusting this value.
5. **Context and loop**　Open the section to inspect the frame window used for each pass.

</details>

## Resolution Pipe

Use this standalone node to share a canvas size without setting a folder. The **Video MP** presets count 1024 × 1024 pixels per unit. **Megapixels** uses 1,000,000 pixels per unit. [Open the preset menu example](../images/sizes.webp).

[![Resolution Pipe with numbered notes for Batch size, Aspect and resolution, Divisible by, Final dimensions](../images/controls/resolution-pipe.webp)](../images/controls/resolution-pipe.webp)

<details>
<summary>Read the numbered notes for Resolution Pipe</summary>

1. **Batch size**　Enable this option when you also want the pipe to carry a batch count.
2. **Aspect and resolution**　Choose a shape and a pixel budget. This example combines portrait 2:3 with 1 MP.
3. **Divisible by**　Set the multiple required by the receiving model. Here the width and height use multiples of 16.
4. **Final dimensions**　Use the reported result when checking the next node. Rounding gives 816 × 1232 here.

</details>

## Save Images

Connect the chosen picture to `images` and the naming pipe to `pipe_opt`. Supplied output paths and filename prefixes take priority. Send the resulting `files` list to **Save Prompt** to save matching text.

[![Save Images with numbered notes for Saved files, Save and Preview, Filename, Format, Metadata](../images/controls/save-images.webp)](../images/controls/save-images.webp)

<details>
<summary>Read the numbered notes for Save Images</summary>

1. **Saved files**　Use files for the paths written to disk. The images output keeps the pictures available for the next operation.
2. **Save and Preview**　Choose whether to write the files and whether to show the pictures in the node.
3. **Filename**　Set the prefix, separator and counter length. Four digits produce a counter such as 0001.
4. **Format**　Choose PNG here to keep generation data supplied through pipe_opt.
5. **Metadata**　Choose whether to embed the workflow or write a separate JSON file. Check both before sharing prompts.

</details>

## Save Prompt

For a caption beside each picture, connect **Save Images → files** to `filename_opt` and provide one text per image. Keep the two lists in the same order.

[![Save Prompt with numbered notes for Match the source, Source folder, Name the caption, Format](../images/controls/save-prompt.webp)](../images/controls/save-prompt.webp)

<details>
<summary>Read the numbered notes for Save Prompt</summary>

1. **Match the source**　Use filename_opt to associate each string with a saved image.
2. **Source folder**　Enable this to keep captions alongside their source pictures. Check the destination before saving.
3. **Name the caption**　Use the source filename in the prefix to make pairs easy to find. Pipe naming fields have priority.
4. **Format**　Open Format to check the file type and how an existing file is handled.

</details>

[↑ Folders, sizes and output](#folders-sizes-and-output)　·　[All node previews](../Visual_Tour.md)　·　[Next · Character Studio →](CharacterStudio.md)
