# 07　Clips, sound and captions

[← Timeline Creator](Timeline.md)　/　[All walkthroughs](README.md)　/　[Video nodes](../Nodes.md#video)　/　[Next · Character Studio →](CharacterStudio.md)

**Node previews**　[Loader wiring](../Visual_Tour.md#media-loaders) · [Video](../panels/Video.md) · [Audio and captions](../panels/Audio.md)

Use a short clip and a recording of your own for this tour. The examples below use sample footage and stills of a ferry trip.

## Find a starting frame

[![Load Video shows the full portrait lighthouse clip at frame 12. Its filename and trim duration sit beside the thumbnail.](../images/controls/load-video.webp)](../panels/Video.md#load-video-pipe)

1. Connect **Load Video (Pipe)** to **Load Video Outputs**. Add [Load Video Inputs](../panels/Video.md#load-video) for linked dimensions, fixed FPS or a reference range. Drop footage on the editor and select a thumbnail.
2. Scrub in **Source** view. Step a frame at a time with the arrows next to Play. Click **Set start here** and **Preview trim**.
3. Add a second **Sequence** clip. Drag the thumbnail to change the order. Choose **Overlay** for material that plays over a sequence clip.
4. Choose clip **01** and open **Blend**. Both the wide ferry and portrait lighthouse fit in the source previews. Click **Build joined preview**. Use **Joined** to check the framing, cut and sound before sending `video` downstream.

## Frame stills for a video

[![Load Image Timeline (Pipe) with the crop guide over the lighthouse still](../images/load-image-timeline.webp)](../panels/Video.md#load-image-timeline-pipe)

1. Connect **Load Image Timeline (Pipe)** to **Load Image Timeline Outputs**. Add [Load Image Timeline Inputs](../panels/Video.md#load-image-timeline) if another node supplies the dimensions.
2. Drop several stills onto the editor. Set **Canvas** to a square. Select image **02**, choose **Crop** and drag the **Crop guide** left to keep the lighthouse. The thumbnail still shows the full wide picture.
3. Switch between **Source** and **Output** to check what the square keeps. Choose **Pad** if you need both the lighthouse and the sun. **Review output** shows only the checked images.
4. Connect `images` to **Preview Image** to check the fitted batch. For the soundtrack step below, connect `pipe` to **IO Image Timeline → pipe** to keep each still’s framing and blend settings.

[Compare the two Blend panels and their portrait previews →](../Visual_Tour.md#media-loaders)

## Locate a scene

![Scene Detector sends its scene plan directly to Scene Analysis Plan](../images/scene.webp)

Connect **Load Video Outputs → video** to **Scene Detector → video**. Feed its `scene_plan` to **Scene Analysis Plan**. Adjust the detector threshold for visible edits and the planner's sample count for the number of frames a vision model sees. Inspect the first job with **Scene Frame Sampler** at index `0`.

To collect descriptions across windows, pass the previous result to **Scene Description Collector** at every step. [Follow the complete analysis sequence](../Workflows.md#video-and-scene-analysis).

## Match images to sound

| [Load Audio](../images/audio.webp) | [Image Timeline Video](../images/story.webp) |
|:---|:---|
| ![Audio source controls with start, duration and a playback bar](../images/audio.webp) | ![Image Timeline Video with silence-based transitions and quiet-gap alignment](../images/story.webp) |
| Choose a file or connected recording. Set the start in seconds. A duration of zero continues to the end. Listen to the selection before using its duration. | Feed pictures and audio into **IO Image Timeline**, then send its pipe here. Choose evenly spaced changes, quiet gaps or manual times. Open **Timeline report** after running. |

Use another **IO Image Timeline** after the renderer to expose the video. For manual shot-by-shot control, use [Timeline Creator](Timeline.md).

For cuts based on vocals, connect the soundtrack excerpt to `audio` and the same section of the vocal stem to `analysis_audio`. Share the start time and use the soundtrack’s output duration for the vocal trim. Keep the full stem for transcription and lyric timing.

## Check a line of captions

[Install Whisper large-v3](../Lyric_Captions.md#setup) before transcribing. Once you have a transcript, [compare Qwen3 word timings](../Lyric_Captions.md#optional-qwen3-word-timing) or [preview the captions on a plain background](../Lyric_Captions.md#preview-a-caption).

| [Transcribe Audio](../images/transcribe.webp) | [Render Lyric Captions (Pipe)](../images/captions.webp) |
|:---|:---|
| ![Transcribe Audio with language, word timing and transcript sections](../images/transcribe.webp) | ![Caption controls for layout, type, placement, animation and timing](../images/captions.webp) |
| Send the recording to `audio`. Choose the language and word timing method. Inspect `transcript` and `timing_json` together. | Use **IO Lyric Captions** for the recording, lyrics, timing and background. Send its pipe to the renderer. Start with one line and check the canvas size and frame rate before adjusting the type and placement. |

Connect the returned pipe to another **IO Lyric Captions** to retrieve the video and SRT. For corrected text or timing, use **Apply Reviewed Lyric Captions**. Check a phrase near the end as well as the opening. A growing offset is easier to spot there.

## Continue into a video render

| [Video Guided Conditioning](../images/guided.webp) | [Video Run Storage](../images/storage.webp) |
|:---|:---|
| ![Guided conditioning inputs for the plan, index, model, encoders and dimensions](../images/guided.webp) | ![Run storage with new run, disk timeline, retention and output directory](../images/storage.webp) |
| In a compatible render loop, pass the plan, part index and matching components into conditioning. Carry `decoding` forward to **Video Guided Decode** with the sampled latent and VAE. | Choose **New run** and disk storage. Keep files in output to resume later. Send `storage` to **Video Loop Start**. For a replacement take, keep the full run folder together, including its hidden version folders. |

| Final pass | Check before saving |
|:---|:---|
| ![Upscale Video with model picker, output size and processing sections](../images/upscale.webp) | In **Upscale Video**, choose a compatible local upscaler and check the size and processing options on a short segment first. Compare the output against the input. Check timing, audio and the last frame in **Preview Video** before connecting **Save Video with Generation Data**. |

[Render loops and saved runs](../Workflows.md#video-timelines-and-saved-runs)　·　[Nine examples](../../workflows/README.md)　·　[Next · Make a photo series →](CharacterStudio.md)
