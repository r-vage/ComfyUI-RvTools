# 09　Retake one shot in Video Timeline Studio

[← Character Studio](CharacterStudio.md)　/　[All walkthroughs](README.md)　/　[Numbered controls](../panels/VideoTimelineStudio.md)　/　[Visual tour](../Visual_Tour.md#video-timeline-studio)

In **North Pier**, a boat passes a lighthouse and a wave breaks on the rocks. Build the six-second edit from one picture and three prompts. Then try a closer view of the lighthouse while keeping the opening and closing shots.

[![The wide harbour view is in the cut. The closer view on the right is a candidate for part 2.](../images/video-timeline-studio.webp)](../images/video-timeline-studio.webp)

You can **build and preview** the edit without model weights. Save the [lighthouse picture](../images/lighthouse.webp) or bring your own. The screenshots use prepared clips from that illustration to demonstrate take selection. Rendering your own variations needs a compatible model.

[Connect Studio](#connect-studio) · [Choose a model](#choose-a-render-family) · [Add media](#add-the-reference) · [Build shots](#build-three-shots) · [Retake part 2](#retake-the-middle-part) · [Export](#check-the-join-and-send-the-cut) · [Reopen](#return-to-north-pier)

## Connect Studio

Start on a blank canvas and search for **Video Timeline Studio (Pipe)**. This editor can preview dropped media on its own. Add **Video Timeline Studio Inputs** for linked models and sources, and **Video Timeline Studio Outputs** to deliver the cut. Connect the two `pipe` links as shown.

[![Studio Inputs on the left feeds the collapsed Studio editor in the middle. Studio Outputs on the right exposes the cut and its metadata.](../images/controls/video-timeline-studio-wiring.webp)](../panels/VideoTimelineStudio.md#connect-a-graph)

Open the middle node. In **Project → Project & runs**, click **New project** and enter `North Pier`. Use **Expand** for more room. **All controls** can find a setting by name.

The bundled [timeline.json](../../workflows/timeline.json) demonstrates the separate [Timeline Creator](Timeline.md). [studio.json](../../workflows/studio.json) demonstrates [wireless routing](Routing.md#run-the-studio). This walkthrough builds its own Studio project.

## Choose a render family

For this example, open **Project → Model & size** and choose **Native Wan 2.2 5B**, **First frame** and a custom size of **576 × 384**. That matches the picture’s 3:2 proportions and gives 24 frames per second. Leave **Model 1** on **Use connected inputs** if you plan to use Smart Model Loader.

[![Native Wan 2.2 5B with First frame, a connected model and a custom 576 by 384 canvas](../images/video-timeline-studio-model.webp)](../images/video-timeline-studio-model.webp)

| What you want to do | Studio choices |
|---|---|
| Start from text or reference frames | **Native H3**, **Native H3 with source audio**, [Native LTX 2.5](../panels/VideoTimelineStudio.md#native-ltx-25) or [Native Wan 2.1, 2.2 5B or 2.2 14B](../panels/VideoTimelineStudio.md#native-wan). The available frame inputs depend on the family. |
| Follow existing motion | **H3 video to video**, **LTX Union Control**, **WAN VACE** or **WAN SCAIL Preview**. Check [motion sources and guide types](../panels/VideoTimelineStudio.md#reuse-a-foreground-or-motion-guide) before preparing footage. |
| Match speech or singing | **H3 lip-sync** or **WAN InfiniteTalk**. Check [audio routing](../panels/VideoTimelineStudio.md#choose-the-playback-audio). InfiniteTalk uses 25 fps and needs a speech patch and audio encoder. |

## Add the reference

Open **Sources → Media library** and drop the lighthouse picture on **Images**. Use **Image assignment** to check how references follow the shots. With one picture, you can reuse it throughout the edit.

[![The full Footage card highlights with Add footage while the lighthouse picture remains in Images. Recordings, Foreground and Motion guide are visible below.](../images/video-timeline-studio-media.webp)](../images/video-timeline-studio-media.webp)

The picture shows where a video would go. **Leave Footage empty for this exercise.** To add another file, drop it on a heading, the plus sign or empty space in a card. To replace a source, drop it on its thumbnail. The **Add** or **Replace** label moves away from the pointer.

- **Footage** can supply timing, cuts, sound and motion. **Recordings** lets you add separate audio. Choose the sources for timing, conditioning and playback in **Audio routing**.
- **Foreground** and **Motion guide** each take one full-length prepared video. With a guided family, open **Sources → Motion control** to select the guide and [configure its preparation](../panels/VideoTimelineStudio.md#reuse-a-foreground-or-motion-guide).

## Build three shots

Choose **Timeline → Build timeline → Story**. Set **Default (s)** to `2` and keep **Target shots** at `-1`. Click **Edit story prompts** to jump to **Prompts → Global direction**. In the Story card, paste these lines into **Ordered prompts**.

```text
A white sailboat glides past the pier. The camera follows it to the right.
Wide view of the harbour. The sailboat crosses the bay as waves break below the lighthouse.
The camera tilts down. A wave breaks over the rocks and retreats into the sea.
```

Click **Build timeline**. Each line becomes a shot. The optional **Story brief** gives Smart LM context when you choose **Generate prompts**. You can also leave the list empty, set **Target shots** to `3` and write the shots by hand after building.

[![The Story card in Prompts with a brief and three ordered prompts. The timeline spans six seconds.](../images/video-timeline-studio-story.webp)](../images/video-timeline-studio-story.webp)

1. Click **Build preview**. Play the edit to check the timing, framing and any soundtrack. With one still, the picture repeats until you render motion.
2. Click **Calculate parts**. A *shot* holds an edit and its prompt. A *part* is a render job. A long shot can span parts, and some modes can group several shots into one part. In this example you should see **three shots and three parts**.
3. Open **Prompts → Shot prompt**. From shot **01**, click **→** beside the shot number to select **02**. The playhead moves to frame 48 at two seconds. Check that the middle prompt and lighthouse reference are visible. **Global direction** applies across shots. **Grouped prompt** shows the text for the selected part.

[![The second shot is selected. Its reference and prompt are on the left, its preview is on the right and its pending part is below.](../images/video-timeline-studio-prompts.webp)](../images/video-timeline-studio-prompts.webp)

Click **Project → Save project**. You can stop here and reopen the editable timeline later.

## Retake the middle part

For the render, connect a Smart Model Loader with the [Wan 2.2 5B model, UMT5 XXL and Wan 2.2 VAE](../panels/VideoTimelineStudio.md#native-wan) to **Studio Inputs → model_pipe**. Choose **Render → Sampler & seed** to check the seed and live preview settings.

1. Select the first part and click **Render part 1** to try one part, or click **Resume unfinished** to render all missing parts in order. **Live** shows sampling progress. **Stop after part** finishes the current part before pausing.
2. Once all three are complete, choose part **2** on the **Parts** track. Change its shot prompt to *Move closer to the lighthouse. The red lantern roof stays in frame as a swell reaches the rocks.*
3. In **Render → Takes & retakes**, leave **Retake range** on **Only this part**. To test a different seed instead, use **Part seed**. Click **Retake part 2**.
4. Select **Take 2** below the player and click **Compare**. The cut is on the left, the candidate on the right. Open **Saved render prompt** to see what the candidate used. Only **Use take** changes the cut.

[![Arrows point to Retake part 2, Compare and Use take. The green check still marks Take 1.](../images/controls/video-timeline-studio-pipe.webp)](../images/controls/video-timeline-studio-pipe.webp)

## Check the join and send the cut

Choose **Use take** on the closer view. If part 3 says **Check join**, its preceding take has changed. Open **Join** to loop the boundary. If the motion works, keep part 3. If it needs a new continuation, retake that part or include following parts in a new render.

[![Review and output lists Take 1, Take 2 and Take 1. Part 3 is flagged for a join check.](../images/video-timeline-studio-output.webp)](../images/video-timeline-studio-output.webp)

In **Render → Review & output**, check the picks in order. Here they are **T1 → T2 → T1**. Play **Cut so far** to review them together.

Connect [Studio Outputs to Save Video with Generation Data](../panels/VideoTimelineStudio.md#connect-a-graph). Wire `source` to **images / video**, `generation` to **pipe_opt** and a separate soundtrack to **audio** when needed. Native Wan renders silent clips. Click **Output cut** at the bottom right to run the connected finishing and save nodes.

## Return to North Pier

Click **Save project** again to keep the edits and the link to the render run. Save the ComfyUI workflow too, so you keep the loaders and wiring. With no Smart Folder connected, the sample project lives in `output/runs/North Pier/`.

[![The Project tab shows North Pier, Open project, Open run, Save project and Branch project. Take 2 is now in the cut.](../images/video-timeline-studio-project.webp)](../images/video-timeline-studio-project.webp)

Use **Project → Project & runs → Open project** to restore the edit. Choose **Refresh projects…** if it is missing from the list. **Open run** opens a specific checkpoint. **Branch project** makes an independent edit if you want to change the model or canvas while keeping the first cut.

[↑ Build three shots](#build-three-shots)　·　[Full Studio guide](../panels/VideoTimelineStudio.md)　·　[All walkthroughs](README.md)
