## 2027-01-02

### Version: 3.0.8

- **Character Studio**
  - Choose Short, Medium or Tall in Proportions to adjust leg length independently of build.
  - Scene instructions now keep named pose props in the chosen setting, including on a plain white backdrop.

<details>
<summary>Changed files</summary>

- `core/character/character_silhouette.py`
- `core/character/studio.py`
- `core/character/studio_config.py`
- `core/character/studio_traits.py`
- `js/character/layout/setup.mjs`
- `js/character/studio-form.js`
- `pyproject.toml`

</details>

## 2027-01-02

### Version: 3.0.7

- **Character Studio**
  - The automatic shot planner gives Aroused a more distinct gaze, flushed cheeks and a gentle lower lip bite.

<details>
<summary>Changed files</summary>

- `.defaults/.manifest.json`
- `.defaults/prompts/shot_planner/expressions.json.example`
- `pyproject.toml`

</details>

## 2027-01-02

### Version: 3.0.6

- **Character Studio**
  - New project folders use the project name and add `_1`, `_2` and so on when the name is taken. Existing projects keep their paths.

<details>
<summary>Changed files</summary>

- `core/character/studio_store.py`
- `pyproject.toml`

</details>

## 2027-01-02

### Version: 3.0.5

- **Character Studio**
  - Watch sampler frames and step progress in the preview pane while generating references and shots.

<details>
<summary>Changed files</summary>

- `js/character/layout/preview.css`
- `js/character/studio-form.js`
- `js/character/studio-panel.js`
- `js/character/studio-preview.js`
- `js/character/studio-shots.js`
- `pyproject.toml`

</details>

## 2027-01-02

### Version: 3.0.4

- **Video Timeline Studio**
  - Optional H3 anti-drift helps keep lighting and appearance consistent across long, continuous shots. New shots and reference changes reset the anchor.
  - Planning, prompt generation and rendering reuse archived project images without running the connected image generator again.

- **Image Filter Adjustments Advanced**
  - Unchanged inputs and settings now reuse cached Film and Classic grain, avoiding repeated filtering and duplicate saves.

<details>
<summary>Changed files</summary>

- `core/image/image_adjustments_configuration.py`
- `core/video/creator_planner.py`
- `core/video/creator_settings.py`
- `core/video/h3_anti_drift.py`
- `core/video/h3_keystone.py`
- `core/video/minimax_h3_clips.py`
- `core/video/minimax_h3_segment_plan.py`
- `core/video/minimax_h3_segmented_step.py`
- `core/video/studio_render.py`
- `core/video/studio_takes.py`
- `core/video/video_timeline.py`
- `js/video/creator-planning.js`
- `js/video/studio-queue.js`
- `js/video/studio-sections.js`
- `py/video/timeline_studio.py`
- `pyproject.toml`

</details>

## 2027-01-01

### Version: 3.0.3

- **Video Timeline Studio**
  - The new editor combines shot planning, Smart LM prompt review, rendering and final assembly.
  - Studio supports MiniMax H3, Wan 2.1 and 2.2, LTX 2.5 and LTX 2.3 Union Control. Compatible models can use lip sync, motion guides or paired first and last frames.
  - New projects default to “New shot” at cuts. Automatic part planning accounts for warmup, overlap and model limits.
  - Projects retain original media, recordings and reusable motion guides. Frame rate conversion preserves playlist cuts. Studio can also reopen older H3 and Eclipse runs.
  - Added live previews, resumable renders and per-part retakes. Prompt and seed edits follow their shots when timing changes.
  - Full and partial cuts support transitions and soundtrack replacement without rerendering.

- **Smart Model Loader and LoRA Stack**
  - Added Wan and LTX presets, including separate high- and low-noise models and matching four-step LoRA presets for Wan 2.2 14B.
  - Studio tracks each stage’s LoRAs, reloads replaced Wan files and leaves unused loader seeds unchanged during planning.

- **Download Manager**
  - The queue shows destination folders and conflict policies. Changed folders require confirmation, and overwrites wait for idle loaders and an idle prompt queue.
  - Skipping a file verifies its contents and preserves matching source details. Retries reuse verified downloads, and older partial files can be recovered after confirmation.
  - Downloads strip credentials on cross-origin redirects, reject HTTPS downgrades and omit signed URLs from error logs.
  - Large file lists and queue updates run in the background. Bundle imports and exports share the same limits of 128 jobs and 1 MiB.

- **Smart LM and Video Timeline Creator**
  - Raw output preserves the model’s final wording, JSON and markup across task chains while excluding reasoning.
  - Descriptions now lead with framing and support optional local measurements. Scene Motion filters background details and uses the assigned image for target appearance.
  - Smart LM and Smart Detection reuse prepared images and can prepare the next image during inference.
  - Smart LM refreshes cached selections after registry or model changes. Clearing a temporary system prompt restores the selected task.
  - Registry Manager checks installed files offline and uses the loader’s folder selection for verification and deletion.
  - Fixed Smart LM route warnings in ComfyUI 0.50.0 and thinking limits for native Qwen models with DFlash.
  - Creator and Studio can cue framing changes during H3 lip-sync warmup in First frame mode.

- **WD14**
  - WD14 Training adds caption review and correction. Dataset checks and fine-tuning run in ComfyUI or from the command line.
  - Improved CUDA batch tagging and CPU fallback caching. Captions exclude ratings and respect character thresholds.

- **Media editors**
  - Character Studio and Video Timeline Studio support canvas panning from empty areas. Both studios and Video Timeline Creator remember text field heights.
  - Load Image Timeline and Load Video preserve source aspect ratios in filmstrips and blend previews.

## 2026-12-28

### Version: 3.0.2

- **Video Timeline Creator**
  - Remove opening flash now checks H3 Active reference and can cover up to six lingering reference frames after warmup. Audio and shot timing stay in sync.
  - Guide opening early is available for H3 lip-sync with Active reference.

- **Changed files**
  - `core/video/minimax_h3_prompts.py`
  - `core/video/reference_fit.py`
  - `core/video/video_checkpoint.py`
  - `core/video/video_run.py`
  - `js/video/creator-planning.js`
  - `pyproject.toml`

## 2026-12-28

### Version: 3.0.1

- **Video Timeline Creator**
  - Arrange, replace or remove pictures in Sources, then click Build timeline to apply the image list. Edited cuts keep their timing. Discard cancels pending image changes.
  - Missing pictures keep their slots. Build timeline preserves manual overrides in older edits, and pictures added with + New stay on the selected shot.
  - Detect scenes can build the first timeline with pictures waiting in Sources.
  - The local player and timeline thumbnails show how the selected video size crops or pads each picture. Sources keeps the full image visible.
  - H3 Active reference now uses Crop to fill or Fit with padding for generation and preview. Older saved runs reopen with Original scaling.
  - H3 lip-sync with Active reference now uses Opening warmup for part 1, including grouped shot timing. Saved runs keep their original timing.
  - Guide opening early can ask H3 lip-sync to establish the pose during warmup. Remove opening flash covers up to three lingering frames of the input pose without shifting the audio.
  - Story and Smart LM explain how to build ordered prompts into shots before generating drafts.

- **Canvas navigation**
  - Panning large graphs in Nodes 2.0 is smoother. RvTools now draws shadows around node frames without filtering every control inside them.

- **Model and sampler dialogs**
  - Smart Model Loader, LoRA Stack and KSampler Advanced now open preset dialogs in the center of the window. Model and LoRA file pickers open there too.

- **Changed files**
  - `core/image/image_loading.py`
  - `core/video/creator.py`
  - `core/video/creator_media.py`
  - `core/video/creator_preview.py`
  - `core/video/creator_runs.py`
  - `core/video/creator_state.py`
  - `core/video/frame_timeline.py`
  - `core/video/minimax_h3_clips.py`
  - `core/video/minimax_h3_prompts.py`
  - `core/video/minimax_h3_segment_plan.py`
  - `core/video/minimax_h3_segmented_conditioning.py`
  - `core/video/reference_fit.py`
  - `core/video/video_checkpoint.py`
  - `core/video/video_clip_append.py`
  - `core/video/video_run.py`
  - `core/video/video_timeline.py`
  - `js/models/loader.css`
  - `js/panels/panel.css`
  - `js/video/creator-form.js`
  - `js/video/creator-help.js`
  - `js/video/creator-layout.js`
  - `js/video/creator-planning.js`
  - `js/video/creator-sizing.js`
  - `js/video/creator-sources.js`
  - `js/video/creator-state.js`
  - `js/video/creator.css`
  - `py/video/timeline_creator.py`
  - `pyproject.toml`

## 2026-12-27

### Version: 3.0.0

- **One pack to install and update**
  - RvTools 3 follows RvTools v2 and Eclipse Nova and brings 205 nodes into one installation. It includes 100 nodes from Eclipse Nova, 59 from Eclipse Advanced, 15 from Smart Model Loader Nova, 12 from SmartLLM Nova, 6 from Sol-Attn and 13 new nodes.
  - RvTools can reuse verified Eclipse model records, SmartLLM Nova downloads and saved Eclipse Advanced scene analyses. Updates preserve your edits to bundled tasks, templates, presets and themes.
  - New installations start with Ocean. Choose Midnight in **Settings → RvTools → Appearance → Node design** for a darker palette.
  - Try nine examples in `workflows/` without downloading model weights. Open `workflows/timeline.json` to preview a six-second cut.

- **New nodes**
  - Open **Workflow Migrator** in `workflows/migrate.json` to scan files or a folder, review proposed changes and download converted copies.
  - Each of the four media editors below includes **Inputs** for linked settings, **(Pipe)** for editing and **Outputs** for results.
  - **Character Studio** builds a photo series from identity, wardrobe, proportions and pose references. Resume unfinished shots, compare takes and send individual picks or entire takes downstream.
  - **Video Timeline Creator** combines shot planning, prompts, transitions and motion guidance. Preview cuts with the soundtrack and use isolated vocals for lip-sync while keeping the original mix.
  - **Load Video** lets you trim and reorder clips, add overlays and preview the joined playlist.
  - **Load Image Timeline** lets you set crops and transitions per image. The pipe keeps the originals and the images output provides a fitted batch.

- **Workflow compatibility**
  - Scan older workflows before opening them. Twelve earlier RvTools node IDs now have different sockets or settings. Check the converted links, models, tasks and widget values before queuing.
  - For **Ready** files, choose **Back up & update** to save and verify copies in `RvTools Backups/` before replacing the originals.
  - Workflow Migrator reconnects supported context and Smart LM nodes and converts older integer, float, boolean and string controls to ComfyUI primitives.
  - For supported versions of Load Video and Load Image Timeline, the migrator connects **Inputs → (Pipe) → Outputs** and preserves the editor’s ID, selection and settings.
  - On a workflow copy, rebuild standalone character reference, sheet and shot planning steps in Character Studio. Move standalone timeline planning and motion controls to Video Timeline Creator. Choose the loader preset in Smart Model Loader.
  - Replace Image Snapback with ComfyUI’s built-in Ideogram 4.6 Snapback.
  - Install ComfyUI-KJNodes for workflows that use Set and Get.
  - KSampler (Kargim) keeps the seven inputs and seven outputs of Eclipse Nova’s Kargim Classic. Workflows using the separate panel version need manual conversion.

- **Fixes in nodes from earlier packs**
  - IF A Else B handles empty branches and keeps mixed conditions in order. All three Any Multi-Switch nodes skip empty nested values while keeping zero and false.
  - IO Slice & Dice keeps prompts, conditioning, filenames and latents matched to selected images across uneven batches. IO Load Image keeps sampler conditioning out of text outputs.
  - Save Images and Save Prompt pair each image with its own prompt file, including when a path contains commas.
  - Tile Assembly and Tile Decode & Assembly preserve transparency and flag missing or extra tiles before assembly.
  - Preview Video shows the paused clip for review. Continue resumes the same run.
  - Smart LM Loader and Smart Detection retain missing encoder filenames and show how to restore the files when opening a shared workflow.
