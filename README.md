# ComfyUI RvTools

[![RvTools for ComfyUI. A hammer strikes glowing steel on an anvil.](Readme/images/forge-banner-v4.webp)](Readme/Visual_Tour.md)

**[Install and requirements](#install)　·　[Whisper and Qwen3](#whisper-and-qwen3-setup)　·　[Migrate workflows](Readme/Workflows.md#converting-older-workflows)　·　[Examples](#try-it-in-one-queue)　·　[Visual tour](Readme/Visual_Tour.md)　·　[Walkthroughs](Readme/tours/README.md)　·　[Nodes](Readme/Nodes.md)　·　[Wiring](Readme/Workflows.md)**

RvTools includes 208 nodes for ComfyUI. Build a photo series with [Character Studio](Readme/tours/CharacterStudio.md), render and compare takes in [Video Timeline Studio](Readme/tours/VideoTimelineStudio.md), preview a cut in [Video Timeline Creator](Readme/tours/Timeline.md), or try one of nine example graphs that follow a night ferry from its departure sign to the open sea.

[![ComfyUI](https://img.shields.io/badge/tested-ComfyUI%200.50.0-orange)](https://github.com/comfyanonymous/ComfyUI)
[![Platform](https://img.shields.io/badge/tested-Linux%20Mint%2022.3-blue)](https://linuxmint.com/)
[![GPU](https://img.shields.io/badge/tested-RTX%204070%20Ti%20SUPER%20(SM89)-76b900)](https://www.nvidia.com/)
[![License](https://img.shields.io/badge/License-Apache%202.0-green)](LICENSE)

> ⚠️
> **Migrate older workflows before running them.** Workflows from RvTools v2, Rvaged, Eclipse, Smart Model Loader and SmartLLM can use older sockets or settings, even when node names look the same.
>
> Open [**Workflow Migrator (migrate.json)**](workflows/migrate.json) in ComfyUI. Use **Choose files** or **Choose folder** to scan without queuing or changing the originals. Review the proposed replacements and connections, then download converted copies or use **Back up & update** for **Ready** files. The migrator saves originals in a separate `RvTools Backups` folder.
>
> The original **Load Video** and **Load Image Timeline** nodes are retired. Scan the saved JSON before opening it. Workflow Migrator can reconnect supported versions to the [new pipe editors](Readme/Visual_Tour.md#media-loaders).
>
> Check model, task and widget settings before queuing. [See supported conversions, manual steps and how to restore a backup](Readme/Workflows.md#converting-older-workflows).

## Meet the editors

| [Video Timeline Studio · Plan a cut](Readme/tours/VideoTimelineStudio.md#build-three-shots) | [Video Timeline Studio · Compare takes](Readme/Visual_Tour.md#video-timeline-studio) |
|:---|:---|
| [![Shot 2 of a six-second edit with its prompt, reference and three planned render parts](Readme/images/video-timeline-studio-prompts.webp)](Readme/images/video-timeline-studio-prompts.webp) | [![Studio compares the wide harbour shot on the left with a closer lighthouse take on the right](Readme/images/video-timeline-studio.webp)](Readme/images/video-timeline-studio.webp) |
| Drop in pictures, footage or recordings. Build shots, edit prompts and check timing before loading a model. [Try the North Pier walkthrough →](Readme/tours/VideoTimelineStudio.md) | Render a part again, check the join and send the chosen takes to your saver. [Connect the three nodes →](Readme/panels/VideoTimelineStudio.md#connect-a-graph) |

Studio supports **MiniMax H3, LTX and Wan**, including guided video and lip-sync workflows. [Choose a render family](Readme/tours/VideoTimelineStudio.md#choose-a-render-family) or [reopen a saved project](Readme/panels/VideoTimelineStudio.md#return-to-a-project).

| [Character Studio](Readme/panels/CharacterStudio.md) | [Video Timeline Creator](Readme/panels/Timeline.md) |
|:---|:---|
| [![Compare two takes of a seated wave in Character Studio](Readme/images/character-studio.webp)](Readme/panels/CharacterStudio.md#generation-and-output) | [![Video Timeline Creator at frame 48 with the second shot selected and the full timeline below](Readme/images/creator.webp)](Readme/panels/Timeline.md#video-timeline-creator-pipe) |
| Approve a face and an outfit, change a pose and pick the versions to send downstream. [Build a Qwen Image 2.1 photo series →](Readme/tours/CharacterStudio.md) | Play four shots, move a cut and keep one prompt open while watching the next shot. [Try the six-second example without a model →](Readme/tours/Timeline.md) |

| [Load Video (Pipe)](Readme/panels/Video.md#load-video) | [Load Image Timeline (Pipe)](Readme/panels/Video.md#load-image-timeline) |
|:---|:---|
| [![Load Video shows a wide ferry clip and the next portrait clip at their original proportions in Blend](Readme/images/playlist.webp)](Readme/panels/Video.md#load-video) | [![A square crop guide frames the lighthouse while the strip shows full portrait, landscape and square sources](Readme/images/load-image-timeline.webp)](Readme/panels/Video.md#load-image-timeline) |
| See the full frame of each clip, trim it and check the joined video. [Connect the video nodes →](Readme/panels/Video.md#load-video) | Keep the original framing visible in the strip while adjusting the output crop. [Connect the image nodes →](Readme/panels/Video.md#load-image-timeline) |

Use **Expand** in any of these editors for a larger workspace. The pictures above use [Midnight](Readme/Node_Design.md). New installations start with Ocean.

## Install

Start with a working ComfyUI installation, **Python 3.11+**, **PyTorch 2.6+** for your device and **Git** on your PATH. The [requirements file](requirements.txt) uses Git to install SAM 2, even if you already have the pack.

The same file installs the Python packages for detection, Smart LM, Whisper and Qwen3. Model weights are separate. If you share Python with other packs, [check the version requirements](Readme/Installation.md#environment) first. RvTools pins `transformers==5.20.2` and requires `huggingface_hub>=1.31.0,<2`.

**Use the Python that runs ComfyUI.** Stop ComfyUI and choose one set of commands below. If RvTools is already in `custom_nodes`, skip the clone and run the two pip commands.

### Standard installation

Activate ComfyUI’s Python environment. Run these commands in the ComfyUI folder containing `main.py`.

```sh
git clone --config core.autocrlf=false https://github.com/r-vage/ComfyUI-RvTools.git custom_nodes/ComfyUI-RvTools
python -m pip install -r custom_nodes/ComfyUI-RvTools/requirements.txt
python -m pip check
```

### Windows portable

Open PowerShell in the portable folder that contains both `python_embeded` and `ComfyUI`.

```powershell
git clone --config core.autocrlf=false https://github.com/r-vage/ComfyUI-RvTools.git .\ComfyUI\custom_nodes\ComfyUI-RvTools
.\python_embeded\python.exe -s -m pip install -r .\ComfyUI\custom_nodes\ComfyUI-RvTools\requirements.txt
.\python_embeded\python.exe -s -m pip check
```

### Check the install

Review any conflicts reported by `pip check`. Restart ComfyUI, refresh the browser and search for `Seed [RvTools]`. Run [image.json](workflows/image.json) to see a sign in Image Comparer without downloading any models. New installs use [Ocean](Readme/Node_Design.md).

[Optional features and model folders](Readme/Installation.md#optional-features) · [Provider credentials](Readme/Installation.md#configure-a-new-installation) · [Installation problems](Readme/Installation.md#troubleshooting)

## Whisper and Qwen3 setup

[Transcribe Audio](Readme/panels/Audio.md#transcribe-audio) uses **Whisper large-v3** to recognize speech or singing. **Qwen3** can refine the word timings. Both can run on CPU. The main requirements file already includes `stable-ts==2.19.1`, `faster-whisper>=1.2.1,<2` and native Qwen3 support.

### Install Whisper manually

Download `model.bin`, `config.json`, `tokenizer.json`, `vocabulary.json` and `preprocessor_config.json` from the [supported faster-whisper-large-v3 revision](https://huggingface.co/Systran/faster-whisper-large-v3/tree/edaa852ec7e145841d8ffdb056a99866b5f0a478). Place [all five files](Readme/Lyric_Captions.md#get-the-five-whisper-files) directly in **`ComfyUI/models/whisper/large-v3/`**. Allow about 3.1 GB. RvTools verifies each file.

To download them together with the Hugging Face CLI, run this command in the ComfyUI folder containing `main.py`.

```sh
hf download Systran/faster-whisper-large-v3 model.bin config.json tokenizer.json vocabulary.json preprocessor_config.json --revision edaa852ec7e145841d8ffdb056a99866b5f0a478 --local-dir models/whisper/large-v3
```

**Try a short recording.** Connect **Load Audio → audio** to **Transcribe Audio → audio**. Leave **Word timing** on **Whisper** and press **Run**. Read the transcript on the node or connect `srt` to **Show Any** to inspect subtitles.

### Optional Qwen3 word timing

Choose **Qwen3 · compare only** and run again. RvTools downloads missing [Qwen3 ForcedAligner files](https://huggingface.co/Qwen/Qwen3-ForcedAligner-0.6B-hf/tree/c07281df297b9905d24a508279258cccf987a064) into **`ComfyUI/models/qwen3_forced_aligner/Qwen3-ForcedAligner-0.6B-hf/`** on first use (about 1.85 GB). Connect `report` to **Show Any** to compare estimates while keeping Whisper’s timestamps. Choose **Qwen3** to apply valid timings.

For Japanese, run `python -m pip install nagisa`. For Korean, run `python -m pip install soynlp`. Use ComfyUI’s Python or the [Windows portable commands](Readme/Lyric_Captions.md#optional-qwen3-word-timing) and restart after installing either package.

[Offline Qwen3 setup](Readme/Lyric_Captions.md#prepare-qwen3-offline) · [Supported languages](Readme/Lyric_Captions.md#optional-qwen3-word-timing) · [Preview a caption](Readme/Lyric_Captions.md#preview-a-caption) · [Transcription problems](Readme/Lyric_Captions.md#troubleshooting)

## Try it in one queue

Drag [**image.json**](workflows/image.json) from the installed pack onto the canvas and press **Run**. Move across **Image Comparer** to reveal the second line of the sign. Edit the lettering or glow and run again. The fonts come with RvTools.

| Start here | What you get | Extra setup |
|---|---|---|
| [Keep a variation](workflows/seed.json) · [Write three prompts](workflows/text.json) | A repeatable wildcard choice and a list you can review one prompt at a time. | None |
| [Design a sign](workflows/image.json) · [Play the cut](workflows/timeline.json) | A before/after comparison and a six-second movie. | None |
| [Generate a poster](workflows/generate.json) | A prompt card first. Enable the sampler to make the [lighthouse print](Readme/images/lighthouse.webp). | For generation, put an SDXL checkpoint with CLIP and VAE in `models/checkpoints/`. |
| [Read a sign](workflows/smart-lm.json) · [Locate the words](workflows/smart-detection.json) | A sample sign first. Enable Florence to read or mark the text, or bring your own image. | [Florence-2-large-ft](Readme/panels/Registry.md#find-and-check-a-model) can download to `models/LLM/` on first use. |
| [Switch layers](workflows/wireless.json) · [Route an image](workflows/studio.json) | Control optional paths from one place and keep a working fallback. | Install ComfyUI-KJNodes for **Set** and **Get**. |

**Seven examples run with RvTools and core ComfyUI alone.** Every example opens with model execution off. The [example guide](workflows/README.md) shows which switch to turn on and where to see each result.

## Explore the nodes

[**Open the visual tour**](Readme/Visual_Tour.md) for annotated screenshots and numbered instructions. Jump to [Character Studio wiring](Readme/panels/CharacterStudio.md#connect-the-three-nodes), [Video Timeline Studio](Readme/Visual_Tour.md#video-timeline-studio), [Timeline Creator tracks](Readme/panels/Timeline.md#reading-the-tracks), [Smart Model Loader](Readme/panels/Models.md#smart-model-loader), [Smart Detection (Pipe)](Readme/panels/Vision.md#smart-detection-pipe) or [Smart LM Loader](Readme/panels/Vision.md#smart-lm-loader).

Use the [Download Manager](Readme/panels/Downloads.md) to fetch individual checkpoints, VAEs and LoRAs. The [Registry Manager (Beta)](Readme/panels/Registry.md) guide covers Smart LM and Smart Detection models, local files and Docker runtimes.

[![Get All Active wired to Any Multi-Switch with three notes explaining how the fallback works](Readme/images/controls/get-all-active.webp)](Readme/images/controls/get-all-active.webp)

[Read the switch notes](Readme/panels/Routing.md#get-all-active) · [Mode Bridge Set and Fast Mode Toggle](Readme/panels/Routing.md#mode-bridge-set-and-fast-mode-toggle) · [Shared chains](Readme/panels/Routing.md#get-all-active-shared-chain)

## Follow a workflow

| [Models and sampling](Readme/tours/Models.md) | [Smart LM and detection](Readme/tours/Vision.md) |
|:---|:---|
| [![Image generated by the SDXL example](Readme/images/lighthouse.webp)](Readme/tours/Models.md) | [![Smart Detection locating the lighthouse after a new render](Readme/images/studio-result.webp)](Readme/tours/Vision.md) |
| Pick a checkpoint, trace the pipe and control the seed. | Describe the print and [find the lighthouse in a new painting](Readme/tours/Routing.md#compare-the-two-paths). |

[**Prompts**](Readme/tours/Prompts.md) · [**Image tools**](Readme/tours/Images.md) · [**Character Studio**](Readme/tours/CharacterStudio.md) · [**Wireless routing**](Readme/tours/Routing.md) · [**Timeline Creator**](Readme/tours/Timeline.md) · [**Video, audio and captions**](Readme/tours/Media.md) · [**Video Timeline Studio**](Readme/tours/VideoTimelineStudio.md)

[Browse all nine walkthroughs →](Readme/tours/README.md)

## Keep your setup

Keep the pack directory writable. First launch installs editable resources from `.defaults/`. Back up your tasks, presets and local settings before updating. See [files and updates](Readme/Installation.md#files-and-updates) for the full list and [the node catalog](Readme/Nodes.md) for all 206 Python nodes and both frontend getters.

[Changelog](CHANGELOG.md) · [Apache 2.0](LICENSE) · [Attribution](NOTICE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
