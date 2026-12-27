# Models and adapters

[All node previews](../Visual_Tour.md)　/　[Node catalog](../Nodes.md)　/　[Render the poster](../tours/Models.md)

Choose the components that feed your sampler. The example uses an SDXL checkpoint with its own text encoder and decoder.

[Smart Model Loader](#smart-model-loader) · [CLIP Loader](#clip-loader) · [LoRA Stack](#lora-stack) · [Nunchaku PuLID Loader](#nunchaku-pulid-loader)

## Smart Model Loader

In [generate.json](../../workflows/generate.json), pick a local SDXL checkpoint. Connect `pipe` to **IO Checkpoint Loader** to reach CLIP and to **KSampler Pipe** for the model and VAE.

Need a checkpoint? Expand **Source / integrity** under the model field and click **Open in Download Manager**. [Use in caller](Downloads.md#fill-a-loader-field) lets the manager fill that field after verification.

[![Smart Model Loader with numbered notes for Preset, Model Mode, Include, Model, CLIP source](../images/controls/smart-model-loader.webp)](../images/controls/smart-model-loader.webp)

<details>
<summary>Read the numbered notes for Smart Model Loader</summary>

1. **Preset**　Save the combination after choosing the files. Recall it here for the next graph.
2. **Model Mode**　Select Checkpoint for the single SDXL file shown here. Use UNet for a separate diffusion model.
3. **Include**　Turn on CLIP and VAE to send both down the pipe. Leave Sampler off to set steps at the sampler.
4. **Model**　Choose an installed file. The filename in this screenshot is an example.
5. **CLIP source**　Baked uses the encoder from the checkpoint. Choose External for a separate file.

</details>

## CLIP Loader

For a model with separate text encoders, connect `clip` to **CLIP Text Encode (Advanced)**. Check `clip_names` if you need to verify which files the loader used.

[![CLIP Loader with numbered notes for Outputs, Encoder type, Encoder files, Add another encoder](../images/controls/clip-loader.webp)](../images/controls/clip-loader.webp)

<details>
<summary>Read the numbered notes for CLIP Loader</summary>

1. **Outputs**　The top socket carries the encoder. The second gives you its file names.
2. **Encoder type**　Match the family to the diffusion model. The panel shows flux.
3. **Encoder files**　Choose a file for the first row. Keep the required order when using several encoders.
4. **Add another encoder**　Use + Encoder when the model expects another file, then fill the new row.

</details>

## LoRA Stack

Connect `lora_stack` to **LoRA Stack Apply** along with the model or CLIP. Use the updated outputs for sampling or text encoding. A stack on its own only describes the adapters.

[![LoRA Stack with numbered notes for Strength controls, Adapter row, Build a stack](../images/controls/lora-stack.webp)](../images/controls/lora-stack.webp)

<details>
<summary>Read the numbered notes for LoRA Stack</summary>

1. **Strength controls**　Use Model for a single strength. Enable CLIP split to set a separate text encoder strength.
2. **Adapter row**　Choose a compatible LoRA and adjust its strength. Disable the row to compare with the base model.
3. **Build a stack**　Click + LoRA to add the next adapter. The counter shows how many of the 60 rows you have used.

</details>

## Nunchaku PuLID Loader

Use a Nunchaku FLUX model. Feed both loader outputs to **Nunchaku PuLID Apply** and add the reference image there. [Check the optional dependencies](../Workflows.md#nunchaku-pulid-for-flux) before trying this combination.

[![Nunchaku PuLID Loader with numbered notes for Model and pipeline, PuLID file, Face processing](../images/controls/nunchaku-pulid-loader.webp)](../images/controls/nunchaku-pulid-loader.webp)

<details>
<summary>Read the numbered notes for Nunchaku PuLID Loader</summary>

1. **Model and pipeline**　Keep both outputs together. The Apply node needs the prepared model and its PuLID pipeline.
2. **PuLID file**　Choose the PuLID weights for FLUX. The row below selects the EVA CLIP file.
3. **Face processing**　Select CPU if the CUDA face libraries are incompatible. The FLUX model still needs an accelerator.

</details>

[↑ Models and adapters](#models-and-adapters)　·　[All node previews](../Visual_Tour.md)　·　[Next · Sampler controls →](Sampling.md)
