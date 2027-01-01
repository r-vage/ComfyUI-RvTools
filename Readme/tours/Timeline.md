# 06　Watch the edit before rendering

[← Smart LM and detection](Vision.md)　/　[All walkthroughs](README.md)　/　[Next · Video and audio →](Media.md)

**Node previews**　[Timeline Creator](../panels/Timeline.md) · [Conditioning](../panels/Guidance.md) · [Saved runs](../panels/Runs.md)

To render parts and compare takes in the same editor, follow [09 · Video Timeline Studio](VideoTimelineStudio.md).

## Play the first cut

Open [timeline.json](../../workflows/timeline.json) and run once. Press **Play** below the player. **Expand** gives you a larger view of the same editor. The first run turns three title cards into a temporary six-second movie. No model is involved. The movie is silent until you add audio.

Open **Shots → Editor** and slide the playhead to two seconds. You should see DEPARTURE beside the prompt “The crew unties the last line.” Check the time under the player and the red playhead on the ruler.

[![Shot 2 of 4 selected at frame 48. The DEPARTURE card appears beside its prompt, with the four shots below.](../images/creator.webp)](../images/creator.webp)

The left side has five tabs. **Project** sets direction, **Sources** assigns media, **Timing** controls cuts and audio, **Shots** holds prompts, and **Render** sets up the model family and parts. Use **Find control** to jump to a setting by name. [See the numbered controls](../panels/Timeline.md#video-timeline-creator-pipe).

| At 24 fps | 0 s | 1.5 s | 3 s | 4.5 s | 6 s |
|---|---|---|---|---|---|
| Frame | 0 | 36 | 72 | 108 | 144 |
| Card | NORTH PIER | DEPARTURE | OPEN SEA | NORTH PIER | End |

The fourth shot returns to the first picture because **Sources → Assignment → Image assignment** uses **Cycle at scene cuts**. For an existing edit, change it to **In order at scene cuts** and click **Assign images**. The last shot now holds **OPEN SEA**. Use **Undo** to compare. [See all five assignment modes](../Workflows.md#assign-images-across-shots).

When you add, move, replace or remove pictures in **Sources → Media**, click **Build timeline** to apply the changes. If you use **Ordered prompts**, build after editing the list and then choose **Shots → Smart LM → Generate prompts**. **Analyze sources** describes the media and skips the list.

[![Sources has Assignment selected. Cycle at scene cuts repeats the first card for the fourth shot.](../images/creator-assignment.webp)](../images/creator-assignment.webp)

## Keep one prompt open

Return to **Shots → Editor**, select shot 2 and turn on **Pin edit**. Click **Next shot**. The player switches to OPEN SEA while the editable prompt stays on DEPARTURE. In the picture, the red playhead has reached frame 84. The blue outline still marks shot 2.

[![The text editor shows Shot 2 / 4 and the player shows Shot 3 / 4. Pinned 2 appears at the lower right of the player.](../images/creator-pin.webp)](../images/creator-pin.webp)

Click **Pinned 2** to follow the playhead again. This is useful when comparing the last action in one shot with the first action in the next. [Inspect both counters](../panels/Timeline.md#preview-and-shot-editor).

## Change a cut

Use **Tracks** to show or hide references and prompts. Select **Fit** to see the entire timeline. [Read the tracks](../panels/Timeline.md#reading-the-tracks).

[![Four shots at 24 fps with the first cut at 1.5 seconds and the playhead at two seconds.](../images/tracks.webp)](../images/tracks.webp)

- Use **Previous shot** and **Next shot** below the player to step between prompts. The player pauses at each shot's first frame. To move the shot itself, use **Edit shot → Move earlier** or **Move later**.
- Select shot 2 and change **Seconds**, or drag a boundary. Click **Build preview** to check the new timing. Add a recording with **+** in the audio row and rebuild to listen against the cuts.
- For a precise adjustment, open **Timing → Cuts**. Select the shot before the cut and use **− 1 frame** or **+ 1 frame**. **Undo** restores the previous timing.

| Control | Effect |
|---|---|
| Play | Play locally, or watch the prepared preview with its soundtrack. |
| Build preview | Queue the inputs through Creator and stop there. |
| Pause for review | Pause a regular queue for each changed edit. Queue again without changing the edit to pass it downstream. |
| Continue | Queue the full workflow once. |
| Calculate parts | Inspect the render plan without starting a sampler. |

This example ends at Creator. To keep working downstream, add **Video Timeline Creator Outputs** and use its `timeline`. [Follow the render connections](../Workflows.md#plan-render-and-reopen).

## Start with your own footage

Choose **Project → Direction → From video**, add a clip in **Sources → Media** and open **Timing → Detection**. After changing **Cuts/s**, click **Detect scenes** once. It refreshes the timeline automatically. Use **Build timeline** to build from a new set of connected sources or story prompts.

For vocals or dialogue, check **Timing → Audio → Soundtrack** before previewing. **Automatic** can use a video's embedded sound. For lip-sync you can [isolate the voice for conditioning](../Workflows.md#use-the-voice-from-a-song-for-lip-sync) while the full recording plays.

## Decide what the model sees

| [Smart LM setup](../images/writer.webp) | Choose a task for the job |
|:---|:---|
| ![Smart LM setup with separate model, task, context and token fields for drafting and source analysis](../images/writer.webp) | Open **Shots → Smart LM → Setup…**. Select **Timeline Creator** to run Smart LM inside the editor. Choose a compatible model, task and limits for each action you plan to use. Click **Save**, then save the graph.<br><br>**Generate prompts** drafts from shot text and pictures. **Analyze sources** samples footage. Try **Analyze shot** first. Inspect the draft and click **Apply** to accept it. |

**Scene Motion Analysis** focuses on movement for lip-sync. **Scene Motion with Target Appearance** combines the video's movement with the picture assigned to that shot. A new draft can replace one still awaiting review. [Check task behavior and input requirements](../Workflows.md#review-smart-lm-drafts).

To exclude a background, enable **Sources → Foreground → Remove background** and **Use for analysis**. Creator detects cuts and reads sound from the original clip. For guided video, enable **Sources → Guide → Prepare motion guide** and choose the motion source. Select **Original footage**, **Foreground** or **Motion guide** above the player and rebuild to compare. These optional paths can require additional weights.

## Check the shape before generation

[![Render settings showing Native H3, 24 fps, inherited size and Crop to fill. The preview reports 768 by 384.](../images/creator-render.webp)](../images/creator-render.webp)

The example inherits 768 × 384. Choose the render family in **Render → Settings** and select its matching preset in **Smart Model Loader** when adding a sampler. **Calculate parts** lets you inspect grouping before generation.

| [Smart Folder in Video mode](../images/video-size.webp) | [Resolution presets](../images/sizes.webp) |
|:---|:---|
| ![9 to 16, 720p and 32 pixel alignment yielding 736 by 1280](../images/video-size.webp) | ![Grouped video, Video MP, base size and megapixel choices](../images/sizes.webp) |
| **Smart Folder**, **Resolution Pipe** and Creator share video sizes. Read the actual dimensions after alignment. **Inherit** in Creator uses the incoming pipe values when available. | In **Render → Settings → Reference fit**, choose **Crop to fill** to trim edges or **Fit with padding** to preserve the entire image. Use **Timeline edit** to check framing. |

[Size, sound and reference settings](../Workflows.md#choose-a-video-size)　·　[Next · Assemble clips and add captions →](Media.md)
