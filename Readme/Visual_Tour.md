# Visual tour of RvTools

[Home](../README.md)　/　[Find a node](#find-a-node)　/　[Character Studio](#character-studio)　/　[Video Timeline Studio](#video-timeline-studio)　/　[Timeline Creator](#video-timeline-creator)　/　[Media loaders](#media-loaders)　/　[Model managers](#model-managers)　/　[Walkthroughs](tours/README.md)　/　[Example files](../workflows/README.md)

Follow the numbered arrows to see what each control changes. The editors below use **Midnight**. Most other previews use **Ocean**. [Choose a theme](Node_Design.md) to match the pictures. Click any screenshot to enlarge it, or open **Read the numbered notes** in a panel guide for the text.

## Character Studio

The two pictures show the same shot from different takes. Blue **03** marks the shot for another render. The three green checks choose which images leave Studio. Choose **All takes · 4** to include the closer wave too.

[![Character Studio comparing two takes of shot 03. Callouts identify the blue render selection, Compare and the green output picks.](images/controls/character-studio-pipe.webp)](images/controls/character-studio-pipe.webp)

[Connect the three nodes](panels/CharacterStudio.md#connect-the-three-nodes) · [Crop a face](panels/CharacterStudio.md#identity) · [Extract an outfit](panels/CharacterStudio.md#wardrobe) · [Compare dressed views](panels/CharacterStudio.md#dressed-views) · [Describe poses](panels/CharacterStudio.md#pose-references) · [Review output](panels/CharacterStudio.md#generation-and-output)

## Video Timeline Studio

The six-second **North Pier** edit has three parts. The wide view in **Take 1** is still in the cut. **Compare** shows the closer **Take 2** on the right. Click **Use take** to keep it, then check where the lighthouse gives way to the waves in part 3.

[![Video Timeline Studio with arrows pointing to Retake part 2, Compare and Use take. The current view is on the left and a closer lighthouse is on the right.](images/controls/video-timeline-studio-pipe.webp)](images/controls/video-timeline-studio-pipe.webp)

[Connect the three nodes](panels/VideoTimelineStudio.md#connect-a-graph) · [Choose a model](tours/VideoTimelineStudio.md#choose-a-render-family) · [Add media](tours/VideoTimelineStudio.md#add-the-reference) · [Plan three shots](tours/VideoTimelineStudio.md#build-three-shots) · [Retake part 2](tours/VideoTimelineStudio.md#retake-the-middle-part) · [Review the cut](tours/VideoTimelineStudio.md#check-the-join-and-send-the-cut) · [Reopen a project](panels/VideoTimelineStudio.md#return-to-a-project)

## Video Timeline Creator

Open [timeline.json](../workflows/timeline.json), press **Run** and move to frame 48. The left pane holds shot 2’s prompt. The player shows DEPARTURE. The full timeline stays visible when you change tabs.

[![The current Timeline Creator with Find control in the header, a player next to the shot editor and Build preview below the timeline.](images/controls/video-timeline-creator-pipe.webp)](images/controls/video-timeline-creator-pipe.webp)

[Explore the five tabs](panels/Timeline.md#video-timeline-creator-pipe) · [Read the tracks](panels/Timeline.md#reading-the-tracks) · [Pin a prompt](panels/Timeline.md#preview-and-shot-editor) · [Choose a writing task](panels/Timeline.md#smart-lm-setup-in-creator) · [Play the six-second cut](tours/Timeline.md)

## Media loaders

The filmstrip and **Blend** preserve each source’s proportions. Portraits and squares use the full height of their slots, with the controls beside the picture. The output can have a different shape.

| [Load Video · Blend](panels/Video.md#load-video-pipe) | [Load Image Timeline · Blend](panels/Video.md#load-image-timeline-pipe) |
|:---|:---|
| [![A wide ferry clip leads into a portrait lighthouse clip. Both frames fit in the Blend panel.](images/playlist.webp)](images/playlist.webp) | [![A portrait ferry still leads into a wide lighthouse still. The filmstrip also includes a square view of the narrows.](images/controls/load-image-timeline-blend.webp)](images/controls/load-image-timeline-blend.webp) |
| Use [Build joined preview](tours/Media.md#find-a-starting-frame) to see how both clips fit the output. | Use the [Crop guide](tours/Media.md#frame-stills-for-a-video) to frame each still, then check **Review output**. |

Search for the name ending in **(Pipe)**. The middle node is collapsed in both pictures so you can follow the two `pipe` connections. Skip **Inputs** if you set everything in the editor. Find both helpers under **RvTools → Pipe**.

**[Load Video (Pipe)](panels/Video.md#load-video-pipe)** joins clips and keeps their sound. Connect **Load Video Outputs → video** to **Preview Video** or **Scene Detector**.

[![Load Video Inputs sends settings to Load Video (Pipe). Load Video Outputs exposes video, generation data, duration and a report.](images/controls/load-video-wiring.webp)](images/controls/load-video-wiring.webp)

**[Load Image Timeline (Pipe)](panels/Video.md#load-image-timeline-pipe)** arranges stills. On **Load Image Timeline Outputs**, choose `images` for a fitted batch or `pipe` to keep the originals and their crop and blend settings for **Image Timeline Video**.

[![Load Image Timeline Inputs supplies the canvas dimensions to Load Image Timeline (Pipe). Load Image Timeline Outputs provides a pipe, fitted images and a report.](images/controls/load-image-timeline-wiring.webp)](images/controls/load-image-timeline-wiring.webp)

[Try the editors](tours/Media.md) · [Convert a workflow with a retired loader](Workflows.md#what-gets-converted)

## Smart Model Loader

Which parts of a checkpoint reach the sampler? In this setup the loader supplies the model, CLIP and VAE. The sampler still controls steps, CFG and seed.

[![Five controls on Smart Model Loader, from the loader preset to the baked CLIP source](images/controls/smart-model-loader.webp)](images/controls/smart-model-loader.webp)

[Read the loader notes](panels/Models.md#smart-model-loader) · [KSampler Pipe](panels/Sampling.md#ksampler-pipe) · [KSampler Advanced](panels/Sampling.md#ksampler-advanced) · [KSampler (Kargim)](panels/Sampling.md#ksampler-kargim)

## Find a node

Choose a name to jump straight to its picture and notes. The [full catalog](Nodes.md) lists every socket, including those on smaller utility nodes.

| Area | Annotated previews |
|:---|:---|
| [**Models and adapters**](panels/Models.md) | [Smart Model Loader](panels/Models.md#smart-model-loader) · [CLIP Loader](panels/Models.md#clip-loader) · [LoRA Stack](panels/Models.md#lora-stack) · [Nunchaku PuLID Loader](panels/Models.md#nunchaku-pulid-loader) |
| [**Sampling**](panels/Sampling.md) | [KSampler Pipe](panels/Sampling.md#ksampler-pipe) · [Smart Sampler Settings](panels/Sampling.md#smart-sampler-settings) · [KSampler Advanced](panels/Sampling.md#ksampler-advanced) · [KSampler (Kargim)](panels/Sampling.md#ksampler-kargim) · [MiniMax H3 Scheduled Sol Attention Patch](panels/Sampling.md#minimax-h3-scheduled-sol-attention-patch) |
| [**Vision and masks**](panels/Vision.md) | [Smart LM Loader](panels/Vision.md#smart-lm-loader) · [Smart LM task editor](panels/Vision.md#smart-lm-task-editor) · [Smart Detection (Pipe)](panels/Vision.md#smart-detection-pipe) · [Detection to Bboxes](panels/Vision.md#detection-to-bboxes) · [BiRefNet Background Removal](panels/Vision.md#birefnet-background-removal) · [Detailer (Advanced)](panels/Vision.md#detailer-advanced) |
| [**Prompts**](panels/Prompts.md) | [Seed](panels/Prompts.md#seed) · [Wildcard Processor](panels/Prompts.md#wildcard-processor) · [String Multiline](panels/Prompts.md#string-multiline) · [Prompt Review](panels/Prompts.md#prompt-review) · [Smart Prompt](panels/Prompts.md#smart-prompt) · [Prompt Styler](panels/Prompts.md#prompt-styler) · [Danbooru Prompt Forge](panels/Prompts.md#danbooru-prompt-forge) · [Read Prompt Files](panels/Prompts.md#read-prompt-files) |
| [**Wireless routing**](panels/Routing.md) | [Get All Active](panels/Routing.md#get-all-active) · [Get First](panels/Routing.md#get-first) · [Mode Bridge Set and Fast Mode Toggle](panels/Routing.md#mode-bridge-set-and-fast-mode-toggle) · [Mode Bridge Get](panels/Routing.md#mode-bridge-get) · [Get All Active shared chain](panels/Routing.md#get-all-active-shared-chain) · [Get All Active member options](panels/Routing.md#get-all-active-member-options) · [IF A Else B](panels/Routing.md#if-a-else-b) |
| [**Images**](panels/Images.md) | [Load Image](panels/Images.md#load-image) · [Text Image with FX](panels/Images.md#text-image-with-fx) · [Image with FX](panels/Images.md#image-with-fx) · [Image Resize](panels/Images.md#image-resize) · [Image Filter Adjustments Advanced](panels/Images.md#image-filter-adjustments-advanced) · [Image Comparer](panels/Images.md#image-comparer) · [Image Selector](panels/Images.md#image-selector) · [IO Slice & Dice](panels/Images.md#io-slice--dice) · [Tile Split](panels/Images.md#tile-split) |
| [**Files and sizes**](panels/Files.md) | [Load Files From Folder](panels/Files.md#load-files-from-folder) · [Smart Folder](panels/Files.md#smart-folder) · [Smart Folder in Video mode](panels/Files.md#smart-folder-in-video-mode) · [Resolution Pipe](panels/Files.md#resolution-pipe) · [Save Images](panels/Files.md#save-images) · [Save Prompt](panels/Files.md#save-prompt) |
| [**Character Studio**](panels/CharacterStudio.md) | [Inputs and Outputs](panels/CharacterStudio.md#connect-the-three-nodes) · [Character Studio (Pipe)](panels/CharacterStudio.md#character-studio-pipe) · [Identity](panels/CharacterStudio.md#identity) · [Wardrobe](panels/CharacterStudio.md#wardrobe) · [Views](panels/CharacterStudio.md#dressed-views) · [Pose references](panels/CharacterStudio.md#pose-references) · [Generation and output](panels/CharacterStudio.md#generation-and-output) |
| [**Video Timeline Studio**](panels/VideoTimelineStudio.md) | [Inputs and Outputs](panels/VideoTimelineStudio.md#connect-a-graph) · [Video Timeline Studio (Pipe)](panels/VideoTimelineStudio.md#video-timeline-studio-pipe) · [Motion guides](panels/VideoTimelineStudio.md#reuse-a-foreground-or-motion-guide) · [Render and compare](panels/VideoTimelineStudio.md#render-compare-and-deliver) · [Saved projects](panels/VideoTimelineStudio.md#return-to-a-project) |
| [**Timeline Creator**](panels/Timeline.md) | [Video Timeline Creator (Pipe)](panels/Timeline.md#video-timeline-creator-pipe) · [Reading the tracks](panels/Timeline.md#reading-the-tracks) · [Preview and shot editor](panels/Timeline.md#preview-and-shot-editor) · [Smart LM setup in Creator](panels/Timeline.md#smart-lm-setup-in-creator) · [Image Timeline Video](panels/Timeline.md#image-timeline-video) |
| [**Media loaders**](#media-loaders) | [Load Video (Pipe)](panels/Video.md#load-video-pipe) · [Video Inputs and Outputs](panels/Video.md#load-video) · [Load Image Timeline (Pipe)](panels/Video.md#load-image-timeline-pipe) · [Image Timeline Inputs and Outputs](panels/Video.md#load-image-timeline) |
| [**Video**](panels/Video.md) | [Scene Detector](panels/Video.md#scene-detector) · [Scene Analysis Plan](panels/Video.md#scene-analysis-plan) · [Video Frame Consistency](panels/Video.md#video-frame-consistency) · [Upscale Video](panels/Video.md#upscale-video) · [Save Video with Generation Data](panels/Video.md#save-video-with-generation-data) |
| [**Conditioning**](panels/Guidance.md) | [Video Timeline Native Conditioning](panels/Guidance.md#video-timeline-native-conditioning) · [MiniMax H3 Segmented Conditioning (Pipe)](panels/Guidance.md#minimax-h3-segmented-conditioning-pipe) · [WAN LipSync Conditioning (Pipe)](panels/Guidance.md#wan-lipsync-conditioning-pipe) · [Append Video Clip](panels/Guidance.md#append-video-clip) |
| [**Saved runs**](panels/Runs.md) | [Video Run Storage](panels/Runs.md#video-run-storage) · [Video Loop Start](panels/Runs.md#video-loop-start) · [Load Video Run](panels/Runs.md#load-video-run) · [Part Prompt Editor](panels/Runs.md#part-prompt-editor) · [Loop Start](panels/Runs.md#loop-start) |
| [**Audio and captions**](panels/Audio.md) | [Load Audio](panels/Audio.md#load-audio) · [System Audio Recorder](panels/Audio.md#system-audio-recorder) · [Loop Calculator (Audio)](panels/Audio.md#loop-calculator-audio) · [Loop Align Silence](panels/Audio.md#loop-align-silence) · [Transcribe Audio](panels/Audio.md#transcribe-audio) · [Render Lyric Captions (Pipe)](panels/Audio.md#render-lyric-captions-pipe) |

## Model managers

| [Download Manager](panels/Downloads.md) | [Registry Manager (Beta)](panels/Registry.md) |
|:---|:---|
| [![Download Manager with a checkpoint, VAE and LoRA selected](images/controls/download-files.webp)](images/controls/download-files.webp) | [![Registry Manager showing the source and local status of Florence-2-large-ft](images/controls/registry-models.webp)](images/controls/registry-models.webp) |
| Pick individual files from Hugging Face or CivitAI and choose where each one goes. | Set up models for Smart LM and Smart Detection, verify local files and manage Docker runtimes. |
| [Destinations](panels/Downloads.md#choose-where-files-go) · [Queue and bundles](panels/Downloads.md#start-and-review-transfers) · [Use in caller](panels/Downloads.md#fill-a-loader-field) | [Local models](panels/Registry.md#register-an-existing-local-model) · [GGUF variants](panels/Registry.md#choose-a-gguf-variant) · [Docker Images](panels/Registry.md#check-docker-runtimes) |

## Get All Active and Any Multi-Switch

Which picture reaches the preview when one path is muted? Follow the three wires. With Daylight off, the lettering wins. Muting both edits sends the original through.

[![Get All Active connects Daylight, Labelled and Plate to Any Multi-Switch in priority order](images/controls/get-all-active.webp)](images/controls/get-all-active.webp)

[Follow the switch](panels/Routing.md#get-all-active) · [Mode Bridge Set and Fast Mode Toggle](panels/Routing.md#mode-bridge-set-and-fast-mode-toggle) · [Mode Bridge Get](panels/Routing.md#mode-bridge-get) · [Edit a shared chain](panels/Routing.md#get-all-active-shared-chain)

## Smart Folder

Pin the output folder to keep its naming controls in view while choosing the image size. In Video mode the same node also carries timing and context.

[![Smart Folder in Image mode with the output folder, date, size and seed controls marked](images/controls/smart-folder.webp)](images/controls/smart-folder.webp)

[Image settings](panels/Files.md#smart-folder) · [Video settings](panels/Files.md#smart-folder-in-video-mode) · [Resolution Pipe](panels/Files.md#resolution-pipe) · [Save Images](panels/Files.md#save-images)

## Smart LM Loader

To read a sign, choose OCR. To find the position of its letters, use Smart Detection with OCR With Region. Both examples start with the same picture.

[![Smart LM Loader set to Florence OCR, including the model, task, image handling and generation limits](images/controls/smart-lm-loader.webp)](images/controls/smart-lm-loader.webp)

[Read the loader notes](panels/Vision.md#smart-lm-loader) · [Edit a task](panels/Vision.md#smart-lm-task-editor) · [Smart Detection (Pipe)](panels/Vision.md#smart-detection-pipe) · [Compare the results](tours/Vision.md)

[↑ Find a node](#find-a-node)　·　[Browse all nine walkthroughs](tours/README.md)　·　[Open the nine example graphs](../workflows/README.md)
