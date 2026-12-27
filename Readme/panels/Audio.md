# Sound, timing and captions

[All node previews](../Visual_Tour.md)　/　[Node catalog](../Nodes.md)　/　[Work with media](../tours/Media.md)

Try a short recording of your own. Check the trim before measuring duration and compare a phrase near the end with the opening to catch timing drift.

[Load Audio](#load-audio) · [System Audio Recorder](#system-audio-recorder) · [Loop Calculator (Audio)](#loop-calculator-audio) · [Loop Align Silence](#loop-align-silence) · [Transcribe Audio](#transcribe-audio) · [Render Lyric Captions (Pipe)](#render-lyric-captions-pipe)

## Load Audio

Select a recording or connect an upstream audio source. Send `audio` to Creator Inputs to audition the track against your cuts. [Check the difference between playback and vocal conditioning](../Workflows.md#use-the-voice-from-a-song-for-lip-sync).

[![Load Audio with numbered notes for Audio and duration, Source, Trim, Listen](../images/controls/load-audio.webp)](../images/controls/load-audio.webp)

<details>
<summary>Read the numbered notes for Load Audio</summary>

1. **Audio and duration**　Use the sound for playback and the returned duration for timing the rest of the graph.
2. **Source**　Choose File for a local recording or Input for a connected track. Auto can fall back to the selected file.
3. **Trim**　Set the start and duration in seconds. Zero duration runs to the end. Connected trim values take priority.
4. **Listen**　Play the selected recording and check where it begins before using its duration for cuts.

</details>

## System Audio Recorder

Select the output device playing your own recording. Use **Start** to begin capture and queue the graph. Use **Stop** to finalize the recording and let the next nodes run.

[![System Audio Recorder with numbered notes for Outputs, Format, Device, Filename, Record](../images/controls/system-audio-recorder.webp)](../images/controls/system-audio-recorder.webp)

<details>
<summary>Read the numbered notes for System Audio Recorder</summary>

1. **Outputs**　Send audio directly to another node. WAV and MP3 paths are available for the formats you save.
2. **Format**　Choose WAV, MP3 or both. Enable Trim silence to remove a quiet lead-in.
3. **Device**　Check which output plays the sound. Refresh the list after connecting a different device.
4. **Filename**　Choose a file prefix under ComfyUI output. Each capture gets a unique counter.
5. **Record**　Click Start and check the elapsed time. Stop completes the recording for downstream use.

</details>

## Loop Calculator (Audio)

Use the same FPS, context length and overlap as the render. The loop count excludes the initial generation. For example, two additional loops mean three passes in total.

[![Loop Calculator (Audio) with numbered notes for Extra loops, Duration and FPS, Context and overlap](../images/controls/loop-calculator-audio.webp)](../images/controls/loop-calculator-audio.webp)

<details>
<summary>Read the numbered notes for Loop Calculator (Audio)</summary>

1. **Extra loops**　Read loop_count for the extension passes. Use total_frames when checking the final duration.
2. **Duration and FPS**　Set the duration in seconds or connect audio to use its actual length. Match FPS to the video.
3. **Context and overlap**　An 81-frame context with 9 shared frames adds 72 new frames on each full extension.

</details>

## Loop Align Silence

Use the same timing values as the loop calculator. Connect the recording and inspect `silence_report` to see whether a cut moved to a quieter boundary.

[![Loop Align Silence with numbered notes for Manual or Auto, Timing, Targets, Silence](../images/controls/loop-align-silence.webp)](../images/controls/loop-align-silence.webp)

<details>
<summary>Read the numbered notes for Loop Align Silence</summary>

1. **Manual or Auto**　Manual starts from your targets. Auto finds pauses. Enable Align silence to shift transitions toward quiet boundaries.
2. **Timing**　Match FPS, context and overlap to the render. Different values put the same loop numbers at different times.
3. **Targets**　The example asks for changes at 5, 10 and 15 seconds. Open Targets to edit the list.
4. **Silence**　Set how many nearby loops to search and how much audio to measure around each boundary.

</details>

## Transcribe Audio

[Install the five Whisper large-v3 files](../Lyric_Captions.md#setup) before the first run. Feed the recording to `audio`. Inspect the transcript and timing together before animating words.

[![Transcribe Audio with numbered notes for Timed text, Device, Language, Word timing](../images/controls/transcribe-audio.webp)](../images/controls/transcribe-audio.webp)

<details>
<summary>Read the numbered notes for Transcribe Audio</summary>

1. **Timed text**　Use transcript for the wording, timing_json for word positions and srt for subtitle playback.
2. **Device**　Use Default for the configured device or choose CPU to run transcription there.
3. **Language**　Start with Auto. Select the spoken language directly if the opening words are misidentified.
4. **Word timing**　Start with Whisper. [Qwen3 · compare only](../Lyric_Captions.md#optional-qwen3-word-timing) downloads the optional aligner on first use and adds estimates to `report` while keeping the original timestamps.

</details>

## Render Lyric Captions (Pipe)

Use **IO Lyric Captions** to supply the audio, lyrics, timing and background. Connect the returned pipe to another **IO Lyric Captions** to retrieve the video and SRT. [Check one line first](../tours/Media.md#check-a-line-of-captions).

[![Render Lyric Captions (Pipe) with numbered notes for Motion, Canvas, Placement, Animation, Alignment and timing](../images/controls/render-lyric-captions-pipe.webp)](../images/controls/render-lyric-captions-pipe.webp)

<details>
<summary>Read the numbered notes for Render Lyric Captions (Pipe)</summary>

1. **Motion**　Choose Whole line to check readability or Float words to position words independently.
2. **Canvas**　Match the final video dimensions and frame rate before deciding on font size.
3. **Placement**　Margins reserve space around the canvas. Check long words against both edges.
4. **Animation**　Adjust the arrival, hold and exit times, then check a fast phrase at normal speed.
5. **Alignment and timing**　Review the time source and offset if words arrive too early or too late.

</details>

[↑ Sound, timing and captions](#sound-timing-and-captions)　·　[All node previews](../Visual_Tour.md)　·　[Next · Models and adapters →](Models.md)
