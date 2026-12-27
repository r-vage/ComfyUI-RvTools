# Registry Manager

[Visual tour](../Visual_Tour.md#model-managers)　/　[Smart LM and detection](Vision.md)　/　[Download Manager](Downloads.md)

Open **RvTools → Open RvTools Manager (Beta)** or click the database icon in the sidebar. In [Smart LM Loader](Vision.md#smart-lm-loader) and [Smart Detection](Vision.md#smart-detection-pipe), expand **Model** and click **Registry…** to reach the same window.

Use **Models** for model definitions and their local files. **Docker Images** manages the runtimes for container backends. To change the instructions that a model follows, open the [task editor](Vision.md#smart-lm-task-editor) in the loader.

[Find a model](#find-and-check-a-model) · [Use a local model](#register-an-existing-local-model) · [Choose a GGUF](#choose-a-gguf-variant) · [Check Docker](#check-docker-runtimes)

## Find and check a model

Filter **Models** by `Florence` and select **Florence-2-large-ft**, the model used in the [sign examples](../tours/Vision.md). The row shows `curated · missing` on this fresh installation. RvTools knows the model definition, but the weights are absent.

[![RvTools Manager (Beta) filtered to Florence with Florence-2-large-ft selected and its source and revision visible](../images/controls/registry-models.webp)](../images/controls/registry-models.webp)

<details>
<summary>Read the numbered notes for registry entries</summary>

1. **Filter the registry**　Search by model name, backend or family. Each result shows its origin and local file status.
2. **Identify the entry**　Check the registry name and backend. Below, Source shows the repository and revision for this entry.
3. **New Model**　Create a separate entry for a different backend. An existing entry keeps its backend.
4. **Inspect and save**　Inspect checks the form and resolves the source. Save Entry stores the configuration. Neither fetches weights.
5. **Download and verify**　Download uses the saved entry. Verify Local Files checks the files already on disk.
6. **Two removal options**　Delete Local Files keeps the entry. Remove Registry Entry keeps the files. Check the selected model first.

</details>

For an existing entry, check **Source** and **Revision**. Use **Download** if you need the weights or **Verify Local Files** if you already have them. After editing a definition, click **Inspect**, check the status below the form and use **Save Entry**. File actions and removal stay disabled while you have unsaved edits. Select the entry again to discard those edits.

| Action | What remains |
|---|---|
| **Delete Local Files** | The registry entry remains available. A later use may require another download. |
| **Remove Registry Entry** | The local files remain on disk. Workflows that selected that entry may need another model selection. |

Both actions ask for confirmation. Check the model name and variant before proceeding. For folder-based models such as Transformers, **Delete Local Files** removes the model folder and its contents. Use **Remove Registry Entry** to keep the files.

## Register an existing local model

Click **New Model** and enter a distinct **Registry name**. For this example, assume a complete Florence model is already in `LLM/NorthPier/Caption`. With `LLM` configured as the language model folder, enter only `NorthPier/Caption` in the path field.

[![The New Model form using the Transformers backend and a relative path under the configured LLM folder](../images/controls/registry-local.webp)](../images/controls/registry-local.webp)

<details>
<summary>Read the numbered notes for local models</summary>

1. **Name and backend**　Give the model a distinct name and choose its runtime before saving. This example uses transformers.
2. **Family and vision**　Match the family to the model. Enable Vision-capable model only if it can accept pictures.
3. **Use local files**　Tick Use an existing local model only to replace the repository fields with a local path.
4. **Relative path**　Enter the location inside the configured LLM folder. The example folder is NorthPier/Caption.

</details>

1. Choose the backend and family, then enable **Use an existing local model only**. Enter the existing folder or model file relative to the configured LLM folder.
2. Click **Inspect**. A validated path confirms that the location exists. Test the model with a suitable task before relying on it in a longer workflow.
3. Click **Save Entry**. Filter by your new name to find it again. **Download** stays disabled for local-only entries.

**Verify a local model**　If a file has no recorded hash, expand **Integrity**. Enter the publisher’s trusted SHA-256 values, one `filename=digest` per line. Use the filename for a single file or paths relative to the model folder. Include all weight files and any required vision projector. Save the entry and click **Verify Local Files**. Local-only checks run offline.

For a **YOLO** entry, set the checkpoint filename and choose `bbox` or `segm`. RvTools checks the matching Ultralytics folder, so the two categories can use the same filename. **Ollama** manages its own model store and uses the model name and tag.

## Choose a GGUF variant

Filter for `Qwen2.5-VL-3B-Instruct-GGUF` and expand **Files & runtime**. Collapse **Model** or **Source** if you need more room. For a custom entry, compare the actual source filenames with the pattern before saving.

[![Files and runtime settings for a Qwen GGUF model with Q4_K_M selected and a separate vision projector](../images/controls/registry-gguf.webp)](../images/controls/registry-gguf.webp)

<details>
<summary>Read the numbered notes for GGUF variants</summary>

1. **File pattern**　Use the exact filename pattern from the repository. The chosen variant replaces `{quant}` in that filename.
2. **Vision projector**　If the vision model needs a separate projector, enter the matching mmproj filename here.
3. **File quantization**　Select one variant for download, verification or deletion. Installed variants are marked in the list. This example uses Q4_K_M.
4. **Available variants**　List the quantizations the source actually offers, separated by commas. Save list changes before downloading.

</details>

Here `Q4_K_M` turns `Qwen2.5-VL-3B-Instruct-{quant}.gguf` into `Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf`. The vision projector has its own filename. Check that the selected variant and its matching projector are both available at the chosen revision.

**Delete Local Files** removes the selected GGUF and its hash sidecar. Other variants and the shared projector stay on disk. For a local-only entry pointing directly to a GGUF file, the file determines the variant.

## Check Docker runtimes

Open **Docker Images** if your selected backend runs in a container. Choose the **Image platform** and click **Refresh** to check the engine and runtime cards. This example uses simulated Docker status to show the controls for installed and missing images.

[![Example Docker Engine status above managed images for vLLM, SGLang, Ollama and llama.cpp](../images/controls/registry-docker.webp)](../images/controls/registry-docker.webp)

<details>
<summary>Read the numbered notes for Docker Images</summary>

1. **Image platform**　Auto-detect uses the detected hardware. Choose a specific platform to see its available runtimes.
2. **Docker Engine**　Check whether ComfyUI can reach the daemon. Open System & GPU details to diagnose setup problems.
3. **Install and select**　For Ollama, choose a runtime version. Install & Select saves the version for the next start.
4. **Update or repair**　Pull the configured runtime image again. The selected image version stays pinned.
5. **Stop or remove**　Stop ends managed containers. Remove deletes an unused runtime image. Model weights stay separate.

</details>

If **Setup required** appears, expand **System & GPU details**. The engine must be accessible to ComfyUI before the image actions become available. **Install** fetches a runtime image for the selected backend. Return to **Models** to manage the weights.

For Ollama, **Install & Select** applies the version on the next managed container start. **Stop** acts on RvTools-managed containers for the backend. **Remove** is blocked while a container still uses the image.

[↑ Registry Manager](#registry-manager)　·　[Optional backends](../Installation.md#optional-features)　·　[Try the sign examples →](../tours/Vision.md)
