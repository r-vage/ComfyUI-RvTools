# Footage, cuts and export

[All node previews](../Visual_Tour.md)　/　[Node catalog](../Nodes.md)　/　[Work with media](../tours/Media.md)

Bring a short video of your own. For a first check, keep the same frame rate from import to export and play the joined preview before running analysis.

[Load Video (Pipe)](#load-video) · [Load Image Timeline (Pipe)](#load-image-timeline) · [Scene Detector](#scene-detector) · [Scene Analysis Plan](#scene-analysis-plan) · [Video Frame Consistency](#video-frame-consistency) · [Upscale Video](#upscale-video) · [Save Video with Generation Data](#save-video-with-generation-data)

For a saved workflow with either retired loader, [scan the JSON with Workflow Migrator](../Workflows.md#what-gets-converted) before opening it. For a new graph, the editor goes between two `pipe` links as shown below. Both **Inputs** and **Outputs** are in **RvTools → Pipe**.

In both loaders, the filmstrip and **Blend** tab show the complete source at its original aspect ratio. Portraits and squares use the full slot height, with the filename and inclusion controls alongside. Changing the output crop keeps those thumbnails intact.

| [Load Video · Blend](#load-video-pipe) | [Load Image Timeline · Blend](#load-image-timeline-pipe) |
|:---|:---|
| [![A wide ferry clip precedes a portrait lighthouse clip. Both source frames fit in the two previews.](../images/playlist.webp)](../images/playlist.webp) | [![A portrait ferry still and a wide lighthouse still in Blend. The main player shows the uncropped portrait.](../images/controls/load-image-timeline-blend.webp)](../images/controls/load-image-timeline-blend.webp) |
| Use **Build joined preview** to check the output fit, timing and sound. | Switch from **Source** to **Crop guide** or **Output** to check the selected frame. **Review output** shows the included stills in order. |

## Load Video

**Load Video Inputs → Load Video (Pipe) → Load Video Outputs**

[![The video chain with arrows marking linked width, the collapsed editor and the video output](../images/controls/load-video-wiring.webp)](../images/controls/load-video-wiring.webp)

<details>
<summary>Read the numbered notes for video wiring</summary>

1. **Link settings if needed**　Use **Load Video Inputs** for linked width, height, fixed FPS or a reference range. Skip this node for local settings.
2. **Trim and arrange clips**　Open **Load Video (Pipe)** under **RvTools → Video**. Set a start frame and check the joined preview before running.
3. **Use the joined video**　Connect **Load Video Outputs → video** to **Preview Video** or **Scene Detector**. You can also read generation data, duration in seconds and the report.

</details>

### Load Video (Pipe)

[![Portrait clip 02 starts at frame 12 and plays for 72 frames. Clip 03 is a layer attached to 02. The playlist also shows wide clips and a square clip.](../images/controls/load-video.webp)](../images/controls/load-video.webp)

The lighthouse clip is **304 × 540**. The space beside it belongs to the **Source** player. Check **Joined** to see how the output settings frame it alongside the wide opening clip.

1. Drop videos on the editor or click **+ Video**, then **Choose media**. The blue outline selects a slot to edit. A green check includes it in the result. Drag thumbnails to reorder.
2. Scrub or step through **Source**, then click **Set start here**. A **Load cap** of zero keeps the rest of the clip. **Preview trim** checks the selected clip with its attached overlays. The source frame counter is approximate for variable frame rates.
3. Choose **Sequence** for clips that contribute time and sound. **Overlay** attaches a layer to a sequence clip. Moving the layer keeps that assignment.
4. **Blend** targets the next included sequence clip. **Output** controls size, fit, style and timing. Source timing keeps the original frame durations. Fixed FPS resamples the sequence.
5. Choose one clip in **Metadata** if you want its generation settings. **Build joined preview** checks the playlist without queuing the workflow. A connected reference range applies when the workflow runs.

## Load Image Timeline

**Load Image Timeline Inputs → Load Image Timeline (Pipe) → Load Image Timeline Outputs**

[![The stills chain with arrows marking linked width, the collapsed editor and the timeline pipe](../images/controls/load-image-timeline-wiring.webp)](../images/controls/load-image-timeline-wiring.webp)

<details>
<summary>Read the numbered notes for image timeline wiring</summary>

1. **Set the canvas size**　Use **Load Image Timeline Inputs** to share dimensions or pass in an existing timeline pipe. Skip this node to set the size locally.
2. **Frame each still**　Open **Load Image Timeline (Pipe)** under **RvTools → Video → Timeline**. Adjust the crops and check the images to include.
3. **Choose an output**　On **Load Image Timeline Outputs**, use `images` for a fitted batch or `pipe` for originals and per-image settings. The report gives the image count and canvas size.

</details>

### Load Image Timeline (Pipe)

[![Five stills in their original proportions. A square crop guide frames the left side of image 02 and image 04 is excluded.](../images/load-image-timeline.webp)](../images/load-image-timeline.webp)

In the example, the thumbnail for **02** still shows the lighthouse and the sun. The square **Crop guide** keeps the lighthouse and leaves the sun outside the output. Use **Pad** to retain the whole source inside the square.

1. Drop stills on the filmstrip to append them. Drop a still on the preview to replace the current one. Use the blue selection to edit and the green checks to choose the output.
2. Set **Canvas** locally or supply width and height through **Inputs**. With both values at zero, the first included image sets the dimensions. **Resolve inputs** runs the loader and its dependencies. **Update previews** refreshes unconnected images locally.
3. Choose **Crop** and drag the guide or select one of nine anchors. Switch between **Source** and **Output** to compare framing. **Review output** shows the included stills in order.
4. Under **Blend**, set the transition into the next included still. Under **Metadata**, choose one source and the prompt, sampler and seed fields to keep.
5. Send the **Outputs** node’s `pipe` through **IO Image Timeline** to add a soundtrack and keep the original images, framing and transitions for [Image Timeline Video](Timeline.md#image-timeline-video). Leave `images` disconnected to save RAM. Connecting it creates one fitted batch at the canvas size.

Both editors keep the same controls open when you **Expand** or return. Arrow keys move the selection. Hold **Alt** and press an arrow to reorder.

## Scene Detector

Connect **Load Video Outputs → video** here and send `scene_plan` to **Scene Analysis Plan**. In Creator, change **Cuts/s** and click **Detect scenes** once. That action refreshes the timeline automatically.

[![Scene Detector with numbered notes for Detection size, Threshold, Minimum spacing, Manual cuts](../images/controls/scene-detector.webp)](../images/controls/scene-detector.webp)

<details>
<summary>Read the numbered notes for Scene Detector</summary>

1. **Detection size**　Start with a 128-pixel long edge for analysis. Increase it if subtle changes disappear.
2. **Threshold**　Lower values admit weaker changes. Raise the threshold if ordinary motion produces too many cuts.
3. **Minimum spacing**　Set the minimum scene length in source frames. At 30 fps, 30 frames is about a second.
4. **Manual cuts**　When you supply cut times, enable Include detected cuts to keep automatic cuts alongside them.

</details>

## Scene Analysis Plan

Use **Scene Frame Sampler** with job index `0` to inspect the first window. If this planner already samples frames, keep Smart LM’s **Every Nth frame** at 1 to avoid skipping them twice. [Follow the analysis sequence](../Workflows.md#video-and-scene-analysis).

[![Scene Analysis Plan with numbered notes for Sampling mode, Window size, Max cuts per second, Clip boundaries, Image assignment](../images/controls/scene-analysis-plan.webp)](../images/controls/scene-analysis-plan.webp)

<details>
<summary>Read the numbered notes for Scene Analysis Plan</summary>

1. **Sampling mode**　Uniform spreads the chosen samples across each scene. Every nth instead selects frames at a fixed interval.
2. **Window size**　Max frames caps one model request. Longer selections can span several windows with shared frames.
3. **Max cuts per second**　−1 keeps all detected cuts. Set 2 to keep at most the first two detections each second. Manual cuts remain.
4. **Clip boundaries**　Keep this on to restore playlist joins even when the cut limit would otherwise remove them.
5. **Image assignment**　Per source clip keeps the same reference for scenes that start in the same source clip.

</details>

## Video Frame Consistency

Start with a short batch of frames and inspect the same region near the beginning and end. Keep a copy of the input so you can compare colors after correction.

[![Video Frame Consistency with numbered notes for Include, Reference, Section colour, Histogram](../images/controls/video-frame-consistency.webp)](../images/controls/video-frame-consistency.webp)

<details>
<summary>Read the numbered notes for Video Frame Consistency</summary>

1. **Include**　Start with one correction at a time. Try Luminance when brightness drifts through a shot.
2. **Reference**　Pick a stable frame in the sequence. Frame 0 is the first frame. You can also supply a reference image.
3. **Section colour**　Open this section to inspect the frame window used for local color correction.
4. **Histogram**　Adjust how strongly the frame distribution follows the reference. Check for changes to skin tones and shadows.

</details>

## Upscale Video

Connect the video and choose an installed upscale model. The empty model menu here shows what you will see before one is installed. Try a short clip and inspect `report` before a long run.

[![Upscale Video with numbered notes for Video output, Model, Output size, Processing](../images/controls/upscale-video.webp)](../images/controls/upscale-video.webp)

<details>
<summary>Read the numbered notes for Upscale Video</summary>

1. **Video output**　Send the result to Preview Video to check size and motion together. The second socket carries the report.
2. **Model**　Choose a compatible upscaler from the local list. An empty list needs a model before processing.
3. **Output size**　Use the model size or choose another target. Check the resulting width and height in the report.
4. **Processing**　For a PyTorch model, reduce the tile size to lower inference memory. Check tile edges after the change.

</details>

## Save Video with Generation Data

For a VIDEO input, the node preserves timing and the original soundtrack by default. To replace the sound, connect `audio` and enable **Audio input**. For image frames, check the FPS from the pipe.

[![Save Video with Generation Data with numbered notes for Preview and trim, Output, Encoding, Trim mode, Metadata](../images/controls/save-video-with-generation-data.webp)](../images/controls/save-video-with-generation-data.webp)

<details>
<summary>Read the numbered notes for Save Video with Generation Data</summary>

1. **Preview and trim**　Preview shows the result in the node. Enable Trim to expose the duration options below.
2. **Output**　Set a folder and filename prefix. A path or prefix supplied through the pipe takes priority.
3. **Encoding**　For image frames, check FPS before export. CRF controls compression quality and Preset controls encoder effort.
4. **Trim mode**　Video to audio trims the video against the recording. Check the last word or cut before sharing.
5. **Metadata**　Review embedded workflow and generation data separately. Removing prompt fields can leave text in an embedded graph.

</details>

[↑ Footage, cuts and export](#footage-cuts-and-export)　·　[All node previews](../Visual_Tour.md)　·　[Next · Conditioning and clip assembly →](Guidance.md)
