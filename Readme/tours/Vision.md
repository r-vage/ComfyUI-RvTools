# 05　Read the sign and find the lighthouse

[← Models](Models.md)　/　[All walkthroughs](README.md)　/　[Next · Timeline Creator →](Timeline.md)

**Node previews**　[Vision and masks](../panels/Vision.md)

Start with the included sign. Both examples preview the source on the first run. The left switch selects **Load Image**. The right switch enables the model result. Florence-2-large-ft can download on first use and both examples can reuse the same local files.

## Read the sign

1. Open [smart-lm.json](../../workflows/smart-lm.json). Leave **Load Image** muted. Run and check the source preview for **NORTH PIER**.
2. Enable **Smart LM Output** on the right. Run again. **Show Any** should display `NORTH PIER`.
3. Edit the lettering in **Text Image with FX** and run to read a different sign.

![The muted upload holds a lighthouse, while the connected source preview and OCR result both say NORTH PIER](../images/reading.webp)

The source preview is the image actually sent to **Smart LM Prompt Pipe**. A muted Load Image node can still show its previous thumbnail.

| [Smart LM Loader](../images/lm.webp) | Try a caption |
|:---|:---|
| ![Smart LM Loader set to Florence OCR with image handling, task and generation settings](../images/lm.webp) | **1.** Save [the lighthouse print](../images/lighthouse.webp) and turn on **Load Image**. Drop the file into the node.<br><br>**2.** Open **Tasks** and replace **OCR** with **Detailed Description**. Leave **Smart LM Output** active.<br><br>**3.** Run. The answer should mention features such as the lighthouse, water and rocks. Wording varies by model.<br><br>For a batch, leave **Together** off to get separate descriptions. Check **Generation** for the token budget. |

## Locate the words

Open [smart-detection.json](../../workflows/smart-detection.json). First queue with both switches off to see the same sign twice. Enable **IO Smart Detection** and queue again. The right preview should outline the lettering.

| [Smart Detection (Pipe)](../images/detection.webp) | Expected result |
|:---|:---|
| ![Florence OCR With Region detection task, preview and region controls](../images/detection.webp) | ![Red OCR rectangle enclosing the words NORTH PIER](../images/region.webp)<br>Use **OCR With Region** and keep box conversion enabled. Florence supplies four corners per region. The example converts them to rectangles for the box preview. |

The **Smart Detection Prompt Pipe** carries the source. **Smart Detection (Pipe)** locates regions. **IO Smart Detection** exposes the preview, masks, SEGS and detection data. A second **Any Multi-Switch** lets the original picture pass when the results branch is muted.

## Point to an object

| Input | Grounded phrase |
|:---|:---|
| [![Lighthouse, rocks and a small boat in the original illustration](../images/lighthouse.webp)](../images/lighthouse.webp) | [![Detection preview with a rectangle around the lighthouse](../images/lighthouse-box.webp)](../images/lighthouse-box.webp) |

Turn on **Load Image**, choose the print and keep detection active. Change the task to **Caption to Phrase Grounding**. Enter `lighthouse` in **Prompt / classes** and run. For your own photograph, name a visible object. Check the left preview before adjusting the query. The [studio](Routing.md#run-the-studio) already has this task set up.

## Edit a writing task

![Task picker with Photo Series open and the Picture writing stage expanded](../images/tasks.webp)

In **Smart LM Loader → Tasks**, choose **Edit** beside a task. This panel shows **Photo Series** with a planned outline. Expand **Picture writing** to change a single stage. For an experiment, give the task a new name, choose **Save as new** and select that copy. Saving in place affects every use of the task. Select a model that supports the new task before queueing.

[Prompt stages, placeholders and result review](../Workflows.md#editing-smart-lm-tasks)

## Work on the selected region

| Detailer (Advanced) | Before sampling |
|:---|:---|
| ![Detailer with mask options, detection preview, sampling and tiling sections](../images/detailer.webp) | Connect the unmarked picture to `image`. Send `segs` from **IO Smart Detection** to **IO Detailer** alongside your model, VAE and conditioning. Connect its `pipe` to Detailer. Inspect the selected area with the preview controls, then set the crop and sampling options. Check the result against the source in **Image Comparer**.<br><br>[Check the detector and pipe sockets](../Nodes.md#image--masks--segs) before connecting a different detector. |

[Next · Play the first cut →](Timeline.md)
