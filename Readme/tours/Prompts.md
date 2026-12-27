# 01　From a seed to a shot list

[All walkthroughs](README.md)　/　[Text nodes](../Nodes.md#text)　/　[Next · Image tools →](Images.md)

**Node previews**　[Prompts](../panels/Prompts.md)

## Keep a variation

Open [seed.json](../../workflows/seed.json) and run it twice. **Show Any** prints `2085` on one branch and **A yellow ferry in morning mist, ink drawing** on the other. The same seed picks the same options from the same wildcard text.

![Seed feeding an Int Passer and Wildcard Processor, with the two results visible](../images/seed.webp)

Change one of the alternatives between the braces in **Wildcard Processor**. Keep the vertical bars between choices. To reuse a longer list, put a file under `wildcards/` and use the picker to insert its name.

| Seed control | What happens when you queue |
|---|---|
| 🎲 Randomize | Pick again on each run. Repeated words are possible. |
| 📌 New fixed random | Pick once and keep that value for the next comparison. |
| ♻️ Reuse | Bring back the last queued value after a good result. |

## Review a list

Open [text.json](../../workflows/text.json). The upper **String Multiline** uses **String List** for three scenes. The lower one emits a single style. Run the graph and count the three styled prompts on the right.

![String Multiline in list and single modes feeding Merge Strings and Prompt Review](../images/text.webp)

| Edit the middle scene | Prompt Review |
|:---|:---|
| **1.** Enable **Pause** and run again.<br><br>**2.** Select **Prompt 2** with the arrow. Change “red tug” to “blue ferry”.<br><br>**3.** Click **Continue**. Check **Show Any** for the changed line and the two untouched scenes.<br><br>Use **Reset this prompt** during review to undo just the selected edit. | ![The paused second prompt with blue ferry replacing red tug and Continue enabled](../images/approval.webp) |

Leave `return_as_list` off on **Merge Strings** to attach the shared style to each line. Turn it on to emit fragments separately. **Join** combines the whole list into one passage. [Compare the list operations](../Workflows.md#keeping-one-prompt-per-picture).

## Build a reusable prompt library

Replace the lower string with a prompt source. Preview its result with **Show Any** before connecting it to the rest of the graph.

| [Smart Prompt](../images/smart-prompt.webp) | [Prompt Styler](../images/style.webp) |
|:---|:---|
| ![Smart Prompt folder chips, seed and result controls](../images/smart-prompt.webp) | ![Prompt Styler library, style and index](../images/style.webp) |
| Select folders from `prompts/`. Open **Result** after a run to see what the chosen seed produced. | Pick a library and style. Use **Index** to hold a style while the scene changes. Check both positive and negative outputs. |

| [Danbooru Prompt Forge](../images/forge.webp) | [Read Prompt Files](../images/read.webp) |
|:---|:---|
| ![Prompt Forge mode buttons, required tags and custom prompt](../images/forge.webp) | ![Read Prompt Files with a file list and Selection section](../images/read.webp) |
| Put required tags in their own box, add custom text and inspect **Result**. Compare two seeds while keeping the required tags fixed. | Enter one file per line. Expand **Selection** to choose an index and what happens after a run. ♻️ restores the last index and fixes the selection. |

[Next · Design a sign and compare it →](Images.md)
