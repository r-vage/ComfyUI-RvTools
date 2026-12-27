# 04　From a prompt card to a travel poster

[← Wireless routing](Routing.md)　/　[All walkthroughs](README.md)　/　[Next · Vision →](Vision.md)

**Node previews**　[Models and adapters](../panels/Models.md) · [Sampling](../panels/Sampling.md)

## Render the poster

Open [generate.json](../../workflows/generate.json) and run it as saved. The right-hand preview typesets the prompt on a blue card. Edit **String Multiline** and check the wording there first.

| [Smart Model Loader](../images/model.webp) | [KSampler Pipe](../images/sampling.webp) |
|:---|:---|
| ![Checkpoint mode with baked CLIP and VAE selected](../images/model.webp) | ![Sampler showing the six-step lighthouse result, seed and schedule](../images/sampling.webp) |
| **1.** Put an SDXL checkpoint with included CLIP and VAE in `models/checkpoints/`. Refresh the list, select **Checkpoint** and choose the file. Leave **CLIP** and **VAE** included and set to **Baked**. | **2.** Set steps and CFG for your checkpoint. Enable **KSampler Pipe** on **Fast Mode Toggle**, then run. Look for an image in the sampler and in the final preview. |

The screenshot uses DreamShaper XL Lightning DPM SDE. The JSON leaves the checkpoint empty so you can select a local file. Try these starting points and follow your checkpoint's recommended settings.

| Model | Steps | CFG | What stays fixed |
|---|---:|---:|---|
| SDXL Lightning used here | 6 | 2 | `dpmpp_sde`, `karras`, denoise 1 |
| Standard SDXL | 24 | 6 | 768 × 512 latent, seed 2085 |

![Full graph showing the prompt card above the model, conditioning and sampler branch](../images/generate.webp)

**Trace one queue.** Smart Model Loader builds the pipe. **IO Checkpoint Loader** exposes its CLIP for **CLIP Text Encode (Advanced)**. The encoded prompt goes to positive conditioning and a copy passes through **Conditioning Zero Out** for the negative input. **Empty Latent Image** supplies the dimensions. The sampler reads the model and VAE from the pipe and decodes the result.

**Any Multi-Switch** prefers the sampler image on `any_1`. Mute the sampler to bring the card back on `any_2`. If the card persists, check the toggle first. To keep the image, connect **Save Images** to the switch.

## Keep one variable fixed

Leave **Use pipe settings** off to work with the local sampler controls in this example. Pin a seed, change just one word, then run again. Click ♻️ to return to the last queued seed. Save a loader preset after resolving the local files so you can use the same components in another graph.

| [CLIP Loader](../images/clip.webp) | [LoRA Stack](../images/stack.webp) |
|:---|:---|
| ![CLIP Loader with encoder family and add-encoder controls](../images/clip.webp) | ![LoRA Stack with model and CLIP options](../images/stack.webp) |
| For a model with separate text encoders, choose the correct family and add its required files. Send `clip` to the encoder. | Add a compatible adapter. Connect `lora_stack` and the model or CLIP to **LoRA Stack Apply**. Use its updated outputs for that branch. |

## Other ways to sample

These are separate nodes you can add to a copy of the example. Match each socket before replacing the sampler.

| [KSampler Advanced](../images/advanced.webp) | [KSampler (Kargim)](../images/kargim.webp) |
|:---|:---|
| ![KSampler Advanced showing a latent setup and two collapsible stages](../images/advanced.webp) | ![Kargim sampler with seven inputs, seven outputs and the three seed controls](../images/kargim.webp) |
| Start with a single stage. For a second pass, inspect the start and stop steps in both stages. Disable **Decode** when another node will handle the latent. | Connect the pipe or individual sockets. Direct links take precedence. **allow_overwrite** accepts available settings from the pipe. [See the precedence rules](../Workflows.md#ksampler-kargim). |

## Compare a video model patch

| Scheduled attention | How to compare it |
|:---|:---|
| ![MiniMax H3 Scheduled Sol Attention Patch with start and end tau and a curve](../images/patch.webp) | In a compatible **MiniMax H3** graph, place the patch on the **MODEL** link after loading and applying adapters. Queue a short baseline with **enabled** off. Enable the patch, leave the seed and frame count alone and inspect the schedule and output.<br><br>This needs [compatible GPU dependencies](../Installation.md#optional-features). [Check the H3 patch guide](../Workflows.md#sol-attn-and-minimax-h3) before changing the schedule. |

[Save the lighthouse image](../images/lighthouse.webp)　·　[Next · Read and locate text with Florence →](Vision.md)
