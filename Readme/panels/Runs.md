# Render loops and saved runs

[All node previews](../Visual_Tour.md)　/　[Node catalog](../Nodes.md)　/　[Play the first cut](../tours/Timeline.md)

These panels extend [Timeline Creator](Timeline.md) in a render graph you build. The shipped timeline ends at review. Check [the render connections](../Workflows.md#plan-render-and-reopen) for your model family before choosing a conditioning node.

[Video Run Storage](#video-run-storage) · [Video Loop Start](#video-loop-start) · [Load Video Run](#load-video-run) · [Part Prompt Editor](#part-prompt-editor) · [Loop Start](#loop-start)

## Video Run Storage

Send `storage` to **Video Loop Start**. For a render you want to resume, use a disk timeline and keep the files in output. Keep the hidden `.versions` and `.backups` folders with the run.

[![Video Run Storage with numbered notes for Operation, Disk timeline, Keep files, Directory](../images/controls/video-run-storage.webp)](../images/controls/video-run-storage.webp)

<details>
<summary>Read the numbered notes for Video Run Storage</summary>

1. **Operation**　New run starts fresh. Resume continues in another run. Update selected run replaces a single part.
2. **Disk timeline**　Choose disk storage to retain the timeline between queues.
3. **Keep files**　Keep in output preserves the files for later editing. Check free space before a long render.
4. **Directory**　Set a folder under ComfyUI output. This example uses video_runs.

</details>

## Video Loop Start

Connect Creator Outputs `timeline` to both `plan` and `creator_plan`, plus the same width and height. Wire `loop` to **Loop End** and use the resolved outputs for the render body. [Review the prompt list before the loop](../Workflows.md#video-timelines-and-saved-runs).

[![Video Loop Start with numbered notes for Part index, Separate tracks, Storage output, Restart part, Parts per queue, Stop after current part](../images/controls/video-loop-start.webp)](../images/controls/video-loop-start.webp)

<details>
<summary>Read the numbered notes for Video Loop Start</summary>

1. **Part index**　Use the index for this part. The previous output carries the accumulated result into the next step.
2. **Separate tracks**　Use conditioning_audio for the model. Keep the intended playback track available for final assembly.
3. **Storage output**　Pass the resolved storage from here to the append step so it writes to the selected run.
4. **Restart part**　For Resume, 0 continues after completed parts. For Update, select one saved part starting at 1.
5. **Parts per queue**　Set 1 to inspect a single part. Set 0 to continue through the remaining parts of a new run.
6. **Stop after current part**　Finish saving the active part before the loop stops. Use Loop Control on the main canvas for a loop inside a subgraph.

</details>

## Load Video Run

Connect the storage settings, click **Refresh runs** and select a saved manifest. Use `source` to review the saved material or `run_path` to open it for editing. [Check which files to keep](../Workflows.md#video-timelines-and-saved-runs).

[![Load Video Run with numbered notes for Saved source, Run path, Saved run, Preview first](../images/controls/load-video-run.webp)](../images/controls/load-video-run.webp)

<details>
<summary>Read the numbered notes for Load Video Run</summary>

1. **Saved source**　Use Load saved run to send the saved material to the output path without generating another take.
2. **Run path**　Connect run_path to Part Prompt Editor to inspect and edit the saved prompts.
3. **Saved run**　Choose the run first. The Backup menu then lists its available versions, including Current run.
4. **Preview first**　Inspect the selected version with Preview run report. Restore selected backup makes that version current.

</details>

## Part Prompt Editor

The ferry example below uses sample part data. For a real edit, connect **Load Video Run → run_path** and send `prompt_edits` to **Video Loop Start**. In **Update selected run**, set **Restart part** to the part you edited. Only the replacement take and its metadata need new files.

[![Part Prompt Editor with numbered notes for Read and apply, Pick a part, Full replacement, Undo before queuing](../images/controls/part-prompt-editor.webp)](../images/controls/part-prompt-editor.webp)

<details>
<summary>Read the numbered notes for Part Prompt Editor</summary>

1. **Read and apply**　Read selected run loads the saved text and clears pending edits. Turn on Apply edits to use your changes on the next queue.
2. **Pick a part**　Check the number and time range. Part 2 covers 1.5 to 3 seconds in this example.
3. **Full replacement**　Write the complete prompt for that part, including any original direction you still want.
4. **Undo before queuing**　Reset this part reverts the selected prompt. Clear edits discards all pending edits.

</details>

## Loop Start

For a general loop, connect `loop` to **Loop End**. Send `index` and `previous` through your processing nodes and return the new value to **Loop End → value**.

[![Loop Start with numbered notes for Loop state, Total, Parts per queue, Cache iterations](../images/controls/loop-start.webp)](../images/controls/loop-start.webp)

<details>
<summary>Read the numbered notes for Loop Start</summary>

1. **Loop state**　The index changes each iteration. Previous starts from initial_value and then carries the latest result.
2. **Total**　This is the exclusive end index. For indices 0, 1 and 2, set total to 3 and start_index to 0.
3. **Parts per queue**　Limit the number of completed iterations in one queue. Zero runs to the end.
4. **Cache iterations**　Reuse completed work when the inputs are unchanged. Disable this to repeat the body on every queue.

</details>

[↑ Render loops and saved runs](#render-loops-and-saved-runs)　·　[All node previews](../Visual_Tour.md)　·　[Next · Sound, timing and captions →](Audio.md)
