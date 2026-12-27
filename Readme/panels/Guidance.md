# Conditioning and clip assembly

[All node previews](../Visual_Tour.md)　/　[Node catalog](../Nodes.md)　/　[Play the first cut](../tours/Timeline.md)

These are alternative render paths. Choose the one that matches the model and the plan in [Creator](Timeline.md). The preview movie needs none of these nodes. [See the render loop](Runs.md#video-loop-start) for the shared connections.

[Video Timeline Native Conditioning](#video-timeline-native-conditioning) · [MiniMax H3 Segmented Conditioning (Pipe)](#minimax-h3-segmented-conditioning-pipe) · [WAN LipSync Conditioning (Pipe)](#wan-lipsync-conditioning-pipe) · [Append Video Clip](#append-video-clip)

## Video Timeline Native Conditioning

Send `plan` and `index` from **Video Loop Start** with the corresponding CLIP, VAE and canvas dimensions. Pass the retained frame count and crop to [Append Video Clip](#append-video-clip).

[![Video Timeline Native Conditioning with numbered notes for Positive, Latent, Keep frames, Crop start](../images/controls/video-timeline-native-conditioning.webp)](../images/controls/video-timeline-native-conditioning.webp)

<details>
<summary>Read the numbered notes for Video Timeline Native Conditioning</summary>

1. **Positive**　Connect the conditioning for this part to the sampler. Check that the part index matches the loop.
2. **Latent**　Use the starting latent from the same plan and index so the prepared frame range stays aligned.
3. **Keep frames**　Carry this count to the append step. It describes the frames to retain after the crop.
4. **Crop start**　Discard the leading warmup before appending. The same offset applies to decoded sound.

</details>

## MiniMax H3 Segmented Conditioning (Pipe)

Use **MiniMax H3 Segmented Conditioning Inputs** for the encoders, pictures and segment information. Pair the guide flags with the frame positions from the matching plan step.

[![MiniMax H3 Segmented Conditioning (Pipe) with numbered notes for Conditioning family, Canvas, Prompts, Guide positions](../images/controls/minimax-h3-segmented-conditioning-pipe.webp)](../images/controls/minimax-h3-segmented-conditioning-pipe.webp)

<details>
<summary>Read the numbered notes for MiniMax H3 Segmented Conditioning (Pipe)</summary>

1. **Conditioning family**　FL2VA uses guides at specific frame positions. Ref2VA uses reference pictures without those positional guides.
2. **Canvas**　Open Canvas to check width and height against the plan. This panel shows 1344 × 768.
3. **Prompts**　Inspect which segment text will supply the positive conditioning. Match the prompt index to the current part.
4. **Guide positions**　A start guide at frame 0 anchors the opening. Use the planned positions and flags together.

</details>

## WAN LipSync Conditioning (Pipe)

Pack the components with **WAN LipSync Conditioning Inputs**. Use **WAN LipSync Conditioning Outputs** to retrieve the model, conditioning, latent and trim value. Pass just the required previous frames for continuity.

[![WAN LipSync Conditioning (Pipe) with numbered notes for Canvas, Window and motion, Audio position](../images/controls/wan-lipsync-conditioning-pipe.webp)](../images/controls/wan-lipsync-conditioning-pipe.webp)

<details>
<summary>Read the numbered notes for WAN LipSync Conditioning (Pipe)</summary>

1. **Canvas**　Use the same width and height as the WAN plan. The panel shows 832 × 480.
2. **Window and motion**　Length sets the frame budget. Motion frame count tells the model how many previous frames to carry into this window.
3. **Audio position**　Use the planned audio start frame at 25 fps. Keep the offset consistent across parts before tuning audio scale.

</details>

## Append Video Clip

Send decoded frames to `images` and the last assembled VIDEO to `previous`. Connect the loop's `storage` output for a saved run. Use the assembled `video` as the next loop value.

[![Append Video Clip with numbered notes for Assembled video, Keep frames, FPS, Crop start](../images/controls/append-video-clip.webp)](../images/controls/append-video-clip.webp)

<details>
<summary>Read the numbered notes for Append Video Clip</summary>

1. **Assembled video**　Return the video to Loop End. Connect a full soundtrack to start playback at frame zero of the assembled movie.
2. **Keep frames**　Use the count from conditioning to keep only the intended portion of this part.
3. **FPS**　Match the render frame rate. This value also determines the duration of decoded clip audio.
4. **Crop start**　Remove the warmup from both frames and sound. Keep 0 when the opening belongs in the final edit.

</details>

[↑ Conditioning and clip assembly](#conditioning-and-clip-assembly)　·　[All node previews](../Visual_Tour.md)　·　[Next · Render loops and saved runs →](Runs.md)
