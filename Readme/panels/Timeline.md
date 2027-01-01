# Timeline Creator

[← Character Studio](CharacterStudio.md)　/　[All node previews](../Visual_Tour.md)　/　[Node catalog](../Nodes.md)　/　[Play the first cut](../tours/Timeline.md)

Run [timeline.json](../../workflows/timeline.json) once. The sample turns three cards into four shots and stops at Creator. The temporary movie lasts six seconds. Add your own audio to hear the soundtrack.

To render, resume a saved run and compare takes inside the editor, see [Video Timeline Studio](VideoTimelineStudio.md).

[Video Timeline Creator (Pipe)](#video-timeline-creator-pipe) · [Reading the tracks](#reading-the-tracks) · [Preview and shot editor](#preview-and-shot-editor) · [Smart LM setup in Creator](#smart-lm-setup-in-creator) · [Image Timeline Video](#image-timeline-video)

## Video Timeline Creator (Pipe)

Open **Shots → Editor** and seek to two seconds. Look for **Shot 2 / 4** above the player and *The crew unties the last line.* on the left. The settings scroll independently of the player and the full-width timeline.

Drag the lower-right corner of **Shot prompt** or **Reviewed draft** to change its height. The browser remembers each height separately and reuses it across shots and projects.

[![The five tabs, shot 2 prompt and DEPARTURE at frame 48. Arrows mark Find control, the playback controls and Build preview.](../images/controls/video-timeline-creator-pipe.webp)](../images/controls/video-timeline-creator-pipe.webp)

<details>
<summary>Read the numbered notes for Video Timeline Creator</summary>

1. **Find a setting**　Use **Find control** to search for a setting or action. Try *Image assignment*. **Expand** opens a larger view of the same editor and keeps playback running.
2. **Review the cut**　Step to a shot with the arrows below the player. Use **Play** to watch the edit and the slider to check individual frames.
3. **Rebuild the preview**　After changing a shot, click **Build preview** to queue the inputs through Creator and check the new timing. **Calculate parts** shows how the render would be divided.

</details>

| Tab | What to do |
|---|---|
| Project | Choose **Story** for the example. Set direction, build from connected inputs, or open a saved run. |
| Sources | Arrange pictures, then click **Build timeline** to apply the list. **Discard** cancels pending image changes. You can also trim clips, isolate the foreground or prepare a motion guide. |
| Timing | Nudge a cut by one frame, detect scenes, route recordings and set the default transition. |
| Shots | Edit the selected shot, review drafts, configure Smart LM, override a transition or inspect saved prompts. |
| Render | Set the family and size, adjust planning and motion settings, and inspect calculated parts. |

For connected media, use **Video Timeline Creator Inputs** and **Video Timeline Creator Outputs** on either side. Guide, Motion and Advanced appear for the families that support them. Saved appears when a run is open. The editor pictures use [Midnight](../Node_Design.md).

## Reading the tracks

The red line marks the playhead. The blue outline marks the shot being edited. Turn on **Prompts** to read the text below each shot. Use **Tracks** for separate reference, footage, audio and transition rows. **Fit** brings the whole sequence back into view.

[![Four shots across six seconds. Callouts identify the first cut, the selected prompt and the repeated North Pier card.](../images/controls/reading-the-tracks.webp)](../images/controls/reading-the-tracks.webp)

<details>
<summary>Read the numbered notes for the timeline</summary>

1. **Move a cut**　The first boundary falls at 1.5 seconds, frame 36 at 24 fps. Drag its handle or open **Timing → Cuts** to nudge the cut by one frame.
2. **Read the prompt**　At frame 48 the player shows DEPARTURE. Click the second shot and open **Shots → Editor** to change its text.
3. **Spot the repeat**　Shot 04 returns to NORTH PIER at 4.5 seconds. To hold OPEN SEA instead, open **Sources → Assignment**, set **Image assignment** to **In order at scene cuts** and click **Assign images**.

</details>

## Preview and shot editor

Try checking the next cut while you write. With shot 2 selected, click **Pin edit** and then **Next shot**. The counters above the prompt and the player now show different shots.

[![The editor stays on shot 2 while the player shows OPEN SEA in shot 3. Pinned 2 appears by the frame counter.](../images/controls/preview-and-shot-editor.webp)](../images/controls/preview-and-shot-editor.webp)

<details>
<summary>Read the numbered notes for the shot editor</summary>

1. **Pin the edit**　The button changes to **Pinned 2**. The editor keeps that shot’s text and reference selected.
2. **Step forward**　The player moves to **Shot 3 / 4**. Here it is paused at frame 84, half a second into OPEN SEA.
3. **Edit shot 2**　Changes to the prompt still affect DEPARTURE. Click **Pinned 2** again to follow the playhead. **Next draft** visits the next unlocked suggestion.

</details>

Compare the original in **Sources** with the picture in the player and timeline. Change **Render → Settings → Reference fit** to see a centered crop or the whole picture with black padding. After changing the size upstream, click **Build preview** to refresh the frame.

**Play** uses local media. **Build preview** queues through Creator to make a review movie with the selected soundtrack. After changing a cut, rebuild to check the timing. With **Pause for review** enabled, the first regular queue after an edit pauses at Creator. Queue again unchanged or use **Continue** to send the edit downstream once. [Check preview sources and sound](../Workflows.md#watch-the-edit-before-generation).

## Smart LM setup in Creator

For an ordered prompt list, click **Build timeline** first. Then use **Generate prompts** to draft from each shot’s text and picture. **Analyze sources** describes the media and ignores the list.

Open **Shots → Smart LM → Setup…**. Select a compatible model for each action. [Analyze one shot](../Workflows.md#review-smart-lm-drafts), review the draft, then apply it. Generating a new draft can replace one still awaiting review.

Both Scene Motion tasks start with the opening crop. **Scene Motion Analysis** follows it with pose and movement. **Scene Motion with Target Appearance** adds details from the assigned picture between the framing and the performance. The footage controls the crop. Check which side of a partial face is visible and whether the target can show the described expressions before applying a draft.

Both tasks ask Smart LM to ignore the background and filter common descriptions of mask fill from generated drafts. **Scene Description (T2V)** can include the setting. **Raw output** skips the filter. To update an existing shot, analyze it again and review the new draft before applying it.

For extreme close-ups, Smart LM can check the first frame with the local InsightFace SCRFD detector from AntelopeV2 or Buffalo_L. This optional CPU check estimates which screen edge cuts through a single face. It uses no identity embeddings and downloads nothing. When the detector is unavailable or the landmarks are inconclusive, the vision model describes the crop on its own.

[![Smart LM setup in Creator with numbered notes for Run Smart LM in, Generate prompts, Context and tokens, Analyze sources, Save](../images/controls/smart-lm-setup-in-creator.webp)](../images/controls/smart-lm-setup-in-creator.webp)

<details>
<summary>Read the numbered notes for Smart LM setup in Creator</summary>

1. **Run Smart LM in**　Choose **Timeline Creator** to run the selected models inside this node. **Keep model loaded** can reuse them across shots.
2. **Generate prompts**　Pick a model for drafting from shot text and assigned pictures. **Match model** follows the render family.
3. **Context and tokens**　Set a context size the model can handle. Here the draft response is limited to 256 tokens. Analysis has its own limits.
4. **Analyze sources**　With your own footage, try **Scene Motion with Target Appearance** to take motion from the clip and appearance from the assigned picture. For motion alone, try **Scene Motion Analysis**.
5. **Save the setup**　Save without running a request. Save the workflow to keep the settings for the next session.

</details>

## Image Timeline Video

Connect [Load Image Timeline Outputs](Video.md#load-image-timeline) to **IO Image Timeline** through `pipe` to keep the crop and blend settings for each still. Connect the recording to `audio` and send the resulting pipe here. Use another **IO Image Timeline** on the output to retrieve the finished video.

[![Image Timeline Video with numbered notes for Transitions, Frame rate and duration, Quiet gaps, Blending, Timeline report](../images/controls/image-timeline-video.webp)](../images/controls/image-timeline-video.webp)

<details>
<summary>Read the numbered notes for Image Timeline Video</summary>

1. **Transitions**　Choose Even for regular intervals, Silence for quiet gaps or Manual for times you supply.
2. **Frame rate and duration**　Set the output cadence and check how long the pictures should cover. The example uses 25 fps.
3. **Quiet gaps**　In Silence mode, connect isolated vocals to `analysis_audio` for cuts between sung lines. The encoder takes priority when it returns features. An empty encoder branch falls back to the vocals, then to the original recording. The soundtrack always comes from `audio`.
4. **Blending**　Keep Cut for a hard edit or configure a blend between pictures.
5. **Timeline report**　After running, check where the transitions landed before saving the movie.

</details>

[↑ Timeline Creator](#timeline-creator)　·　[All node previews](../Visual_Tour.md)　·　[Next · Footage, cuts and export →](Video.md)
