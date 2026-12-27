# Prompts and review

[All node previews](../Visual_Tour.md)　/　[Node catalog](../Nodes.md)　/　[Review three prompts](../tours/Prompts.md)

Start with [seed.json](../../workflows/seed.json) to repeat a choice or [text.json](../../workflows/text.json) to write three separate prompts. Use Show Any to check the text before sending it to a model.

[Seed](#seed) · [Wildcard Processor](#wildcard-processor) · [String Multiline](#string-multiline) · [Prompt Review](#prompt-review) · [Smart Prompt](#smart-prompt) · [Prompt Styler](#prompt-styler) · [Danbooru Prompt Forge](#danbooru-prompt-forge) · [Read Prompt Files](#read-prompt-files)

## Seed

The example sends one number to both the wildcard processor and a display. Leave it at `2085` and run twice to reproduce the same words.

[![Seed with numbered notes for Share the number, Range, Choose once or repeat, Results](../images/controls/seed.webp)](../images/controls/seed.webp)

<details>
<summary>Read the numbered notes for Seed</summary>

1. **Share the number**　Wire SEED to seed_input so the choice follows this node. Use the same output for another compatible input.
2. **Range**　Choose 32-bit or 64-bit to match the node that will read the seed.
3. **Choose once or repeat**　The dice pick again each run. The pin picks a new number once. Recycle restores the last queued value.
4. **Results**　Open the history to check recent values before returning to a variation.

</details>

## Wildcard Processor

Change `yellow` in the first set of choices and queue with the same seed. Switch to **Fixed** to keep an expansion and edit the result by hand.

[![Wildcard Processor with numbered notes for Input seed, Populate or Fixed, Insert wildcard, Inline choices, Result](../images/controls/wildcard-processor.webp)](../images/controls/wildcard-processor.webp)

<details>
<summary>Read the numbered notes for Wildcard Processor</summary>

1. **Input seed**　The link brings in 2085. Leave Local seed off when an upstream Seed controls the choice.
2. **Populate or Fixed**　Populate expands the prompt on each run. Fixed keeps the current result and ignores the seed.
3. **Insert wildcard**　Browse files from the wildcard picker to reuse a list across prompts.
4. **Inline choices**　Put alternatives inside braces and separate them with vertical bars. Each group supplies one choice.
5. **Result**　The expansion appears here after the queue runs. This seed gives a yellow ferry in morning mist.

</details>

## String Multiline

With **String List** enabled, feed the three lines to **Merge Strings** along with one shared style. Leave `return_as_list` off on Merge Strings to get three styled prompts.

[![String Multiline with numbered notes for String output, String List, One scene per line](../images/controls/string-multiline.webp)](../images/controls/string-multiline.webp)

<details>
<summary>Read the numbered notes for String Multiline</summary>

1. **String output**　Send this output to Prompt Review to inspect the entries individually.
2. **String List**　Enable it to split the lines into separate entries. Turn it off for one multiline brief.
3. **One scene per line**　North Pier, Departure and Open Sea become three items. Wrap only changes how the text fits on screen.

</details>

## Prompt Review

Enable **Pause** and queue [text.json](../../workflows/text.json). Choose prompt 2 and replace the red tug with a blue ferry. After you continue, check all three lines in **Show Any**.

[![Prompt Review with numbered notes for Pass the list on, Queue controls, Select a prompt, Edit the current entry, Undo one change](../images/controls/prompt-review.webp)](../images/controls/prompt-review.webp)

<details>
<summary>Read the numbered notes for Prompt Review</summary>

1. **Pass the list on**　Use prompts for the entire reviewed list. The separate first_prompt socket carries the opening text.
2. **Queue controls**　Pause holds the queue for review. Continue releases the edited list. Cancel run stops the queue.
3. **Select a prompt**　Choose a number or step with the arrows. The counter shows three prompts in this run.
4. **Edit the current entry**　Replace a word in prompt 2. The other entries keep their original wording.
5. **Undo one change**　Reset this prompt restores just the active entry. Refresh status checks the pending review.

</details>

## Smart Prompt

Use the installed `prompts/` folders to combine reusable descriptions. Try one environment entry first. Connect `prompt` to **Show Any** to inspect the complete result.

[![Smart Prompt with numbered notes for Folders, Choose an entry, Combine details, Result, Seed](../images/controls/smart-prompt.webp)](../images/controls/smart-prompt.webp)

<details>
<summary>Read the numbered notes for Smart Prompt</summary>

1. **Folders**　Enable a folder to show its files. The environment folder is open here.
2. **Choose an entry**　Select a background from its menu. Leave a row at None to skip that part of the description.
3. **Combine details**　Add an outdoor setting or sky from a second row. Run again to check the combined wording.
4. **Result**　Expand this section after running to see the prompt assembled from the selected rows.
5. **Seed**　Use the local seed for repeatable choices or take a shared seed from the input.

</details>

## Prompt Styler

Connect a scene to `text_positive` and send both outputs to the corresponding text encoders. Keep the style fixed to compare scenes.

[![Prompt Styler with numbered notes for Include, Library, Index](../images/controls/prompt-styler.webp)](../images/controls/prompt-styler.webp)

<details>
<summary>Read the numbered notes for Prompt Styler</summary>

1. **Include**　Choose whether to apply the positive style, the negative style or both.
2. **Library**　Pick the collection first. The Style menu below lists the entries from that library.
3. **Index**　Use the pin to pick one style and hold it. Recycle brings back the last queued style.

</details>

## Danbooru Prompt Forge

Start with one required tag, queue a test and inspect **Result**. Keep the required tag unchanged while comparing two seeds.

[![Danbooru Prompt Forge with numbered notes for Tag selection, Prefix, Required tags, Custom prompt, Result](../images/controls/danbooru-prompt-forge.webp)](../images/controls/danbooru-prompt-forge.webp)

<details>
<summary>Read the numbered notes for Danbooru Prompt Forge</summary>

1. **Tag selection**　Choose which tag categories can contribute. Underscores controls how multiword tags appear.
2. **Prefix**　Place text here if it should lead the generated tags.
3. **Required tags**　Enter the tags you want to keep across variations. The example starts with 1girl.
4. **Custom prompt**　Add your own wording alongside the chosen tags. Check its placement in the result.
5. **Result**　Run once and expand this section to inspect the completed string before encoding it.

</details>

## Read Prompt Files

Use one path per line. Put two files in a known order, select the first and set the next action under **Selection**. Check `prompt` after each run.

[![Read Prompt Files with numbered notes for Stop at end, File paths, Selection](../images/controls/read-prompt-files.webp)](../images/controls/read-prompt-files.webp)

<details>
<summary>Read the numbered notes for Read Prompt Files</summary>

1. **Stop at end**　Use this when stepping through a finite set and you want to stop at the last entry.
2. **File paths**　Add paths in prompt order. Blank prompt lines are ignored.
3. **Selection**　Choose the index and what happens after a run. Recycle restores the last index and fixes the selection.

</details>

[↑ Prompts and review](#prompts-and-review)　·　[All node previews](../Visual_Tour.md)　·　[Next · Wireless routing →](Routing.md)
