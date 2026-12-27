# Sampler controls

[All node previews](../Visual_Tour.md)　/　[Node catalog](../Nodes.md)　/　[Render the poster](../tours/Models.md)

The samplers accept different inputs. Check the sockets before swapping one into [the poster example](../../workflows/generate.json).

[KSampler Pipe](#ksampler-pipe) · [Smart Sampler Settings](#smart-sampler-settings) · [KSampler Advanced](#ksampler-advanced) · [KSampler (Kargim)](#ksampler-kargim) · [MiniMax H3 Scheduled Sol Attention Patch](#minimax-h3-scheduled-sol-attention-patch)

## KSampler Pipe

Follow the model from [Smart Model Loader](Models.md#smart-model-loader). For the six-step Lightning example, keep **Use pipe settings** off. Use settings appropriate for your own checkpoint.

[![KSampler Pipe with numbered notes for Inputs and outputs, Use pipe settings, Steps, CFG and denoise, Repeat a result, Preview](../images/controls/ksampler-pipe.webp)](../images/controls/ksampler-pipe.webp)

<details>
<summary>Read the numbered notes for KSampler Pipe</summary>

1. **Inputs and outputs**　Wire the model pipe and both conditioning inputs. This run starts with an empty latent.
2. **Use pipe settings**　Enable this to read sampling settings from the pipe. Here the local controls set the values.
3. **Steps, CFG and denoise**　The print uses six steps, CFG 2 and denoise 1. Reduce denoise to retain more of a starting image.
4. **Repeat a result**　Pin the seed to compare settings. The recycle button recalls the last queued seed.
5. **Preview**　Inspect the decoded image here. Connect the image output to Save Images to keep a copy.

</details>

## Smart Sampler Settings

Share one set of sampling choices across branches. Check which fields each receiving node reads before sharing the pipe.

[![Smart Sampler Settings with numbered notes for Include, Sampler and scheduler, Denoise, Seed](../images/controls/smart-sampler-settings.webp)](../images/controls/smart-sampler-settings.webp)

<details>
<summary>Read the numbered notes for Smart Sampler Settings</summary>

1. **Include**　Select the fields you want in the pipe. Leave a field off to let the receiving sampler supply it.
2. **Sampler and scheduler**　Choose a pair supported by the model. The example uses Euler and the simple schedule.
3. **Denoise**　A full pass uses 1 here. Lower the value for a gentler change to an existing latent.
4. **Seed**　Enable Seed above to share a value. Keep it fixed while comparing just the noise strength.

</details>

## KSampler Advanced

Start with a single stage and keep the seed fixed. Enable **Two-stage** to inspect what changes on the second pass. These two schedules have independent step numbers.

[![KSampler Advanced with numbered notes for Options, Stage 1, Latent upscale, Stage 2 model, Stage 2 range, Seed](../images/controls/ksampler-advanced.webp)](../images/controls/ksampler-advanced.webp)

<details>
<summary>Read the numbered notes for KSampler Advanced</summary>

1. **Options**　Enable Two-stage for a second pass and Latent upscale to change size between passes.
2. **Stage 1**　This schedule has 16 steps. It starts at 0 and stops at 12, leaving some noise for the next pass.
3. **Latent upscale**　The intermediate latent doubles in size with bicubic interpolation. Check memory use before increasing the scale.
4. **Stage 2 model**　The second pass uses model_2 when supplied. Otherwise it reuses the first model.
5. **Stage 2 range**　This pass starts at 9 on its own 25-step schedule and finishes at 25. Check both endpoints after changing Steps.
6. **Seed**　Open Seed to inspect how the two stages choose their noise. Keep both repeatable for comparisons.

</details>

## KSampler (Kargim)

Use the individual sockets to replace just one part of a pipe. For example, connect a new latent directly and keep the model and VAE from the pipe. [See the precedence rules](../Workflows.md#ksampler-kargim).

[![KSampler (Kargim) with numbered notes for Direct connections, Allow overwrite, Tiled decode, Seed actions](../images/controls/ksampler-kargim.webp)](../images/controls/ksampler-kargim.webp)

<details>
<summary>Read the numbered notes for KSampler (Kargim)</summary>

1. **Direct connections**　A wired value wins over the matching pipe field. The outputs expose the resolved values individually.
2. **Allow overwrite**　Enable this to inherit available sampler settings and seed from the pipe.
3. **Tiled decode**　Decode in smaller pieces when a full image puts too much pressure on memory.
4. **Seed actions**　Randomize every run, pick a new fixed number or recover the last queued seed with the three buttons.

</details>

## MiniMax H3 Scheduled Sol Attention Patch

Place this on the **MODEL** link after adapters in a compatible H3 graph. Use one H3 attention patch at a time. [Check the hardware and backend requirements](../Workflows.md#sol-attn-and-minimax-h3).

[![MiniMax H3 Scheduled Sol Attention Patch with numbered notes for Inspect the schedule, Baseline, Tau endpoints, Dense fraction](../images/controls/minimax-h3-scheduled-sol-attention-patch.webp)](../images/controls/minimax-h3-scheduled-sol-attention-patch.webp)

<details>
<summary>Read the numbered notes for MiniMax H3 Scheduled Sol Attention Patch</summary>

1. **Inspect the schedule**　Connect tau_graph to Preview Image to see how tau changes through sampling.
2. **Baseline**　With enabled off, queue a short comparison. Turn it on and keep seed and dimensions fixed.
3. **Tau endpoints**　Set the starting and ending values. Curve controls how tau moves between them as sigma decreases.
4. **Dense fraction**　Use 0.2 to keep the previous attention backend for the first fifth of the sigma range.

</details>

[↑ Sampler controls](#sampler-controls)　·　[All node previews](../Visual_Tour.md)　·　[Next · Smart LM, detection and masks →](Vision.md)
