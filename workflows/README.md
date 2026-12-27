# Nine examples and a migration tool

[Home](../README.md)　/　[Setup](../Readme/Installation.md)　/　[Visual tours](../Readme/Visual_Tour.md)　/　[Node catalog](../Readme/Nodes.md)

**Updating existing workflows?** Open [migrate.json](migrate.json) for the standalone Workflow Migrator. Scan the saved JSON before opening an older graph. Check the [replacement wiring for Load Video and Load Image Timeline](../Readme/Visual_Tour.md#media-loaders). For **Ready** files, download a converted copy or use **Back up & update**. [Read the migration guide](../Readme/Workflows.md#converting-older-workflows).

## Nine workflows to run

Choose a JSON example below and drag it onto the ComfyUI canvas. On GitHub, open the file and use **Download raw file** first. Press **Run** once with the switches as saved. The blue notes on the canvas explain the next change to try.

All nine examples start without model inference, an account or media files. **04 and 09 need ComfyUI-KJNodes** for Set and Get. The others use only RvTools and built-in ComfyUI nodes. All previews are temporary. Connect **Save Images** to the final image when you want a file in your output folder.

| File | First result | Try next |
|---|---|---|
| 01 · [seed.json](seed.json) | **2085** and a yellow ferry in morning mist | [Choose a variation](../Readme/tours/Prompts.md#keep-a-variation) |
| 02 · [text.json](text.json) | Three scene prompts with the same print style | [Edit just one](../Readme/tours/Prompts.md#review-a-list) |
| 03 · [image.json](image.json) | Compare a glowing sign with its smaller, lettered version | [Change the design](../Readme/tours/Images.md#make-the-sign) |
| 04 · [wireless.json](wireless.json) | A blue **07** sign with a ferry label | [Switch layers with KJNodes](../Readme/tours/Routing.md#try-the-switches) |
| 05 · [generate.json](generate.json) | An image of the written prompt | [Render it with SDXL](../Readme/tours/Models.md#render-the-poster) |
| 06 · [smart-lm.json](smart-lm.json) | A plain **NORTH PIER** sign | [Transcribe it](../Readme/tours/Vision.md#read-the-sign) |
| 07 · [smart-detection.json](smart-detection.json) | Two views of the same sign | [Mark its lettering](../Readme/tours/Vision.md#locate-the-words) |
| 08 · [timeline.json](timeline.json) | Four shots, three cards and a six-second MP4 in Creator | [Change the cut](../Readme/tours/Timeline.md#play-the-first-cut) |
| 09 · [studio.json](studio.json) | The test sign in group 08 and a lighthouse prompt in group 04 | [Combine four optional paths with KJNodes](../Readme/tours/Routing.md#run-the-studio) |

**Looking for Character Studio?** Example 09 demonstrates routing with four switches. To make a photo series, start with the [three Character Studio nodes](../Readme/panels/CharacterStudio.md#connect-the-three-nodes) and follow [Park walk](../Readme/tours/CharacterStudio.md).

**Try a cut in example 08.** Open **Shots → Editor**. At frame 48 the player shows DEPARTURE. Click **Pin edit**, then **Next shot**. The player moves to OPEN SEA while the prompt stays on shot 2. [See the controls](../Readme/panels/Timeline.md#preview-and-shot-editor).

## Turn on a model

| File | Before you queue again | Result |
|---|---|---|
| [05](generate.json) | In **Smart Model Loader**, choose an SDXL checkpoint with baked CLIP and VAE. Enable **KSampler Pipe** on Fast Mode Toggle. | The sampler and final preview show the picture. The prompt card returns when the sampler is muted. |
| [06](smart-lm.json) | Enable **Smart LM Output** on the right. | **Show Any** displays the transcription. |
| [07](smart-detection.json) | Enable **IO Smart Detection** on the right. | The right preview shows a rectangle around the text. |
| [09](studio.json) | Use **Upload**, **Caption**, **Render** and **Find** in group 01. Pick a checkpoint before enabling Render. | The active prompt appears in group 04 and the chosen image in group 08. |

**Caption, OCR and detection** use the same Florence-2-large-ft model. First use can download weights. The default location is `models/LLM/Florence-2-large-ft/`. **Render** uses a local checkpoint under `models/checkpoints/`. These examples ship without model files or a hard-coded local checkpoint. The sampler starts with settings for SDXL Lightning. For standard SDXL, try 24 steps and CFG 6.

## Bring a picture

[![A coastal print to try with Load Image](../Readme/images/lighthouse.webp)](../Readme/images/lighthouse.webp)

Save [the lighthouse print](../Readme/images/lighthouse.webp) or choose a picture of your own. In **06** or **07**, enable **Load Image** on the left and drop the file into that node. Confirm the thumbnail before queueing. Switch it off to return to the sign.

- In **06**, change **OCR** to **Detailed Description** to get a caption.
- In **07**, choose **Caption to Phrase Grounding** and type `lighthouse` into **Prompt / classes**.
- In **09**, enable **Upload**, choose the picture in group 02 and enable **Find**. Leave **Render** off to inspect the original.

## When a result looks wrong

- **An empty text box in 06** is expected until you enable Smart LM Output. A preview of the source confirms which image will be sent.
- **Two identical pictures in 07** mean detection is off or no region matched. Use the plain sign, **OCR With Region** and rectangular box conversion for a quick check.
- **A missing Set or Get** means KJNodes is unavailable. Restart ComfyUI after enabling it, or use one of the seven independent examples.
- **A paused timeline** is ready to review. Press **Play** below the player. **Build preview** queues through Creator. In a longer workflow, **Continue** sends the edit downstream once.
- **An old graph or stale controls** can persist in an open tab. Restart ComfyUI, refresh the page and reopen the JSON from this installation.

[Installation help](../Readme/Installation.md#troubleshooting) · [How to wire other graphs](../Readme/Workflows.md)
