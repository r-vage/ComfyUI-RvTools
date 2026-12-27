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
