# Install and check RvTools

[Home](../README.md)　/　[Windows portable](../README.md#windows-portable)　/　[Whisper and Qwen3](Lyric_Captions.md)　/　[Example files](../workflows/README.md)　/　[Theme](Node_Design.md)　/　[Troubleshooting](#troubleshooting)

| What do you want to try? | What to have ready |
|---|---|
| [First queue](../workflows/image.json) | A working ComfyUI installation and the pack's Python dependencies. The example creates the picture itself. |
| [Wireless controls](tours/Routing.md) | ComfyUI-KJNodes for **Set** and **Get**. |
| [Generate a poster](tours/Models.md) | An SDXL checkpoint with CLIP and VAE under `models/checkpoints/`. |
| [Describe or detect](tours/Vision.md) | Florence-2-large-ft. First use can download it to `models/LLM/`. |
| [Make a photo series](tours/CharacterStudio.md#try-three-shots) | Bring a portrait and an outfit. For rendering, choose Qwen Image 2.1, a compatible text encoder and VAE in Smart Model Loader. |
| [Preview a cut in Timeline Creator](tours/Timeline.md) | [timeline.json](../workflows/timeline.json) supplies three title cards. Play the six-second cut without model weights. Add your own recording for sound. |
| [Compare takes in Video Timeline Studio](tours/VideoTimelineStudio.md) | Use the [lighthouse picture](images/lighthouse.webp) and three prompts for a model-free preview. To render, choose a [supported family](tours/VideoTimelineStudio.md#choose-a-render-family) and its matching models. |
| [Transcribe audio](Lyric_Captions.md#setup) | Manually place the five verified Whisper large-v3 files in `models/whisper/large-v3/` (about 3.1 GB). |
| [Compare word timing](Lyric_Captions.md#optional-qwen3-word-timing) | The optional Qwen3 ForcedAligner downloads on first use (about 1.85 GB). |

## Environment

Use Python 3.11 or newer and PyTorch 2.6 or newer for your device. Run the commands with the same Python executable that launches ComfyUI. A portable installation usually has its own interpreter.

[requirements.txt](../requirements.txt) installs the Python dependencies for the whole pack. Check compatibility with other nodes sharing this environment before installing.

| Component | What the requirements file installs |
|---|---|
| Media and scene detection | `av>=18.1.1,<19`, `scenedetect>=0.7.2,<0.8`, OpenCV and SoundCard |
| Transcription and captions | `stable-ts==2.19.1`, `faster-whisper>=1.2.1,<2` and fonttools |
| Smart LM, vision and Qwen3 alignment | `transformers[accelerate]==5.20.2`, `huggingface_hub>=1.31.0,<2` and supporting packages. llama-cpp-python and bitsandbytes may need platform-specific builds. |
| Detection and Detailer | Ultralytics, PyMatting and SAM 2. Install Git first so pip can fetch the pinned SAM 2 revision. |

### Install the pack

From your ComfyUI directory, clone the pack once. If it is already present, start with the second command. For Windows portable, use the [bundled Python commands](../README.md#windows-portable).

```sh
git clone --config core.autocrlf=false https://github.com/r-vage/ComfyUI-RvTools.git custom_nodes/ComfyUI-RvTools
python -m pip install -r custom_nodes/ComfyUI-RvTools/requirements.txt
python -m pip check
```

### Verify a first run

1. Restart ComfyUI and look for `[RvTools] Version: 3.0.0` in the console. Refresh the browser to load the frontend from `js/`.
2. Drag [seed.json](../workflows/seed.json) onto the canvas. Click **Run** and check for `2085` and the ferry description.
3. Try [image.json](../workflows/image.json) for an image result or choose from [all nine examples](../workflows/README.md).

![The two Show Any outputs on the first seed example](images/seed.webp)

The examples were checked with ComfyUI 0.48.0, frontend 1.61.13 and Python 3.12 in both classic canvas and Nodes 2.0.

## Optional features

| Feature | Setup |
|---|---|
| Cross-graph variables | Install and enable ComfyUI-KJNodes. Use its Set and Get for single values. Both RvTools getters remain available without KJNodes and explain the missing provider. |
| Video guidance | Install comfyui_controlnet_aux for the AIO preprocessor catalog. Built-in Canny works without it. BiRefNet can download weights for background removal. |
| Vocal separation in Creator | For [Isolate vocals](Workflows.md#use-the-voice-from-a-song-for-lip-sync), enable ComfyUI-MelBandRoFormer and put `MelBandRoformer_fp16.safetensors` under `models/diffusion_models/`. |
| Character workflows | For [Character Studio](panels/CharacterStudio.md), use a ComfyUI version with `TextEncodeQwenImage21`. A face detector is optional for manual crops. Choose a vision model for Smart LM descriptions. |
| Detailer and detection | Install the model weights for your chosen detector or segmenter separately. |
| Local language and vision engines | Install the ModelScope client if you use that provider. |
| [Qwen3 word timing](Lyric_Captions.md#optional-qwen3-word-timing) | Select **Qwen3 · compare only** for a first comparison. Japanese requires `nagisa` and Korean requires `soynlp`. |
| Accelerated loaders | Use a Nunchaku build matching your Python, PyTorch and device. Install TensorRT only for TensorRT video upscaling. Native vLLM requires a compatible runtime. |
| Nunchaku PuLID | Use a FLUX-capable Nunchaku build with PuLID, InsightFace, FaceXLib and a compatible ONNX Runtime provider. Put PuLID FLUX safetensors under `models/pulid/` and the EVA CLIP checkpoint under `models/text_encoders/` or `models/clip/`. |
| Sol-Attn and H3 fusion | Use CUDA-enabled PyTorch with a compatible NVIDIA GPU and Triton. Linux uses the `attention` extra (`triton>=3.6`). On Windows use a compatible Triton build for your PyTorch installation. H3 needs native MiniMax H3 support in ComfyUI. |
| H3 schedule graph | The `preview` extra supplies Matplotlib. Without it the scheduled patch returns a blank graph. Chunk FeedForward and experimental text modulation work without either extra. |
| Docker language engines | An accessible Docker daemon and a compatible device runtime are required. The provided configuration includes pinned images for vLLM, SGLang, Ollama and llama.cpp. Starting an engine can pull an image and allocate device memory. |
| Audio recording | System Audio Recorder needs an available capture device and OS access. |
| [Lyric captions](Lyric_Captions.md#preview-a-caption) | Use Pillow with RAQM and a font in `models/fonts/` that covers your text. Use Whisper for automatic transcription or supply matching corrected timing. |

The registry describes available models. The pack ships without weights, container images or recordings.

### PuLID and attention requirements

PuLID uses `models/insightface/models/antelopev2/` and `models/facexlib/`. Dependencies may download missing face models on first use. The standard EVA CLIP `.pt` checkpoint requires **Allow Legacy Model Formats** in RvTools settings. That setting applies to other model loaders too. Leave it off unless the local administrator trusts the selected checkpoints.

The [Sol-Attn patches](Workflows.md#sol-attn-and-minimax-h3) are bundled. On Linux, check the matching environment with `python -m pip show torch triton matplotlib` before changing GPU dependencies. The Triton build must provide `triton.tools.tensor_descriptor` for sparse attention. Sol dispatch supports SM86, SM89, SM90, SM100, SM120 and SM121. A first call can take longer while Triton compiles kernels. The standalone ComfyUI-sol-attn package is optional and its saved nodes have separate IDs.

## Configure a new installation

1. Open **Settings → RvTools**. Open **Appearance** and choose [Ocean, Midnight or a custom design](Node_Design.md). **Reset RvTools node colors** reapplies the design to the current graph. Check the regular-node and group options before enabling broader recoloring.
2. Place checkpoints, diffusion models, CLIP encoders, VAEs, LoRAs and upscalers in the corresponding ComfyUI model folders. The default language model path is `LLM` under the model root. Edit it in the language settings as needed.
3. For gated downloads use the Hugging Face or ModelScope token controls, or set `HF_TOKEN` or `MODELSCOPE_API_TOKEN` in the server environment. The Hugging Face resolver also recognizes the Hub login. The CivitAI key is configured in the model settings. RvTools shares provider credentials across its loaders. Configuration responses expose status, and credential fields are write-only.
4. Open [RvTools Download Manager](panels/Downloads.md) to choose individual files, review destinations and start transfers. Enable legacy model formats only when you have reviewed the selected sources.
5. Open [RvTools Manager (Beta)](panels/Registry.md) to register or verify Smart LM and Smart Detection models and check Docker images. Keep the default loopback Docker binding for a local setup. Multi-user servers restrict global mutations to loopback clients.

### Reuse existing downloads

If you already downloaded Florence or another pinned model with SmartLLM Nova, keep the full model folder, including its hidden `.sml-provenance.json` and the `.sha256` files next to the weights. RvTools can use matching records offline. A local `.rvtools-provenance.json` takes precedence. Missing or changed files can trigger a fresh check with the provider.

For diffusion models and components, keep each `<filename>.eclipse.json` beside its weight file. RvTools reads the expected hash and provider from that file when `<filename>.rvtools.json` is absent. **Verify** still compares the actual model digest with the expected hash. Use the loader's rename control to keep these records attached to the model.

## Files and updates

The [clone command](#install-the-pack) disables automatic line ending conversion for this checkout. This preserves the exact bytes verified by the bundled resource checksums. If you develop in a running installation, use `.git/info/exclude` to keep the following local files out of commits.

| Local file or directory | Purpose |
|---|---|
| `config.json` | Log level, theme, interface options, `models`, `llm` and `credentials` sections |
| `docker_config.json` | Backend images, ports, bind address, timeouts and memory settings |
| `templates/`, `presets/` | Model templates and sampler presets |
| `registry/`, `tasks/` | Model catalog, user model definitions and editable task instructions |
| `prompts/`, `patterns/`, `styles/`, `wildcards/` | Prompt resources, filtering, styles and random choices |
| `themes/`, `themes/custom/` | Installed palettes and user designs |
| `.installed.json`, `.locks/` | Local installation checksums and coordination between writers |

Stop ComfyUI and back up your local files before updating the checkout. Restart to install new defaults. An unchanged resource can follow an updated bundled copy. Locally edited resources and deliberate deletions are preserved. Existing configuration files are never replaced during a default update. To restore one resource manually, copy its corresponding `.defaults/` example to the matching local path and remove the final `.example` suffix. Keep private settings, provider keys, model data and download histories out of commits.

## Troubleshooting

| Symptom | First check |
|---|---|
| RvTools is absent from search | Find the first import error in the startup log. Confirm that the interpreter running ComfyUI has the packages you installed. |
| pip reports conflicting versions | Run `python -m pip check` with ComfyUI’s Python. Compare the packages named in the output with [the pinned requirements](../requirements.txt). Use separate environments for packs with incompatible pins. |
| Missing or unverified audio model | Check [the exact Whisper and Qwen3 revisions and paths](Lyric_Captions.md#troubleshooting). Whisper needs a manual download. |
| A node shows raw configuration or stale controls | Restart the backend, hard-refresh the browser, then reopen the JSON. |
| Load Video or Load Image Timeline is missing in an older workflow | Scan the saved JSON with [Workflow Migrator](Workflows.md#what-gets-converted). For loaders marked for manual review, [connect the pipe nodes](Visual_Tour.md#media-loaders) on a copy. |
| An old reference, sheet or shot planning node is missing | [Rebuild the character steps](Workflows.md#character-datasets) on a copy with Character Studio. For Image Snapback, use ComfyUI’s **Ideogram 4.6 Snapback**. |
| Only Set and Get are missing | Enable KJNodes for [wireless.json](../workflows/wireless.json) and [studio.json](../workflows/studio.json). |
| The prompt appears as a picture | This is the first result of [generate.json](../workflows/generate.json). Choose a local checkpoint and enable the sampler. |
| Florence produces an empty box | Check the active source preview and the right-hand toggle. For a model error, check the selected family, folder, backend, download status and available memory. |
| The video stops at Creator | Use **Play** inside the editor. In a longer graph, click **Continue** or queue again without edits. [Compare the review controls](tours/Timeline.md#change-a-cut). |

[Choose a workflow →](../workflows/README.md)
