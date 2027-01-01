# Wiring guide

[Home](../README.md)　/　[Example files](../workflows/README.md)　/　[Visual tours](Visual_Tour.md)　/　[Node catalog](Nodes.md)

Start from a JSON file in the middle column for a graph you can queue immediately. The recipes on the right explain how to build on it. For the other recipes, bring your own graph and compatible media or models.

| I want to… | Open this file | Wiring and settings |
|---|---|---|
| Keep a seed or review a list | [seed](../workflows/seed.json) · [text](../workflows/text.json) | [List behavior](#keeping-one-prompt-per-picture) |
| Select, resize and save | [image](../workflows/image.json) | [Images, prompts and folders](#images-prompts-and-folders) |
| Turn optional groups on and off | [wireless](../workflows/wireless.json) · [studio](../workflows/studio.json) | [Routing and controls](#routing-and-controls) |
| Load, condition and sample | [generate](../workflows/generate.json) | [Loader and sampler](#loading-sampling-and-detection) · [Kargim](#ksampler-kargim) |
| Read or locate objects | [smart-lm](../workflows/smart-lm.json) · [smart-detection](../workflows/smart-detection.json) | [Language and vision](#language-video-and-scene-analysis) · [Task editor](#editing-smart-lm-tasks) |
| Make a character photo series | [Start on a blank canvas](panels/CharacterStudio.md#connect-the-three-nodes) | [Character Studio](#character-datasets) · [Three shots and a retake](tours/CharacterStudio.md#try-three-shots) |
| Check shots before generation | [timeline](../workflows/timeline.json) | [Creator](#video-timeline-creator) · [Playback](#watch-the-edit-before-generation) |
| Render parts and compare takes | [Connect Video Timeline Studio](panels/VideoTimelineStudio.md#connect-a-graph) | [Build a six-second edit](tours/VideoTimelineStudio.md) · [Repeat the middle part](tours/VideoTimelineStudio.md#retake-the-middle-part) · [Reopen a project](panels/VideoTimelineStudio.md#return-to-a-project) |

**More recipes**　[Model patches](#sol-attn-and-minimax-h3) · [PuLID](#nunchaku-pulid-for-flux) · [Scene analysis](#video-and-scene-analysis) · [Saved runs](#video-timelines-and-saved-runs) · [Captions](#audio-and-captions)

## Converting older workflows

Open [**migrate.json**](../workflows/migrate.json) in ComfyUI, or add **Workflow Migrator** from **RvTools → Tools**. Only this one node needs to be on the canvas. You can leave the old packs disabled. The tool never queues the workflows you choose.

1. Use **Choose files** for individual JSON files or **Choose folder** for a directory and its subfolders. The browser skips `RvTools Backups` directories and filters by saved node types. Only candidate files go to your ComfyUI host for an in-memory scan. The limit is 16 MiB per file.
2. Select a filename to inspect the proposed connections and manual steps. The counter includes hidden files, while the list and **Save report** show only actionable results and errors. Only **Ready** files start checked. **Review** files with supported changes can be selected for a partial copy in the ZIP. **Skipped** means the file could not be read or processed.
3. Choose **Download ZIP** to get the selected files, a report and byte-for-byte copies of the originals. Extract into a fresh folder. For selections above 512 MiB including backups, download in smaller batches.
4. To update **Ready** files in place, use **Choose folder** in a browser that grants write access. Close other editors of the selected files, click **Back up & update**, then confirm the file count and folder.
5. Reopen each converted file before queuing. Check models, prompts, tasks, widget values, output paths and any third-party nodes. A ready file has passed the wiring checks. The migrator cannot verify your installed models, presets or media. Changes to files on disk do not refresh already-open canvas tabs.

**Restore a batch** by copying the contents of the relevant timestamp folder under `RvTools Backups/` back into the original folder. For example, `shots/intro.json` has its original at `RvTools Backups/<timestamp>/shots/intro.json`. All selected backups are verified before the first update. The tool stops on a write error or a change since the scan. Earlier successful writes remain in place. Keep the backup until you have checked the results, then the whole timestamp folder can be deleted together.

### What gets converted

The migrator reads saved ComfyUI graphs, including subgraphs and early group definitions, and API prompt JSON. It covers reviewed Eclipse Nova, Eclipse Advanced, Smart Model Loader, SmartLLM Nova and Sol-Attn IDs, plus verified signatures from the earlier Eclipse and RvTools packs. **SetNode** and **GetNode** use [ComfyUI-KJNodes](https://github.com/kijai/ComfyUI-KJNodes). Check the [node catalog](Nodes.md) for sockets on any nodes left for manual review.

- **Older RvTools workflows** can contain both `Integer // RvTools` and `Integer [RvTools]`. Rvaged used generic names. The scanner requires several matching socket layouts before offering a review copy of an unbranded graph.
- **Node IDs and canvas positions** stay in place during conversion. The converter maps supported integers, floats, booleans and strings to ComfyUI primitives, including the integer queue setting. It maps compatible controls by name or verified widget order. ComfyUI can resize a node and reorder widget sockets when loading it.
- The original **Load Video** and **Load Image Timeline** nodes have been retired. Scan the saved JSON before opening it in ComfyUI. For a recognized version 1 loader, the migrator connects **Inputs → (Pipe) → Outputs** and keeps the editor’s numeric ID, selection and settings. Mode controls switch all three nodes together. If the report flags an unfamiliar layout, [rebuild that loader](panels/Video.md#load-video) on a copy.
- **Context pipes** use a consistent channel for each connected field. The report lists each field and its channel. Up to 12 fields use a 12CH pipe and up to 24 use a 24CH pipe. For a larger set, channel 24 can carry an extra 12CH pipe when the additional fields have a single common writer. An unknown endpoint or an incompatible context leaves the chain together for review. A Project Folder pipe carries different data and needs its own replacement.
- **Smart LM** routes compatible direct image and text links through **Smart LM Prompt Pipe** and **Smart LM Output**. The loader keeps its canvas position. Check the saved model, task, prompt, frame grouping and token limits. The migrator keeps recognized versioned panels. Unknown positional layouts open with current defaults. The original settings remain in the backup. A connected legacy JSON output or an incompatible settings pipe keeps the old loader in place for review.

For **manual review**, see [Character Studio and Snapback](#character-datasets) or [moving standalone timeline steps into Creator](#plan-render-and-reopen). Keep the original open for reference as you reconnect the copy.

The optional `workflow_json` socket accepts a JSON string when queued. It returns converted text and a report. This path does not write files. The file picker and report are temporary and stay out of the saved graph.

Twelve names also appear in older RvTools graphs. Check **Add Filename Prefix**, **Add Folder**, **Any Multi-Switch**, **IF A Else B**, **Keep Calculator**, **Load Image**, **Loop Calculator**, **Merge Strings**, **Pipe 12CH Any**, **Save Images**, **String Multiline** and **String from List** individually.

When adapting an older scene graph, reconnect **Scene Analysis Plan** run storage to `run_storage`. Keep `storage` for the local frame cache. **Load Video Run** can read existing Eclipse run folders. Keep the original manifest, checkpoint and media chunks together.

## Routing and controls

[![Get All Active resolves three image choices in priority order](images/fallback.webp)](tours/Routing.md)

| Need | Connect | Inspect |
|---|---|---|
| One value across groups | KJNodes Set → named Get | [The plate and its copies](tours/Routing.md#try-the-switches) |
| Several values together | Get All Active → one connection for each field | Variable names and types |
| One of several results | Get All Active → Any Multi-Switch | [Priority and fallback](tours/Routing.md#follow-the-picture) |
| A central control | Mode Bridge Set → Fast Mode Toggle, with a matching Get at the target | [Four switches in the studio](tours/Routing.md#run-the-studio) |

### Add a control

Right-click empty canvas space or a node and open **🫦 RvTools**. Choose **Add Fast Mode Toggle**, **Add Mute / Bypass Repeater** or **Add Mode Relay**. The new control appears at the canvas click or to the right of the node. It starts selected and unconnected.

For a single value across groups, attach KJNodes Set next to the producer and KJNodes Get next to the consumer. A single Get can serve several inputs. Inside a group, direct links keep one-value paths easy to inspect.

- **Get First** resolves the first active, connected setter in the configured order. If that producer later returns `None`, the result stays `None`. Put your most specific candidate first.
- **Get All Active** keeps a separate output per variable. Choose the type filter and variable count, then select variables. Use its controls to change activation or ordering. Linked chains can synchronize the variable list. Rename a variable at its setter. Check the affected outputs when disconnecting, pasting or moving a node into a subgraph.
- For independent fields, wire the respective outputs directly. For alternate processing results, feed **Any Multi-Switch** with the latest result on `any_1`, earlier stages next and the unmodified source last.
- **IF A Else B** evaluates the selected branch. Either input can be left open. Selecting an open input or an empty list returns `None` and skips the other branch. With mixed conditions, each selected value keeps its position and shorter lists repeat their last value. A Boolean condition uses its actual value. For wildcard data, only `None` selects false, so zero and empty strings select true. Enable **Purge_VRAM** to unload models once per switch per run after the selected input is ready, even for a list.
- Typed passers pin a connection to one kind of data. Primitive values must arrive on links. Boolean Passer supplies false when unconnected. Any Passer preserves lists. Any Passer Purge can also unload models when its purge control is enabled.
- **Fast Mode Toggle** provides an on/off control. **Fast Mode Toggle Native** exposes Boolean controls for subgraph promotion. **Fast Mode Switcher** cycles Active, Mute and Bypass. Connect Mode Bridge Set and Get by name to propagate mode changes. Mode Relay and Mute / Bypass Repeater coordinate connected targets.
- **Show Any** reserves space for the result. **Show Any Stop** adds a mode bar for stopping at inspection. **Seed** stores decimal values and offers 32-bit and 64-bit operation with recent results. [Try the fixed-seed graph](../workflows/seed.json).

## Images, prompts and folders

[Design the sign](tours/Images.md)　·　[Review three prompts](tours/Prompts.md)　·　[Browse image ports](Nodes.md#image--loaders)

### Select a batch

For IO Slice & Dice, connect the complete source image list before selection. Supply one prompt for every image, one per original batch or one shared prompt. Keep batches separate when they have different lengths. Indices start at zero. The same selection order applies to conditioning, filenames and generation records. Tile Assembly and Tile Decode & Assembly require every tile from the original split in order.

Start with Load Image, a folder loader or the [departure sign](../workflows/image.json). Use Image Resize for dimensions, Crop by Mask for a selected region, or Image Filter Adjustments Advanced for color and detail. Batch Slice, Interleave, Strip and Extend With Overlap keep image operations within a graph. Use Tile Split and a matching Assembly node for tiled processing.

### Keep names and metadata

Smart Folder and its Pipe Out expose reusable locations and naming. Save Images can carry generation metadata. Connect its files output to Save Prompt’s filename_opt with one text per image to save captions beside the images. Existing source paths can include commas. Image Comparer shows candidate results, and Image Selector lets you confirm a subset for downstream work. Preserve generation data and embedded audio when rewiring a pipe.

### Choose a prompt source

String Multiline can emit text or lists. [Open the three-scene example](../workflows/text.json). Smart Prompt selects files, Prompt Styler applies styles, Danbooru Prompt Forge uses the supplied tag lists and Prompt Review provides an editing step. Wildcard Processor expands choices such as `{red|blue}` and `__colors__`. The wildcard picker exposes the `prompts/` library under `smart_prompt/`. Use the selector for available names.

The **Index** row in **Prompt Styler** uses the same shortcuts as **Seed**. 🎲 chooses a random style each run, 📌 picks one random style and keeps it, and ♻️ restores the last queued style. In **Read Prompt Files → Selection**, ♻️ restores the last index and sets **After run** to **fixed**. Use ↶ to restart selection.

### Keeping one prompt per picture

Connect **Smart LM Output → text** to **Prompt Review → prompts**. To add a shared style, connect the reviewed prompts to **Merge Strings** and the style to another string socket. Leave `return_as_list` off. Six prompts and one style produce six prompts, each with the style attached. Send the result to CLIP Text Encode and use Show Any to check the individual entries.

Turn `return_as_list` on to emit each nonempty fragment separately in row order. Use **Join** when you want the entire list combined into one string. Both nodes accept `\n` as a separator.

## Character datasets

[![Character Studio Inputs connects to the collapsed editor and then to Outputs. The callouts show where the model and save folder connect.](images/controls/character-studio-wiring.webp)](panels/CharacterStudio.md#connect-the-three-nodes)

Use **Character Studio Inputs → Character Studio (Pipe) → Character Studio Outputs**. [Try three shots](tours/CharacterStudio.md#try-three-shots) with a portrait and an outfit of your own.

| From | To | Purpose |
|---|---|---|
| Smart Model Loader · `pipe` | Studio Inputs · `model_pipe` | Render with Qwen Image 2.1, its text encoder and VAE. |
| Smart Folder · `pipe` | Studio Inputs · `folder_pipe` | Set the destination for new projects. **Resolution → Use input** copies the folder dimensions when available. |
| Integer values for width and height | Studio Inputs · `width` and `height` | Share either dimension with a refinement branch. Each connected value overrides that Studio dimension. **Use input** can read the other dimension from Smart Folder. |
| Studio Outputs · `images` | Preview Image · `images` | Check the selection before adding refinement or saving. |
| Studio Outputs · `refined_path` | IO Generation Data · `output_path` | Connect the resulting pipe to **Save Images → pipe_opt** for the project’s `refined/` folder. |

Within one group, connect the sockets directly. Across groups, use KJNodes **Set** and **Get**. For example, name the folder pipe `smart_folder_pipe`, the series `pose_series` and the finished folder `output_path`. Place each setter beside its source and each getter beside the receiving node.

To move an older character workflow to Studio, work on a copy. Bring the face and outfit into **Character** and approve both. **Simple** uses them directly. For **Proportions** or **Manual description**, import or generate the dressed front and rear in **Views** and approve each one.

In **Poses**, choose **Photo Series** for a Smart LM draft or **Automatic Shot Planner** for directions from the editable lists in `prompts/shot_planner/`. Studio reads body choices from `prompts/character_sheets.json`. Click **Build shots**, then choose the directions in **Generation**. **Generate selected** renders a take. The [green gallery checks](panels/CharacterStudio.md#generation-and-output) select pictures for **Queue picks**.

For an edit that used **Image Snapback**, add ComfyUI’s **Ideogram 4.6 Snapback** under **image → postprocessing**. Connect the edited image, original reference and optional mask. Check the edges before saving.

## Loading, sampling and detection

[Model and sampler tour](tours/Models.md)　·　[Read text and inspect boxes](tours/Vision.md)　·　[Loader ports](Nodes.md#loader)

1. Choose a checkpoint or diffusion model in **Smart Model Loader**. Pick a bundled template as a starting point and resolve the local resources. Supply encoders and VAEs separately for models that need them. LoRA Stack and LoRA Stack Apply let you control the selected adapters.
2. Supply conditioning and a latent or image through the pipe. **IO KSampler** exposes fields for the sampler. **KSampler Advanced** supports standard or two-stage sampling. Turn Use pipe settings on for explicit overrides. Local seed is a separate choice.
3. For a stage range set Start below Stop. With two stages, zero for both limits skips a stage. Equal positive Stage 2 bounds use that number of steps with Denoise. Latent upscale can still run when both stages are skipped. Disable Decode to send the latent to a separate decoder.
4. For detection, connect an image to **Smart Detection Prompt Pipe**, then connect its pipe to **Smart Detection (Pipe)**. Select the detector and task, and optionally refine the regions. **IO Smart Detection** exposes previews, masks, SEGS and detection data. Detection to Bboxes and Detailer (Advanced) can work from those results.

### KSampler (Kargim)

Choose **🫦 RvTools → Sampler → KSampler (Kargim)** for native ComfyUI controls. Supply a model, VAE, positive and negative conditioning, and an image or latent. You can connect them individually, use a pipe, or combine both. The seven outputs return the updated pipe and each resolved value separately.

- Direct connections win. When both image and latent come from the same source, the sampler encodes the image. Connect a latent directly to continue sampling it even if the pipe contains a preview.
- Enable **allow_overwrite** to inherit steps, CFG, sampler, scheduler, denoise and seed when supplied by the pipe. A wired control still takes priority.
- **tiled_decode** reveals the tile size and enables tiling for both encoding and decoding. Set **preview_mode** to **None** to hide progress images and the final preview while keeping the decoded output.
- Use 🎲 to randomize every queue, 📌 to choose one new fixed seed or ♻️ to reuse the last seed. Enter `-1` for random, `-2` to increment or `-3` to decrement. Connect **Seed** to enter an exact 64-bit value upstream. This hides the local seed buttons.

### Nunchaku PuLID for FLUX

Use **Smart Model Loader** in Nunchaku FLUX mode. Extract its MODEL with **IO Checkpoint Loader** and connect it to **Nunchaku PuLID Loader**. Send both outputs, MODEL and PULID_PIPELINE, to **Nunchaku PuLID Apply**. Add a reference image or a batch, set the weight and timestep range, then use the returned MODEL for sampling. The apply node averages valid face embeddings. If no face aligns, the node warns and passes the original model through.

Choose **CPU** for InsightFace when the CUDA face preprocessing libraries are incompatible. The Nunchaku FLUX transformer still needs its own accelerator. See [the optional model setup](Installation.md#optional-features).

### Sol-Attn and MiniMax H3

Open **🫦 RvTools → Model Patches** and connect the MODEL between your loader or LoRA stack and the sampler. Each patch operates on the connected branch. Set **enabled** off for a comparison with the same seed. See [optional dependencies](Installation.md#optional-features).

- **Sol-Attn (sparse attention)** hooks the model's attention backend. It accepts unmasked BF16 self-attention on a supported NVIDIA GPU with 128-wide heads. Short sequences and unsupported calls keep their existing backend. Higher `tau` allows more approximation. Use `strict` to expose kernel errors while testing.
- For native H3, choose **one** of the **Memory Efficient** or **Scheduled** Sol Attention patches. Both read the packed projection directly. Scheduled adjusts `tau` as the sampler's sigma drops. Connect `tau_graph` to **Preview Image**. Set `dense_percent` to `0.2` to use the previous backend over the first fifth of the sigma range.
- **Fused Modulation** combines the BF16 modulation and residual operations. It leaves blocks with an existing third-party forward patch alone. **Chunk FeedForward** splits large MLP activations to reduce peak memory. More chunks can take longer.
- **Diff-Aid Text Modulation (Experimental)** adjusts language rows at selected **one-based** H3 blocks. The default targets 1, 13, 25, 37 and 50. A strength of zero bypasses it. Keep `cond_only` on to skip unconfirmed and unconditional branches. Use only one text modulation patch. This experiment includes no trained Aid network or established quality improvement.

When using KJNodes Sage fallbacks, put **Patch Sage Attention** first, then **MiniMax H3 Mem Eff Sage Attention Patch**, then the chosen H3 Sol patch. Follow with fusion, feed-forward chunking and text modulation as needed. A direct H3 attention patch bypasses the generic hook when active. KJNodes Low VRAM Attention and Fused Modulation both replace block execution, so choose one.

Leave `sink_conditioning` at `exact_kv` to protect packed conditioning keys and values. Use `exact_kv_and_rows` to keep their query rows dense too. A missing or inconsistent layout sends protected calls to the prior backend. Set `dense_blocks` to `0-2,-1` for the first three and last blocks, using **zero-based** indices here. Enable `int8_qk` before `int8_pv`. Both can change results.

## Language, video and scene analysis

[Read a sign](tours/Vision.md#read-the-sign)　·　[Caption an uploaded picture](tours/Routing.md#run-the-studio)　·　[Inspect an analysis window](tours/Media.md#locate-a-scene)

Connect **Smart LM Prompt Pipe** to **Smart LM Loader**, choose a model and task, then use **Smart LM Output** for text and structured results. Smart LM Settings can supply overrides. For images choose individual descriptions or Together for ordered frames. Grid packs multiple frames into a contact sheet. Native Video needs a supported vision backend.

For individual images, Smart LM and Smart Detection can prepare one image ahead while the model works. Repeated prompts and detection queries can reuse the current picture within a run. Disk frames stream in order. This happens automatically and keeps your resolution, framing and grouping settings.

### WD14 tagging and training

For ordinary tagging, choose a WD14 model in **Smart LM Loader** and send individual images or disk frames through **Smart LM Prompt Pipe**. CUDA runs can prepare the next image while the model scores the current one. The loader keeps image order, the general and character thresholds and CPU fallback.

Open **RvTools → WD14 Training** to adapt an installed tagger. Training runs in its own process. It needs the optional `onnx` package in addition to the usual ONNX Runtime. Caption review and ordinary tagging work without the training package.

1. Choose a base model. The tool lists folders with `model.onnx` and `selected_tags.csv` in the configured LLM folder, plus matching `.onnx` and `.csv` pairs in that folder or `models/WD14_models`.
2. Choose **Input** or **Output**. For `input/datasets/portraits`, enter `datasets/portraits` as the subfolder. Pair each image with a UTF-8 caption such as `portrait.png` and `portrait.txt`. Separate tags with commas or line breaks.
3. Click **Check dataset**. Use **Needs review** to find unknown tags, missing captions and unreadable images. Click an image, edit the caption and choose **Save correction**. The tool keeps corrections in `.rvtools-wd14.json` in that dataset. **Use original** returns to the matching text file. A blank saved correction excludes the image.
4. Choose a fresh name beginning with `WD14-` and click **Train and add model**. At least two usable images are required. The default split reserves 20% for validation, with a minimum of one image. Keep the seed fixed to compare settings on the same split. **Auto** uses CUDA for feature extraction when available on a CUDA host. **CPU** leaves the GPU free.
5. You can close the dialog and reopen it to check progress or stop a job. After verification, choose the new model in **Smart LM Loader**. Compare its tags with the base model on images outside your training set.

The image encoder stays fixed. The trainer learns only existing general and character tags present in the training split. Include every applicable tag consistently. For a tag being trained, an omission counts as a negative example. Ratings, unknown names and tags found only in validation receive no updates. The tool selects the epoch with the lowest validation loss and reports whether it improved on the base classifier.

The new LLM subfolder contains the verified `model.onnx`, original `selected_tags.csv` and a `training.json` report. The source model and caption files stay unchanged.

#### Standalone training

From the RvTools checkout, use a Python environment with Pillow, NumPy, PyTorch, ONNX and ONNX Runtime. For standalone CUDA runs use an environment with the ONNX Runtime CUDA provider. Substitute your own paths below.

```sh
python core/wd14 check --model ./base-model --images ./dataset
python core/wd14 train --model ./base-model --images ./dataset --output ./WD14-custom --epochs 10 --device auto
```

The command reads the same saved corrections and accepts directories outside ComfyUI. It leaves the Smart LM registry unchanged. To load the result, place the new folder under the configured LLM directory and add it as a local WD14 entry in **RvTools Manager**.

### Editing Smart LM tasks

Open **Tasks**, click **Edit** beside a task and expand **Prompt stages** sections to change specific messages. The available sections depend on the task. Click a placeholder to insert it at the cursor. The preview keeps values supplied by the model in braces. **Reset** restores one message when you save. **Save** updates every use of that task. To experiment, change its name, choose **Save as new** and select the copy.

Enable **Raw output** to send the system instructions and user template directly to the model. Smart LM returns the final answer as **Text** and skips prompt stages, format retries and the review dialog. If the instructions ask for JSON, change them to request plain text. Long videos return the answers for each window in order. Turning the option off restores the saved stages and preferred result format. Use the normal mode for downstream nodes that expect a structured result.

**Measure framing** is a separate choice for each task. Open **Tasks → Edit**, change the checkbox and click **Save task**. General descriptions and analyses start with the composition, including the subject's size and placement, visible extent and surrounding space. **Tags** keeps the comma-separated format. **Video Summary** and both **Scene Motion** tasks establish the opening view before describing movement.

With measurement enabled, Smart LM checks each individual image or the first source frame of each analysis window. It can use an installed `models/ultralytics/yolov10m.onnx` detector for people and objects and an InsightFace SCRFD detector for a face partially outside the view. Scene Motion can also check for a change in scale across frames. No model is downloaded and the source stays unchanged. Treat the results as estimates. In crowded scenes, or if the description gets the framing wrong, switch measurement off and save to keep the written instructions alone. **Raw output** temporarily disables measurement. Florence uses its native operation.

For **Photo Series** and **Image Story**, connect a scene, portrait or outfit as needed. A single reference can serve a batch. Multiple pictures in each source are paired by position. Both tasks keep the full supplied outfit even for a close-up and allow repeated descriptions. A list supplies ordered cues. Multiline text is one brief.

| Series mode | How pictures are written |
| --- | --- |
| Planned (default) | Establish shared details and plan the series. Photo Series can use a matching list directly. Image Story plans chronological events. One picture skips the shared subject and outline steps. |
| Simple | Send the **Simple request** once per picture, skipping subject generation and the outline. Separate reference images still supply their details. Set the picture count to 0 for one picture per list item or one picture for a single brief. |

Use `{source}` for shared reference details, `{moment}` for the assigned cue, and `{previous}` for continuity. The user template wraps the picture request. The **Final prompt template** joins the opening and the model's answer. When it includes `{opening}`, the writer skips a matching copy at the start of `{detail}`. Use `{detail}` alone to keep the model's complete answer.

In the review dialog, **Validate and continue** checks the edited draft. **Ignore** keeps your edits and skips wording checks once. For a scene with a usable paragraph it also marks missing observations as unreported and leaves missing lists empty. Source IDs and timing still apply. **Retry** regenerates the current step. **Cancel** or Escape interrupts the run.

### Video and scene analysis

Use **[Load Video Inputs → Load Video (Pipe) → Load Video Outputs](panels/Video.md#load-video)**. Sequence clips set timing and audio. Overlay layers follow a selected clip. Select Source timing to keep timestamps or Fixed FPS to resample. Connect the `video` output to Preview Video, Split Video or Scene Detector.

For stills, use **[Load Image Timeline Inputs → Load Image Timeline (Pipe) → Load Image Timeline Outputs](panels/Video.md#load-image-timeline)**. Send `images` to a batch processor or `pipe` through IO Image Timeline to Image Timeline Video. Both editors work with local dimensions when you omit the Inputs node. [Compare the two wiring diagrams](Visual_Tour.md#media-loaders).

For scene descriptions use the following sequence.

1. Connect video to **Scene Detector**. Connect its plan to **Scene Analysis Plan**. Adjust sampled frames, overlap, cut limits and storage. Disk storage bounds memory usage. Enable **Save run** to retain completed observations.
2. Use **Scene Frame Sampler** with the jobs and a zero-based window index. Send the frame source and context to the language prompt pipe. Select a scene task or a compatible scene result format.
3. Feed the resulting text to **Scene Description Collector** with the same jobs and index. Use the planner's empty descriptions for index zero. For each later index pass the preceding collector's descriptions. For multiple windows repeat the sampler and collector steps in order, or drive them with an external iterator. Window count can exceed scene count.
4. Connect jobs and the completed descriptions to **Scene Analysis to H3**. Alternatively, select a saved JSON with **Load Scene Analysis** and pass the analysis directly. The export provides measured cuts, instructions and opening direction. Saved runs live under ComfyUI output in `scene_analysis/`. The picker also accepts Eclipse Advanced version 2 analyses. Loading leaves the original file unchanged.

### Video Timeline Studio

Use **Video Timeline Studio (Pipe)** to plan shots, render parts and review alternate takes inside one editor. For a first cut, [try the six-second North Pier walkthrough](tours/VideoTimelineStudio.md) with one picture. Use [Video Timeline Creator](#video-timeline-creator) for workflows with a separate render loop.

[![Studio Inputs brings in the model and media. Studio Outputs exposes the chosen cut, audio and generation data.](images/controls/video-timeline-studio-wiring.webp)](panels/VideoTimelineStudio.md#connect-a-graph)

Connect **Smart Model Loader → Video Timeline Studio Inputs → Video Timeline Studio (Pipe) → Video Timeline Studio Outputs**. Use the [model input pairs](panels/VideoTimelineStudio.md#connect-a-graph) for patched models or Wan HIGH and LOW. When you select **Output cut**, the connected finishing nodes receive one chosen take per part. **Build preview** and **Retake part** stop at Studio.

### Video Timeline Creator

[![Four shots with the red playhead at frame 48 and the prompt for DEPARTURE selected](images/tracks.webp)](tours/Timeline.md)

[Play the six-second example](tours/Timeline.md)　·　[Pin a prompt](panels/Timeline.md#preview-and-shot-editor)　·　[Size](#choose-a-video-size)　·　[Voice](#use-the-voice-from-a-song-for-lip-sync)　·　[Cycle pictures](#assign-images-across-shots)　·　[Preview](#watch-the-edit-before-generation)　·　[Preprocess](#prepare-video-before-analysis)　·　[Drafts](#review-smart-lm-drafts)　·　[Render](#plan-render-and-reopen)

Start with **Video Timeline Creator (Pipe)** and drop files into Sources. For connected media, place **Video Timeline Creator Inputs** before the editor. Connect **Video Timeline Creator Outputs** after it. The editor has one optional PIPE input and one PIPE output. Its configuration travels with the workflow. Uploaded files stay in ComfyUI input.

1. Choose **Manual**, **From video**, **From audio** or **Story** in **Project → Direction**. Drop files onto **+** in **Sources → Media**. Arrange the pictures, then click **Build timeline** beside **Images** or in **Project → Build**. This also reads connected media and ordered prompts. Use **Find control** to locate any setting.
2. Click a thumbnail to preview, move, replace or remove a source. **Reset** restores a connected reference. Image changes stay pending until you build again. **Discard** restores the previous image list. **Undo** can reverse a build. To replace just one shot’s reference immediately, use **+ New** in **Shots → Editor**. A single picture can supply any number of shots. The editor accepts an IMAGE batch or a list of batches.
3. After changing **Cuts/s** or other cut settings, click **Detect scenes** once. On an empty timeline it builds the first shots using the pictures in **Sources**. On an existing timeline it refreshes cuts and leaves pending picture edits for **Build timeline**. In manual or combined mode, enter cut times in seconds separated by commas. Drag a boundary to make it manual. Manual cuts use the warning color and detected cuts use the theme accent. Hover over a boundary to see its origin and time, or over a control to learn what it changes. Set the analysis frame budget under **Timing → Detection**. Switch off individual video uses to keep footage for description or motion while another track sets the duration.
4. With **Pause for review** enabled, the first regular queue pauses at Creator for review. Queue again to continue downstream. Further queues pass through until you change the shots, applied prompts, media or render settings. Browsing shots and editing an unapplied draft keep the review valid. Reopening the workflow starts a fresh review. **▶ Run to this node** and **Build preview** always end at Creator. **Continue** runs the full workflow immediately and keeps the current review setting.
5. Split at the cursor, merge with the next shot, duplicate, move or remove shots. Set individual lengths and prompts in the inspector. Use **Story** for a brief and shot count or one prompt per line. Connect ordered strings to `scene_prompts`, internal cut times to `cut_times` and total seconds to `storyboard_duration` for a timed storyboard. Keep global direction and sound separate from shot prompts. The planner applies them at generation time.
6. Choose the master audio or mute it. Advanced routing can select different timing, conditioning, soundtrack and activity recordings. **From audio** uses the timing recording's selected duration. Automatic distribution can search for silence or returning activity. Trim excess audio, pad short recordings with silence or repeat them. Rebuild to refresh the waveform after changing routes. Use **Fit duration** to scale edited shots to the timing source while keeping their relative lengths.
7. Choose the visual blend, motion preference and prior prompt influence separately. A transition override applies after the selected shot. Visual blends use the delivery copy and keep the original duration. The model planner handles continuity, warmup, grouping, frame alignment and capacity.

#### Choose a video size

Use **Smart Folder → Video → Include → Size**, **Resolution Pipe** or **Timeline Creator → Render → Settings → Video size**. All three offer video presets for any render family. In Smart Folder, choose a resolution preset first if **Fixed pixels** has locked the aspect ratio. Image mode keeps its own selection.

- **Video** includes 144p through 2160p, 2K and 4K. These presets target a total pixel count. Check the displayed dimensions after choosing an aspect ratio. **Native · 768 px** sets the short edge before alignment.
- **Video MP** counts 1024 × 1024 pixels per unit. **Megapixels** keeps the original 1,000,000 pixels per unit. At 3:4 with 32-pixel alignment, **1.00 MP · 1024p** gives 896 × 1184 and **1 MP** gives 864 × 1152.
- Smart Folder and Resolution Pipe use **Divisible by**. Set it to **32** to match Creator's preset alignment for H3. A 9:16 **720p** preset then gives 736 × 1280.

Leave both Creator controls on **Inherit** to keep the size supplied by the pipe. With a resolution preset, **Inherit** uses the incoming aspect if available. **Auto** aspect follows the first available picture or video. Both fall back to 4:3 when no shape is available. The older **Auto · 480 px** resolution remains available. Changing the canvas applies to every shot.

Choose **Render → Settings → Reference fit** for keyframes and H3 **Active reference**. **Crop to fill** centers each picture and trims the excess. **Fit with padding** keeps the entire picture and adds black borders. The local player and the **Shots** and **References** tracks show the framing at the selected video size. **Sources** keeps the originals visible.

Manual size changes update the frame immediately. If you change the input size upstream or open an older workflow with inherited dimensions, click **Build preview** to refresh the frame. Save the workflow to keep the last input size in the editor.

New Creator nodes default to **Crop to fill**. Older H3 Active reference runs reopen with **Original scaling** to reproduce the source aspect used at generation. This option can stretch keyframes. To reframe a saved run, choose **Crop to fill** or **Fit with padding** and render from part 1.

#### Use the voice from a song for lip-sync

Open **Timing → Audio**. Choose the full song under **Soundtrack**, then set **Conditioning → Isolate vocals**. Continue uses the isolated voice to guide lip-sync. The preview and final playback use the full song. Timing and activity keep their own track selections.

This option uses the installed **ComfyUI-MelBandRoFormer** extension and **MelBandRoformer_fp16.safetensors** anywhere under **models/diffusion_models**. Preview, prompt analysis and **Calculate parts** skip separation. Creator caches the last vocal track up to 64 MiB in memory. A saved run reopens with its recorded conditioning track. Choose **Isolate vocals** again to separate a replacement mix. Changing the conditioning audio requires rendering from part 1.

For H3 lip-sync, use **Global direction** to describe the performance. Adapt this instruction to your shot.

> The singer performs the song directly to the camera. Her lips and jaw visibly shape each sung vowel and consonant in time with the voice.

The H3 planner supplies a short articulation cue when needed. It leaves your own instructions intact. Check existing global and shot prompts for conflicting requests to stay still.

#### Assign images across shots

Choose **Sources → Assignment → Image assignment** before building a timeline. **Build timeline** follows the new source order. A simple sequence can grow or shrink with the image list. If you have edited the cuts or used **Detect scenes**, the shots keep their timing. Manually chosen references and locked shots keep their slots while those slots exist. Replacing a slot updates every use of that picture. Removing a locked shot’s picture leaves that shot without a reference.

Pictures uploaded with **+ New** appear in **Sources** as **shot only**. You can select one manually for another shot. Automatic assignment skips these pictures. A missing picture keeps its place in the sequence. Reconnect, replace or remove it before rendering a shot that uses it.

To keep the existing shot count and timing while replacing even manually chosen pictures on unlocked shots, click **Assign images**. This also applies pending image changes. Locked shots count toward the sequence. **Undo** restores the previous assignments.

| Mode | How Creator selects a picture |
|---|---|
| In order at scene cuts | Advance at every cut and hold the last picture. This is the default. |
| Cycle at scene cuts | Return to the first picture after the last. With ten pictures, shots 11, 21 and 31 use picture 1. |
| Equal time at scene cuts | Use the nearest available cuts to give each picture roughly equal screen time. |
| At manual cuts only | Advance at entered or manually edited cuts. Detected cuts keep the current picture. |
| Per source clip | Use the source clip at the start of each shot. Scene detection keeps clip joins. With stills alone each picture owns an equal span of the edit. |

Check **Tracks → References** or build a **Timeline edit** preview. Grouped H3 shots start a new render part when the reference changes.

#### Watch the edit before generation

Use the arrows below the player to browse shots and pause at the first frame of each one. **Pin edit** holds the selected shot while you browse. **Edit shot** adds, duplicates, moves or deletes a shot. Use **Expand** for more room. **Play** previews local sources until you build a movie with sound.

The temporary MP4 combines the assigned pictures, trimmed footage for shots without pictures, visual transitions and the selected soundtrack. With **Automatic** audio and no separate recording, the soundtrack comes from the video when embedded audio is enabled. Choose **Video audio** explicitly to use it over another recording. Shots without any visual source use a numbered placeholder.

Choose **Preview source** above the player, then click **Build preview**. **Timeline edit** shows the cut with its assigned pictures. **Original footage** follows the trimmed video throughout. **Foreground** shows the subject against black. **Motion guide** shows the controls without delivery transitions. The last two choices appear when you enable their processing options. Each preview uses the selected soundtrack.

Rebuild the preview after changing the timing, references, transitions or soundtrack. Playback and scrubbing follow the same playhead. The **Time** ruler marks seconds and half seconds. Increase **Zoom** to see more labels. For longer edits, the labels spread out to stay readable.

The wheel moves along long source rows or through extra tracks. Shift and the wheel move along a magnified timeline. Elsewhere it scrolls the text or editor under the pointer. At either end, or when there is no more content to scroll, the wheel returns to the canvas. Hold the middle mouse button while scrolling to zoom the graph anywhere in Creator. Ctrl or Cmd with the wheel also works.

The preview uses the planning frame rate and a maximum long edge of 768 pixels. It needs no diffusion model, creates no saved run and stays out of the workflow file.

#### Prepare video before analysis

Creator detects cuts and reads embedded audio from the original footage. To keep the background out of descriptions, open **Sources → Foreground**, enable **Remove background** and leave **Use for analysis** on. Choose a BiRefNet model. Missing weights download on first use.

For H3 lip-sync, choose **Scene Motion Analysis** in **Setup…**, then **Analyze sources**. Creator masks only the frames selected for the unlocked shots. A **Foreground** preview processes the remaining frames so you can watch the whole clip. Lip-sync needs no motion guide.

Both motion analysis tasks describe blinks, gaze and brow gestures while leaving articulation to the recording. To update a previous prompt, use **Analyze shot**, check the draft and click **Apply**. Existing approved prompts and the global direction stay as written.

For video-to-video, choose the control in **Render → Motion** and enable **Sources → Guide → Prepare motion guide**. **Motion source → Automatic** uses the foreground when background removal is on. Choose **Original** to keep background movement in the guide. **Processor → Automatic** uses the model's built-in processing. Where available, you can select an installed preprocessor and adjust its settings here.

When analysis and guidance both use the foreground, Creator prepares the trimmed video once. It builds the guide on request for preview or rendering. Editing prompts reuses the temporary results. Changing the video, trim or mask settings requires fresh processing. Restarting ComfyUI or clearing its temporary files also clears cached footage.

#### Review Smart LM drafts

**Using ordered prompts?** Enter one line per shot in **Story** or connect a list to `scene_prompts`. Click **Build timeline** after each list change. Check the shot text in **Shots → Editor**, then choose **Generate prompts**. **Analyze sources** describes the images or video and ignores the prompt list. **Generate missing** skips shots that already have text.

Open **Shots → Smart LM → Setup…** and set **Run Smart LM in** to **Timeline Creator**. Choose a model, task, context size and maximum response length separately for drafting and analysis. **Keep model loaded** reuses the model across shots. **Save** stores your choices in Creator without starting a queue. Save the workflow to keep them across sessions.

When switching from a connected loader, Creator copies its model and token limits unless you already chose overrides. Check both models and save the setup before disconnecting the old branch. For a smaller system, try **256** max tokens for drafts. Leave room for a complete scene observation during analysis.

- **Analyze sources** samples the video with a vision model. For lip-sync, choose **Scene Motion Analysis** to focus on visible poses, gestures, gaze and camera movement. **Scene Description (T2V)** includes appearance and setting. For these two tasks, turning off video descriptions or leaving out the footage switches to **Detailed Description** of assigned pictures.
- To combine video motion with your pictures, enable **Video uses → describe** and choose **Setup… → Analyze sources → Video task → Scene Motion with Target Appearance**. Save and use **Analyze shot** for one shot or **Analyze sources** for all unlocked shots. Each draft takes movement and framing from the footage and identity, hair and clothing from the assigned picture. Creator reads each distinct picture once per analysis, even when pictures cycle. **No reference** gives motion alone. You can apply these drafts directly.
- **Generate prompts** writes a new draft using the shot text and assigned picture. **Match model** follows the render family. The H3 task can describe the picture’s appearance and setting and includes sound fields. Running it after motion analysis replaces pending drafts. **Generate missing** and **Draft** share the same setup. **Rewrite** uses the draft model and limits with its own refinement task.

To write your own instructions for target transfer, save a copy of **Scene Motion with Target Appearance** with **Raw output** enabled. Choose that copy under **Video task**. Creator sends the assigned picture first, followed by the sampled frames. Each answer becomes a draft directly. In the connected loader use **Frames** or **Grid** when sending a picture alongside a video.

For shots with an assigned picture, replace the system instructions with “You are writing a single continuous shot for a lip-sync video. Reply with two sentences of plain English.” Try this **User template**.

> Picture 1 is a separate casting photo. Write one sentence stating the hair color, hairstyle and clothing color of the person in picture 1. Then write one sentence describing the framing, gaze and movement seen in pictures 2 onward. The shot starts at picture 2. Describe no transition between the photo and the video. `{prompt}`

**Analyze changed** checks unlocked shots for changes to media, timing, sampling and analysis settings. Use **Analyze shot** to try one shot. In **Shots → Editor**, use **Next draft** to review the text against the footage. Choose **Apply** or **Apply all** to accept drafts. You can also discard a draft, restore the original or lock an accepted prompt. Edits made while the writer is running prevent stale results from being applied.

Existing workflows can keep **Connected Smart LM Loader**. Connect Creator Outputs `writer` → **Smart LM Loader** `pipe_opt` → **Smart LM Output**. Connect its `scene_prompts` to **Prompt Review** `prompts`. Choose **Frames** for sampled scenes. Blank limits follow the loader and **Smart LM task** follows its task selection. With **Pause** enabled in Prompt Review, review the responses there and continue that queue. Both modes use the Smart LM task editor for custom instructions.

#### Plan, render and reopen

Choose a render family under **Render → Settings**. Select the matching preset on **Smart Model Loader**. Changing the family in Creator changes the frame rate and planning rules while the loader keeps its own selection. Choose the matching preset there when switching families or resuming a saved run. **Advanced planning** exposes the applicable H3 capacity, grouping and warmup or WAN context and overlap. **Resolution** and **Aspect** set to **inherit** use the incoming canvas or the first available visual source. Reopening an inherited canvas keeps the saved dimensions.

For H3, **Render → Advanced → Opening warmup (s)** controls the hidden lead-in for part 1, including **Active reference**. Set it to zero to start immediately. **Later warmup (s)** applies to subsequent renders that start fresh. Motion continuations use their own overlap. Reopened runs keep the warmup they actually rendered with.

H3 generates warmup and visible frames together. The decoder discards the lead-in after generation. The model can still use the picture throughout the shot. With **Active reference**, **First frame** or **First and last**, two controls help if the source pose persists into playback.

- **Guide opening early** is optional for **H3 lip-sync**. With **First frame**, it asks H3 to cut from the picture to the requested framing and pose at each fresh start. With **Active reference** or **First and last**, it gives the first part a pose cue. The cue falls one third into warmup, up to one second. Two seconds of warmup places it at **00:00.667**. Motion continuations, timed prompts and explicit part overrides keep their own instructions. The Part Prompt Editor shows the final text.
- **Remove opening flash** is on by default. After warmup, it checks for up to six nearly still frames resembling the input followed by an abrupt change to a stable view. It holds the first settled frame over those positions for up to a quarter second. This preserves audio sync and can briefly freeze motion. Planned cuts in the opening window disable the repair. Connect the `storage` output of **Video Loop Start** to the append node. Turn this option off to inspect the raw opening when testing the cue.

Click **Calculate parts** to display the render summary and parts track directly in Creator. Expand the summary for the planning report. This works with just the editor and its sources. Recalculate after edits. Connect the `timeline` output of **Video Timeline Creator Outputs** to both `plan` and `creator_plan` on **Video Loop Start**, along with the Creator `width` and `height`. The optional `report` output carries the same plan details. Keep model loading, conditioning, sampling, decoding and export on the render branch.

To keep an external guide branch, leave **Prepare motion guide** off. Send Creator Outputs `reference_video` through **Video AIO Preprocessor** and connect its video to **Video Loop Start** → `prepared_video`. Use `prepare_guides` to gate independent guide previews for new guided runs. The processed clip must cover the reference duration. Resume reuses the saved motion footage. To analyze the original again, keep the uploaded files available and unchanged.

For a workflow that used a separate planner, work on a copy. Set the render family, timing, audio, image assignment, transitions and source motion in Creator. Select the matching preset on **Smart Model Loader**. Reconnect the finished `timeline` to the render loop. The earlier planning nodes have been retired. Leave the legacy `settings`, `source_guidance` and `planner` sockets on the Creator adapters disconnected. Their positions keep existing links to the remaining sockets intact.

Connect **Video Run Storage** and **Load Video Run** `run_path` to Creator Inputs. Use the existing saved source and path inputs on the loop. Choose **Resume saved run** and click **Project → Runs → Open run**. Inspect **Shots → Saved**, make changes and calculate parts again. Leave Restart part at zero to retain the compatible prefix in a separate run. A later restart that would keep affected parts is rejected. Older checkpoints supply resolved pictures, tracks, timings and part prompts. Untrimmed sources and original prompt drafts may be unavailable.

**Load saved run** bypasses editing and generation. **Update selected run** uses Part Prompt Editor and the existing single-part replacement and backup controls. To start over, choose **New run** and click **New project**. The editor keeps the generation settings and clears the shots and sources. Undo restores the previous edit.

### Video timelines and saved runs

1. Connect **Video Timeline Creator Inputs → Video Timeline Creator (Pipe) → Video Timeline Creator Outputs**. Select the render family in Creator and the matching preset in **Smart Model Loader**.
2. To review the finished text before a new render, connect `timeline` to **Video Timeline Outputs**. Send its `scene_prompts` to **Prompt Review** and connect the edited list and the same timeline to **Video Timeline I/O**. Send the reviewed timeline to the loop. Each entry covers one scene or one group of timed shots. With Pause enabled, click **Continue** to resume the same queue.
3. For an optional review group, use **Get All Active → Any Multi-Switch** at the loop. Put the reviewed timeline on `any_1` and the original on `any_2`. Muting review sends the original timeline directly to the loop.
4. Use **Video Loop Start** and **Loop End** for the render body. Connect the relevant H3, WAN or guided conditioning branch to your sampler and return the accumulated timeline or clip. **Preview Video** can take a transition plan while passing the original frames through to the next iteration.
5. For a resumable render, select **New run**, disk storage and **Keep files**. Enter `runs` as the output directory to keep dated folders under `output/runs/`. Place **Loop Control** on the main canvas to stop after the current part.
6. In **Load Video Run**, click **Refresh runs** and select the manifest. Choose **Load saved run** to review it or **Resume saved run** to continue from its checkpoint in a separate folder.
7. To replace one completed part, choose **Update selected run** and set **Restart part** to its number, starting at 1. Use **Part Prompt Editor** to change its prompt. Each edit saves one new take and its metadata. Other parts, audio, pictures and guidance footage stay in place. The previous selection appears in **Load Video Run** under **Backup**. Preview it there or use **Restore selected backup** to make it current.

Keep the entire run folder together, including the hidden `.versions` and `.backups` folders. Current and previous versions can use files from any of them. Copy the whole folder for an independent backup. Existing runs and older backups work without conversion.

**Loop Start** also supports an ordinary sequential body. Wire `loop` to **Loop End**, send `index` and `previous` to the body, and return the body's result to `value`. ComfyUI creates the internal iteration nodes automatically.

## Audio and captions

[Set up Whisper and Qwen3](Lyric_Captions.md)　·　[See the audio and caption panels](tours/Media.md#check-a-line-of-captions)　·　[Audio ports](Nodes.md#audio)　·　[Caption ports](Nodes.md#video--captions)

| Step | Use these nodes | Check |
|---|---|---|
| Choose a source | **Load Audio** or **System Audio Recorder** | Select the correct device before recording. Listen to the trim. |
| Align cuts | **Loop Calculator (Audio)** and **Loop Align Silence** | Count overlap frames and find quiet boundaries. |
| Time the words | **Transcribe Audio** | Compare the transcript with the recording and inspect `timing_json`. |
| Render the text | **IO Lyric Captions → Render Lyric Captions (Pipe) → IO Lyric Captions** | Feed the original source and timing into the first node. Read the resulting video, SRT and review data from the second. |
| Correct a line | **Apply Reviewed Lyric Captions** | Confirm placement and gaps against a preview before saving. |

[Back to the recipes ↑](#wiring-guide)　·　[Choose another example](../workflows/README.md)
