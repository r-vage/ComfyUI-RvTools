# Smart LM, detection and masks

[All node previews](../Visual_Tour.md)　/　[Node catalog](../Nodes.md)　/　[Read and locate text](../tours/Vision.md)

Use [smart-lm.json](../../workflows/smart-lm.json) for words and [smart-detection.json](../../workflows/smart-detection.json) for locations. Both examples show the sign first. Enable the output branch to run inference.

In Smart LM Loader or Smart Detection, expand **Model** and click **Registry…** to [manage model entries, local files and Docker images](Registry.md) in **RvTools Manager (Beta)**.

[Smart LM Loader](#smart-lm-loader) · [Smart LM task editor](#smart-lm-task-editor) · [Smart Detection (Pipe)](#smart-detection-pipe) · [Detection to Bboxes](#detection-to-bboxes) · [BiRefNet Background Removal](#birefnet-background-removal) · [Detailer (Advanced)](#detailer-advanced)

## Smart LM Loader

Connect **Smart LM Prompt Pipe** to `pipe_opt` and send the returned pipe to **Smart LM Output**. In the example, OCR reads `NORTH PIER`. For a caption try **Detailed Description**.

[![Smart LM Loader with numbered notes for Memory, Model, Tasks, Together, Prompt, Generation](../images/controls/smart-lm-loader.webp)](../images/controls/smart-lm-loader.webp)

<details>
<summary>Read the numbered notes for Smart LM Loader</summary>

1. **Memory**　Keep loaded can save time on repeated requests. Check available memory before loading another model.
2. **Model**　Pick an installed or downloadable model that supports your task. This sign uses Florence-2-large-ft.
3. **Tasks**　Choose OCR to read text. Open the list to switch tasks or edit a writing task.
4. **Together**　Leave it off for separate results from a batch. Use Together for a shared request with a compatible model.
5. **Prompt**　Enter a request when the task accepts one. This OCR example only needs the source image.
6. **Generation**　Context limits how much the model can take in. Max tokens limits how much it can write back.

</details>

## Smart LM task editor

Open **Tasks** and click **Edit** beside a task. This is the Photo Series task. Change its name, choose **Save as new** and select the copy to try alternate instructions. [See how the placeholders work](../Workflows.md#editing-smart-lm-tasks).

[![Smart LM task editor with numbered notes for Find a task, Edit one stage, Preserve placeholders](../images/controls/smart-lm-task-editor.webp)](../images/controls/smart-lm-task-editor.webp)

<details>
<summary>Read the numbered notes for Smart LM task editor</summary>

1. **Find a task**　Search or filter the list. Edit opens the instructions for that entry.
2. **Edit one stage**　Expand Picture writing to change how the model writes each picture in the series.
3. **Preserve placeholders**　Keep the fields you need. The writer fills in the source and the assigned moment for each picture.

</details>

## Smart Detection (Pipe)

Use **Smart Detection Prompt Pipe** for the source and **IO Smart Detection** to retrieve the marked preview, masks, SEGS and detection data. [See an actual OCR box](../images/region.webp).

[![Smart Detection (Pipe) with numbered notes for Preview boxes, Model, Task, Prompt or classes, Region selection, Adjustments](../images/controls/smart-detection-pipe.webp)](../images/controls/smart-detection-pipe.webp)

<details>
<summary>Read the numbered notes for Smart Detection (Pipe)</summary>

1. **Preview boxes**　Show the detected regions on a copy of the input. Keep the original picture for later edits.
2. **Model**　Florence-2-large-ft supports the text and phrase examples. Check the task list after changing models.
3. **Task**　OCR With Region finds lettering and its position. Convert the returned corners to boxes for the rectangle preview.
4. **Prompt or classes**　Switch to Caption to Phrase Grounding and enter lighthouse to find the tower in the sample print.
5. **Region selection**　Inspect all matches first. Narrow the selection when you want to pass only part of the picture downstream.
6. **Adjustments**　Open this section to adjust the area around a detection before handing it to the next node.

</details>

## Detection to Bboxes

Wire the source image and compatible detection data to `data_opt`. If you have only a marked image, use **From image** and match its box color.

[![Detection to Bboxes with numbered notes for Outputs, Combine, Edges](../images/controls/detection-to-bboxes.webp)](../images/controls/detection-to-bboxes.webp)

<details>
<summary>Read the numbered notes for Detection to Bboxes</summary>

1. **Outputs**　Send mask to an image operation or use bboxes when the next step needs coordinates.
2. **Combine**　Turn this on to merge selected masks. Invert swaps the selected area with the background.
3. **Edges**　Grow extends the mask boundary. Blur softens the transition. Start at zero to see the original outline.

</details>

## BiRefNet Background Removal

Compare the separated subject with the source in **Image Comparer**. Inspect the mask before feeding the result into motion analysis. The model requires its own weights.

[![BiRefNet Background Removal with numbered notes for Two results, Fill background, Mask edge, Video batches](../images/controls/birefnet-background-removal.webp)](../images/controls/birefnet-background-removal.webp)

<details>
<summary>Read the numbered notes for BiRefNet Background Removal</summary>

1. **Two results**　Use the processed picture or video for a new background. Keep the mask for compositing.
2. **Fill background**　Enable the fill and set a background color below. Black is selected here.
3. **Mask edge**　Inspect fine details at the mask threshold before tuning the two blur settings.
4. **Video batches**　Use Frames per batch to limit the number of frames processed together. Start with one on smaller systems.

</details>

## Detailer (Advanced)

Send the original image to `image`. Pass the detections through **IO Detailer** with the model, VAE and conditioning. Compare a single edited region with the source before applying the same settings to every match.

[![Detailer (Advanced) with numbered notes for Detection, Region selection, Detection preview, Sampler, Mask and blending](../images/controls/detailer-advanced.webp)](../images/controls/detailer-advanced.webp)

<details>
<summary>Read the numbered notes for Detailer (Advanced)</summary>

1. **Detection**　Open YOLO to configure a detector. SEGS or boxes from the pipe take priority. Leave SAM off to keep existing masks.
2. **Region selection**　Inspect the ordering and region count. Limit the first test to one area.
3. **Detection preview**　Check which area the detector selected before spending time on the sampler.
4. **Sampler**　Denoise controls how far the regenerated detail can move away from the original. Try a small change first.
5. **Mask and blending**　Inspect the border at full size. Adjust the mask and feathering if the edit leaves a visible seam.

</details>

[↑ Smart LM, detection and masks](#smart-lm-detection-and-masks)　·　[All node previews](../Visual_Tour.md)　·　[Next · Prompts and review →](Prompts.md)
