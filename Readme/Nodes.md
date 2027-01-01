# Node catalog

[Home](../README.md)　/　[Visual tours](Visual_Tour.md)　/　[Example files](../workflows/README.md)　/　[Wiring guide](Workflows.md)

**208 registrations** · 206 Python nodes and two browser getters. Find [Character Studio](tours/CharacterStudio.md) under **🫦 RvTools → Character**. When inspecting a saved graph, compare its serialized ID and socket order. [Check older graphs before converting them](Workflows.md#converting-older-workflows).

## Jump to a task

| Task | Menu sections | Try it |
|---|---|---|
| Write and review | [Text](#text) · [Tools](#tools) · [Conversion](#conversion) | [Seeds and prompt lists](tours/Prompts.md) |
| Load and condition | [Loader](#loader) · [Conditioning](#conditioning) · [Pipe](#pipe) | [Load a model](tours/Models.md) · [Read a sign](tours/Vision.md) |
| Generate | [Sampler](#sampler) · [Model Patches](#model-patches) · [Settings](#settings) | [Sample a poster](tours/Models.md#render-the-poster) |
| Choose files | [Folder](#folder) · [Image loaders](#image--loaders) · [Save & Preview](#image--save--preview) | [Select frames](tours/Images.md#select-frames-from-a-batch) |
| Process images | [Batches](#image--batch-operations) · [Transforms](#image--transforms) · [FX & Color](#image--fx--color) · [Masks & SEGS](#image--masks--segs) | [Make a sign](tours/Images.md) · [Locate text](tours/Vision.md#locate-the-words) |
| Connect groups | [Router](#router) · [Modes](#router--modes) · [Typed Passers](#router--typed-passers) | [Wireless control](tours/Routing.md) |
| Edit a sequence | [Video](#video) · [Scene](#video--scene) · [Timeline](#video--timeline) · [Pipe](#pipe) | [Connect the media loaders](Visual_Tour.md#media-loaders) · [Play the cut](tours/Timeline.md) · [Retake a part in Studio](tours/VideoTimelineStudio.md#retake-the-middle-part) |
| Guide and render | [Guidance](#video--guidance) · [MiniMax](#video--minimax) · [WAN](#video--wan) · [Runs & Loops](#video--runs--loops) | [Render and resume](Workflows.md#video-timelines-and-saved-runs) |
| Align words and sound | [Audio](#audio) · [Captions](#video--captions) | [Work with recordings](tours/Media.md#check-a-line-of-captions) |
| Make a photo series | [Character](#character) · [Pipe](#pipe) | [Connect Studio](panels/CharacterStudio.md#connect-the-three-nodes) · [Review takes](tours/CharacterStudio.md#review-and-send-takes) |

**Reading a row**　Linked names open an annotated preview of the node. `?` marks an optional input. `[]` means a list output. `configuration` holds panel settings. An ellipsis indicates ports that expand as you add connections.

**Get First** and **Get All Active** resolve KJNodes variables in the browser. The prompt contains the selected producers. ComfyUI creates **Loop Iteration** internally during execution.

## Audio

[Trim audio and time captions](tours/Media.md#match-images-to-sound)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| [Load Audio](panels/Audio.md#load-audio) | `Load Audio [RvTools]` | `configuration`, `audio_in?`, `start_time?`, `duration?`, `enabled?` | `audio`, `duration` |
| [Loop Align Silence](panels/Audio.md#loop-align-silence) | `Loop Align Silence [RvTools]` | `configuration`, `audio?`, `fps?`, `context_length?`, `overlap_frames?`, `manual_targets?`, `image_count?` | `loop_positions`, `silence_report` |
| [Loop Calculator (Audio)](panels/Audio.md#loop-calculator-audio) | `Loop Calculator Audio [RvTools]` | `configuration`, `audio?`, `duration?`, `fps?`, `context_length?`, `overlap_frames?` | `loop_count`, `total_frames`, `duration` |
| [System Audio Recorder](panels/Audio.md#system-audio-recorder) | `System Audio Recorder [RvTools]` | `configuration` | `audio`, `wav_path`, `mp3_path`, `duration` |
| [Transcribe Audio](panels/Audio.md#transcribe-audio) | `Transcribe Audio [RvTools]` | `audio`, `configuration`, `vocals?` | `transcript`, `timing_json`, `srt`, `report` |

## Character

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| [Character Studio Inputs](panels/CharacterStudio.md#connect-the-three-nodes) | `Character Studio Inputs [RvTools]` | `model_pipe?`, `folder_pipe?`, `face?`, `outfit?`, `front?`, `rear?`, `scene?`, `mask?`, `poses?`, `width?`, `height?` | `pipe` |
| [Character Studio (Pipe)](panels/CharacterStudio.md#character-studio-pipe) | `Character Studio (Pipe) [RvTools]` | `configuration`, `pipe?` | `pipe` |
| [Character Studio Outputs](panels/CharacterStudio.md#connect-the-three-nodes) | `Character Studio Outputs [RvTools]` | `pipe` | `images[]`, `face`, `outfit`, `front`, `rear`, `masks[]`, `prompts[]`, `seeds[]`, `shot_ids[]`, `run_path`, `project_json`, `project_path`, `refined_path` |

## Conditioning

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| CLIP Text Encode (Advanced) | `CLIP Text Encode (Advanced) [RvTools]` | `clip`, `text`, `rebalance_preset`, `per_layer_weights`, `multiplier`, `renormalize`, `krea2_only_multiplier` | `conditioning` |
| Conditioning Zero Out | `Conditioning Zero Out [RvTools]` | `conditioning`, `max_tokens`, `model?` | `conditioning` |
| Text Encode MiniMax Music 3 | `Text Encode MiniMax Music 3 [RvTools]` | `clip`, `song_json`, `seed`, `max_duration`, `cfg_scale`, `top_k` | `CONDITIONING`, `seconds` |

## Conversion

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| Convert Primitive | `Convert Primitive [RvTools]` | `input`, `convert_to` | `output` |
| Convert to Batch | `To Batch [RvTools]` | `input` | `MATCHTYPE` |
| Convert to List | `To List [RvTools]` | `input` | `MATCHTYPE[]` |
| Indices to List | `Indices to List [RvTools]` | `configuration`, `indices?` | `indices` |
| Join | `Join [RvTools]` | `inputcount`, `delimiter?`, `input_1?`, `input_2?` | `output` |

## Folder

[Set a reusable output location](tours/Images.md#keep-the-result)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| Add Filename Prefix | `Add Filename Prefix [RvTools]` | `configuration`, `path_opt?`, `file_name_prefix?` | `string` |
| Add Folder | `Add Folder [RvTools]` | `path`, `configuration`, `folder_name?` | `string` |
| [Smart Folder](panels/Files.md#smart-folder) | `Smart Folder [RvTools]` | `configuration` | `pipe` |

## Image / Batch Operations

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| Batch Interleave | `Batch Interleave [RvTools]` | `batch_a`, `batch_b` | `images`, `count` |
| Batch Slice | `Batch Slice [RvTools]` | `image`, `configuration`, `start?`, `end?` | `image`, `count` |
| Get First Image | `Get First Image [RvTools]` | `image` | `image`, `count` |
| Get Last Image | `Get Last Image [RvTools]` | `image` | `image`, `count` |
| Image Batch Extend With Overlap | `Image Batch Extend With Overlap [RvTools]` | `configuration`, `source_images?`, `new_images?`, `overlap?` | `images` |
| Image Batch Strip | `Image Batch Strip [RvTools]` | `image`, `configuration`, `strip_count?` | `image`, `count` |

## Image / FX & Color

[Build the sign](tours/Images.md#make-the-sign)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| [Image Filter Adjustments Advanced](panels/Images.md#image-filter-adjustments-advanced) | `Image Filter Adjustments Advanced [RvTools]` | `image`, `configuration`, `image_ref?`, `upscale_by?` | `images / video[]` |
| [Image with FX](panels/Images.md#image-with-fx) | `Image with FX [RvTools]` | `background_image`, `input_image`, `configuration`, `mask?` | `image`, `mask` |
| [Text Image with FX](panels/Images.md#text-image-with-fx) | `Text Image with FX [RvTools]` | `configuration`, `background_image?`, `text_input?` | `image`, `mask` |

## Image / Loaders

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| [Load Files From Folder](panels/Files.md#load-files-from-folder) | `Load Files From Folder [RvTools]` | `configuration`, `seed_input?`, `width?`, `height?` | `images[]`, `masks[]`, `pipe[]`, `files[]` |
| [Load Image](panels/Images.md#load-image) | `Load Image [RvTools]` | `configuration` | `image`, `mask`, `pipe` |

## Image / Masks & SEGS

[Inspect a detection](tours/Vision.md#locate-the-words)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| [BiRefNet Background Removal](panels/Vision.md#birefnet-background-removal) | `BiRefNet Background Removal [RvTools]` | `media`, `model`, `fill_background`, `background_color`, `mask_threshold`, `blur_size`, `blur_size_two`, `device`, `precision`, `video_mask_batch`, `frames_per_batch?`, `max_resolution?`, `return_original_resolution?` | `images / video`, `mask` |
| [Detection to Bboxes](panels/Vision.md#detection-to-bboxes) | `Detection to Bboxes [RvTools]` | `image`, `configuration`, `data_opt?` | `mask[]`, `bboxes[]` |
| Mask to SEGS | `Mask to SEGS [RvTools]` | `mask`, `configuration`, `combined?`, `crop_factor?` | `segs` |
| SEGS Preview Simple | `SEGS Preview Simple [RvTools]` | `segs`, `configuration`, `fallback_image_opt?` | `SEGS[]`, `IMAGE` |

## Image / Save & Preview

[Compare and select pictures](tours/Images.md#select-frames-from-a-batch)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| [Image Comparer](panels/Images.md#image-comparer) | `Image Comparer [RvTools]` | `configuration`, `image_a?`, `image_b?` | `image[]` |
| Image Preview | `Image Preview [RvTools]` | `images`, `configuration` | `image &#124; mask[]` |
| [Image Selector](panels/Images.md#image-selector) | `Image Selector [RvTools]` | `images`, `configuration` | `images`, `indices` |
| [Save Images](panels/Files.md#save-images) | `Save Images [RvTools]` | `configuration`, `images?`, `pipe_opt?` | `images[]`, `files[]` |

## Image / Transforms

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| Image Align Size | `Image Align Size [RvTools]` | `image`, `configuration`, `mask?`, `divisor?`, `mode?`, `pad_fill?`, `resize_method?` | `image`, `mask`, `width`, `height` |
| Image Convert | `Image Convert [RvTools]` | `images`, `configuration` | `images` |
| Image Crop by Mask | `Image Crop by Mask [RvTools]` | `image`, `mask`, `configuration`, `target_width?`, `target_height?` | `image[]`, `mask[]` |
| [Image Resize](panels/Images.md#image-resize) | `Image Resize [RvTools]` | `image`, `configuration`, `mask?`, `width?`, `height?` | `image[]`, `mask[]`, `width`, `height` |
| Inset & Crop | `Inset & Crop [RvTools]` | `image`, `configuration`, `inset_top?`, `inset_bottom?`, `inset_left?`, `inset_right?` | `image[]` |
| Tile Assembly | `Tile Assembly [RvTools]` | `tiles`, `tile_pipe`, `configuration`, `padding?` | `image[]` |
| Tile Decode & Assembly | `Tile Decode & Assembly [RvTools]` | `samples`, `vae`, `tile_pipe`, `configuration`, `tile_size?`, `overlap?`, `padding?` | `image[]` |
| [Tile Split](panels/Images.md#tile-split) | `Tile Split [RvTools]` | `image`, `configuration`, `vae?`, `width_factor?`, `height_factor?`, `overlap_rate?`, `align_override?` | `images[]`, `tile_pipe` |

## Loader

[SDXL setup](tours/Models.md) · [Smart LM and detection](tours/Vision.md)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| [CLIP Loader](panels/Models.md#clip-loader) | `CLIP Loader [RvTools]` | `configuration` | `clip`, `clip_names` |
| [LoRA Stack](panels/Models.md#lora-stack) | `LoRA Stack [RvTools]` | `configuration` | `lora_stack` |
| LoRA Stack Apply | `LoRA Stack Apply [RvTools]` | `lora_stack`, `model?`, `clip?` | `model`, `clip`, `lora_names` |
| Nunchaku PuLID Apply | `Nunchaku PuLID Apply [RvTools]` | `model`, `pulid_pipeline`, `image`, `weight`, `start_at`, `end_at` | `model` |
| [Nunchaku PuLID Loader](panels/Models.md#nunchaku-pulid-loader) | `Nunchaku PuLID Loader [RvTools]` | `model`, `pulid_file`, `eva_clip_file`, `insight_face_provider` | `model`, `pulid_pipeline` |
| [Smart Detection (Pipe)](panels/Vision.md#smart-detection-pipe) | `Smart Detection (Pipe) [RvTools]` | `pipe`, `configuration` | `pipe` |
| [Smart LM Loader](panels/Vision.md#smart-lm-loader) | `Smart LM Loader [RvTools]` | `configuration`, `pipe_opt?` | `pipe` |
| Smart LM Unload | `Smart LM Unload [RvTools]` | `value` | `value[]` |
| [Smart Model Loader](panels/Models.md#smart-model-loader) | `Smart Model Loader [RvTools]` | `configuration`, `pipe_opt?` | `pipe` |
| VAE Loader | `VAE Loader [RvTools]` | `vae_name`, `disable_offload` | `vae`, `vae_name` |
| VAE Loader Video+Audio | `VAE Loader Video+Audio [RvTools]` | `video_vae`, `audio_vae`, `disable_offload` | `video_vae`, `audio_vae` |

## Model Patches

[Compare a patch](tours/Models.md#compare-a-video-model-patch)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| MiniMax H3 Chunk FeedForward | `MiniMax H3 Chunk FeedForward [RvTools]` | `model`, `enabled`, `chunks`, `min_tokens` | `MODEL` |
| MiniMax H3 Diff-Aid Text Modulation (Experimental) | `MiniMax H3 Diff-Aid Text Modulation (Experimental) [RvTools]` | `model`, `enabled`, `block_indices`, `strength`, `sigma_start`, `sigma_end`, `sigma_ramp`, `token_weight_mode`, `token_tail`, `cond_only` | `MODEL` |
| MiniMax H3 Fused Modulation | `MiniMax H3 Fused Modulation [RvTools]` | `model`, `enabled` | `MODEL` |
| MiniMax H3 Memory Efficient Sol Attention Patch | `MiniMax H3 Memory Efficient Sol Attention Patch [RvTools]` | `model`, `enabled`, `tau`, `min_tokens`, `strict`, `thresh_type`, `int8_qk`, `int8_pv`, `sink_conditioning`, `dense_blocks` | `MODEL` |
| [MiniMax H3 Scheduled Sol Attention Patch](panels/Sampling.md#minimax-h3-scheduled-sol-attention-patch) | `MiniMax H3 Scheduled Sol Attention Patch [RvTools]` | `model`, `enabled`, `tau_start`, `tau_end`, `curve`, `min_tokens`, `strict`, `dense_percent`, `thresh_type`, `int8_qk`, `int8_pv`, `sink_conditioning`, `dense_blocks` | `model`, `tau_graph` |
| Sol-Attn (sparse attention) | `Sol-Attn (sparse attention) [RvTools]` | `model`, `enabled`, `tau`, `min_tokens`, `strict`, `thresh_type`, `int8_qk`, `int8_pv` | `MODEL` |

## Pipe

[Trace the model pipe](tours/Models.md#render-the-poster)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| Concat Pipe Multi | `Concat Pipe Multi [RvTools]` | `inputcount`, `pipe_1?`, `pipe_2?`, `merge_strategy?`, `tensor_size_mismatch?` | `pipe` |
| IO Checkpoint Loader | `IO Checkpoint Loader [RvTools]` | `pipe?`, `model?`, `clip?`, `vae?`, `audio_vae?`, `latent?`, `steps?`, `cfg?`, `sampler_name?`, `scheduler?`, `flux_guidance?`, `clip_skip?`, `width?`, `height?`, `batch_size?`, `model_name?`, `vae_name?`, `lora_names?`, `seed?`, `denoise?`, `sigmas?` | `pipe`, `model`, `clip`, `vae`, `audio_vae`, `latent`, `steps`, `cfg`, `sampler_name`, `scheduler`, `flux_guidance`, `clip_skip`, `width`, `height`, `batch_size`, `model_name`, `vae_name`, `lora_names`, `seed`, `denoise`, `sigmas` |
| IO Detailer | `IO Detailer [RvTools]` | `pipe?`, `model?`, `clip?`, `vae?`, `positive?`, `negative?`, `bboxes?`, `segs?`, `detection?`, `seed?`, `sampler_name?`, `scheduler?`, `steps?`, `cfg?`, `denoise?` | `pipe`, `model`, `clip`, `vae`, `positive[]`, `negative[]`, `bboxes`, `segs[]`, `detection`, `seed`, `sampler_name`, `scheduler`, `steps`, `cfg`, `denoise[]`, `mask[]` |
| IO Generation Data | `Generation Data [RvTools]` | `pipe?`, `steps?`, `cfg?`, `sampler_name?`, `scheduler?`, `denoise?`, `clip_skip?`, `seed?`, `width?`, `height?`, `text_pos?`, `text_neg?`, `model_name?`, `vae_name?`, `lora_names?`, `path?`, `output_path?`, `filename_prefix?`, `fps?` | `pipe`, `steps`, `cfg`, `sampler_name`, `scheduler`, `denoise`, `clip_skip`, `seed`, `width`, `height`, `text_pos`, `text_neg`, `model_name`, `vae_name`, `lora_names`, `path`, `output_path`, `filename_prefix`, `fps` |
| IO Generation Data (Gated) | `Generation Data (Gated) [RvTools]` | `pipe`, `steps?`, `cfg?`, `sampler_name?`, `scheduler?`, `denoise?`, `clip_skip?`, `seed?`, `width?`, `height?`, `text_pos?`, `text_neg?`, `model_name?`, `vae_name?`, `lora_names?` | `pipe`, `steps`, `cfg`, `sampler_name`, `scheduler`, `denoise`, `clip_skip`, `seed`, `width`, `height`, `text_pos`, `text_neg`, `model_name`, `vae_name`, `lora_names` |
| IO Image Timeline | `IO Image Timeline [RvTools]` | `pipe?`, `images?`, `audio?`, `audio_encoder_output?`, `analysis_audio?`, `width?`, `height?`, `fps?`, `duration?`, `manual_transition_times?`, `video?`, `total_frames?`, `plan?`, `report?` | `pipe`, `images[]`, `audio`, `audio_encoder_output`, `analysis_audio`, `width`, `height`, `fps`, `duration`, `manual_transition_times`, `video`, `total_frames`, `plan`, `report` |
| IO KSampler | `IO KSampler [RvTools]` | `pipe?`, `model_1?`, `model_2?`, `vae?`, `positive?`, `negative?`, `latent?`, `image?`, `seed?`, `steps?`, `cfg?`, `sampler_name?`, `scheduler?`, `denoise?`, `tiled_decode?`, `alpha?`, `tile_size?`, `preview?`, `two_stage?`, `latent_upscale?`, `add_noise?`, `leftover_noise?`, `second_add_noise?`, `second_leftover?`, `start_step?`, `end_step?`, `second_start?`, `second_end?`, `second_steps?`, `second_cfg?`, `second_sampler_name?`, `second_scheduler?`, `second_seed?`, `seed_offset?`, `upscale_factor?`, `upscale_method?`, `second_denoise?`, `decode?` | `pipe`, `model_1`, `model_2`, `vae`, `positive`, `negative`, `latent`, `image`, `seed`, `steps`, `cfg`, `sampler_name`, `scheduler`, `denoise`, `tiled_decode`, `alpha`, `tile_size`, `preview`, `two_stage`, `latent_upscale`, `add_noise`, `leftover_noise`, `second_add_noise`, `second_leftover`, `start_step`, `end_step`, `second_start`, `second_end`, `second_steps`, `second_cfg`, `second_sampler_name`, `second_scheduler`, `second_seed`, `seed_offset`, `upscale_factor`, `upscale_method`, `second_denoise`, `decode` |
| IO Load Image | `IO Load Image [RvTools]` | `pipe?`, `image?`, `mask?`, `width?`, `height?`, `text_pos?`, `text_neg?`, `steps?`, `cfg?`, `sampler_name?`, `scheduler?`, `seed?`, `model_name?`, `base_path?`, `filepath?`, `filename?`, `source_name?` | `pipe`, `image`, `mask`, `width`, `height`, `text_pos`, `text_neg`, `steps`, `cfg`, `sampler_name`, `scheduler`, `seed`, `model_name`, `base_path`, `filepath`, `filename`, `source_name` |
| IO Lyric Captions | `IO Lyric Captions [RvTools]` | `pipe?`, `audio?`, `vocals?`, `lyrics?`, `corrected_lyrics?`, `timing?`, `corrected_timing?`, `background?`, `seed?`, `trim_start?`, `duration?`, `width?`, `height?`, `fps?`, `video?`, `srt?`, `report?`, `caption_review?` | `pipe`, `audio`, `vocals`, `lyrics`, `corrected_lyrics`, `timing`, `corrected_timing`, `background`, `seed`, `trim_start`, `duration`, `width`, `height`, `fps`, `video`, `srt`, `report`, `caption_review` |
| IO Pipe 12CH Any | `Pipe 12CH Any [RvTools]` | `pipe?`, `any1?`, `any2?`, `any3?`, `any4?`, `any5?`, `any6?`, `any7?`, `any8?`, `any9?`, `any10?`, `any11?`, `any12?` | `pipe`, `any1`, `any2`, `any3`, `any4`, `any5`, `any6`, `any7`, `any8`, `any9`, `any10`, `any11`, `any12` |
| IO Pipe 24CH Any | `Pipe 24CH Any [RvTools]` | `pipe?`, `any1?`, `any2?`, `any3?`, `any4?`, `any5?`, `any6?`, `any7?`, `any8?`, `any9?`, `any10?`, `any11?`, `any12?`, `any13?`, `any14?`, `any15?`, `any16?`, `any17?`, `any18?`, `any19?`, `any20?`, `any21?`, `any22?`, `any23?`, `any24?` | `pipe`, `any1`, `any2`, `any3`, `any4`, `any5`, `any6`, `any7`, `any8`, `any9`, `any10`, `any11`, `any12`, `any13`, `any14`, `any15`, `any16`, `any17`, `any18`, `any19`, `any20`, `any21`, `any22`, `any23`, `any24` |
| IO Sampler Settings | `Pipe IO Sampler Settings [RvTools]` | `pipe?`, `steps?`, `cfg?`, `sampler_name?`, `scheduler?`, `guidance?`, `denoise?`, `sigmas_denoise?`, `noise_strength?`, `upscale_value?`, `seed?`, `allow_overwrite?` | `pipe`, `steps`, `cfg`, `sampler_name`, `scheduler`, `guidance`, `denoise`, `sigmas_denoise`, `noise_strength`, `upscale_value`, `seed` |
| [IO Slice & Dice](panels/Images.md#io-slice--dice) | `Pipe Slicer & Dice [RvTools]` | `indices`, `image?`, `image_list?`, `latents?`, `pos_cond?`, `neg_cond?`, `pos_txt?`, `neg_txt?`, `filenames?`, `pipe?` | `indices`, `image`, `image_list[]`, `latents[]`, `pos_cond[]`, `neg_cond[]`, `pos_txt[]`, `neg_txt[]`, `filenames[]`, `pipe[]` |
| IO Smart Detection | `IO Smart Detection [RvTools]` | `pipe` | `segs[]`, `data[]`, `image[]`, `mask[]`, `preview[]` |
| [Load Image Timeline Inputs](panels/Video.md#load-image-timeline) | `Load Image Timeline Inputs [RvTools]` | `pipe?`, `width?`, `height?` | `pipe` |
| [Load Image Timeline Outputs](panels/Video.md#load-image-timeline) | `Load Image Timeline Outputs [RvTools]` | `pipe` | `pipe`, `images[]`, `report` |
| [Load Video Inputs](panels/Video.md#load-video) | `Load Video Inputs [RvTools]` | `pipe?`, `width?`, `height?`, `fps?`, `reference_range?` | `pipe` |
| [Load Video Outputs](panels/Video.md#load-video) | `Load Video Outputs [RvTools]` | `pipe` | `video`, `generation_data`, `duration`, `report` |
| MiniMax H3 Audio Plan Step Inputs | `MiniMax H3 Audio Plan Step Inputs [RvTools]` | `plan`, `conditioning_audio`, `image_batch`, `previous_frames?`, `timeline?`, `task_index?`, `audio_vae?` | `pipe` |
| MiniMax H3 Audio Plan Step Outputs | `MiniMax H3 Audio Plan Step Outputs [RvTools]` | `pipe` | `audio_slice`, `continuity_clip`, `has_continuity`, `source_image`, `has_start_guide`, `start_guide_frame_index`, `last_image`, `has_last_image`, `endpoint_frame_index`, `render_frames`, `crop_start_frames`, `keep_frames`, `prompt_index`, `conditioning_family`, `ref_image_size` |
| MiniMax H3 Segmented Conditioning Inputs | `MiniMax H3 Segmented Conditioning Inputs [RvTools]` | `clip`, `vae`, `source_image?`, `last_image?`, `segment_plan?`, `task_index?`, `prompts?`, `prompt_index?`, `conditioning_family?`, `has_start_guide?`, `start_guide_frame_index?`, `has_last_image?`, `endpoint_frame_index?`, `width?`, `height?`, `ref_image_size?`, `visual_condition_strength?`, `first_part_prompt?`, `step?` | `pipe` |
| Pipe Out Smart Folder | `Pipe Out Smart Folder [RvTools]` | `pipe` | `path`, `width`, `height`, `batch_size`, `latent`, `fps`, `frame_load_cap`, `context_length`, `overlap`, `skip_first_frames`, `select_every_nth`, `seed`, `loop_count`, `duration` |
| Smart Detection Prompt Pipe | `Smart Detection Prompt Pipe [RvTools]` | `user_input?`, `pipe_opt?`, `image?`, `seed_input?` | `settings` |
| Smart LM Output | `Smart LM Output [RvTools]` | `pipe` | `image[]`, `text[]`, `appearance`, `result_format`, `scene_prompts[]`, `cut_times`, `global_direction` |
| Smart LM Prompt Pipe | `Smart LM Prompt Pipe [RvTools]` | `user_prompt?`, `system_prompt?`, `pipe_opt?`, `images?`, `video?`, `frame_source?`, `seed_input?`, `srt?`, `duration?`, `cut_times?`, `face_image?`, `lora_stack?`, `outfit_image?`, `story_clips?` | `settings` |
| Video Timeline I/O | `Video Timeline I/O [RvTools]` | `timeline`, `reviewed_prompts`, `timing_review?` | `timeline`, `soundtrack`, `conditioning_audio` |
| [Video Timeline Creator Inputs](panels/Timeline.md#video-timeline-creator-pipe) | `Video Timeline Creator Inputs [RvTools]` | `pipe?`, `images?`, `reference_video?`, `audio?`, `timing_audio?`, `conditioning_audio?`, `soundtrack?`, `activity_audio?`, `scene_prompts?`, `global_prompt?`, `sound_description?`, `cut_times?`, `storyboard_duration?`, `width?`, `height?`, `settings?`, `source_guidance?`, `storage?`, `run_path?` | `pipe` |
| [Video Timeline Creator Outputs](panels/Timeline.md#video-timeline-creator-pipe) | `Video Timeline Creator Outputs [RvTools]` | `pipe` | `pipe`, `planner`, `images[]`, `reference_video`, `timing_audio`, `conditioning_audio`, `soundtrack`, `activity_audio`, `scene_prompts[]`, `global_prompt`, `sound_description`, `cut_times`, `duration`, `width`, `height`, `writer`, `timeline`, `prepare_guides`, `report` |
| [Video Timeline Studio Inputs](panels/VideoTimelineStudio.md#connect-a-graph) | `Video Timeline Studio Inputs [RvTools]` | `model_pipe?`, `patched_model?`, `model_2_pipe?`, `patched_model_2?`, `audio_vae?`, `infinitetalk_patch?`, `audio_encoder?`, `folder_pipe?`, `images?`, `reference_video?`, `audio?`, `timing_audio?`, `conditioning_audio?`, `soundtrack?`, `activity_audio?`, `scene_prompts?`, `global_prompt?`, `sound_description?`, `cut_times?`, `storyboard_duration?`, `width?`, `height?`, `caption_audio?`, `caption_start?`, `caption_review?` | `pipe` |
| [Video Timeline Studio Outputs](panels/VideoTimelineStudio.md#connect-a-graph) | `Video Timeline Studio Outputs [RvTools]` | `pipe` | `source`, `audio`, `fps`, `width`, `height`, `frames`, `duration`, `caption_context`, `run_path`, `generation`, `parts_json`, `report` |
| Video Timeline Outputs | `Video Timeline Outputs [RvTools]` | `timeline`, `appearance?` | `timeline`, `scene_prompts[]`, `scene_images[]`, `report`, `total_frames`, `fps`, `duration`, `model_family`, `description_prompts[]`, `soundtrack`, `conditioning_audio`, `writer_images[]`, `writer_prompts[]` |
| WAN LipSync Conditioning Inputs | `WAN LipSync Conditioning Inputs [RvTools]` | `model`, `model_patch`, `positive`, `negative`, `vae`, `audio_encoder_output_1`, `start_image`, `previous_frames`, `clip_vision_output?`, `audio_encoder_output_2?`, `mask_1?`, `mask_2?`, `width?`, `height?`, `length?`, `motion_frame_count?`, `audio_start?`, `audio_scale?` | `pipe` |
| WAN LipSync Conditioning Outputs | `WAN LipSync Conditioning Outputs [RvTools]` | `pipe` | `model`, `positive`, `negative`, `latent`, `trim_image` |

## Router

[Choose the active result](tours/Routing.md#follow-the-picture)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| Any Dual-Switch | `Any Dual-Switch [RvTools]` | `Input`, `input1?`, `input2?` | `*[]` |
| [Any Multi-Switch](panels/Routing.md#get-all-active) | `Any Multi-Switch [RvTools]` | `inputcount`, `any_1?`, `any_2?` | `*[]` |
| Any Multi-Switch Lazy | `Any Multi-Switch Lazy [RvTools]` | `inputcount`, `any_1?`, `any_2?`, `any_3?`, `any_4?`, `any_5?`, `any_6?`, `any_7?`, `any_8?`, `any_9?`, `any_10?`, `any_11?`, `any_12?`, `any_13?`, `any_14?`, `any_15?`, `any_16?`, `any_17?`, `any_18?`, `any_19?`, `any_20?`, `any_21?`, `any_22?`, `any_23?`, `any_24?`, `any_25?`, `any_26?`, `any_27?`, `any_28?`, `any_29?`, `any_30?`, `any_31?`, `any_32?`, `any_33?`, `any_34?`, `any_35?`, `any_36?`, `any_37?`, `any_38?`, `any_39?`, `any_40?`, `any_41?`, `any_42?`, `any_43?`, `any_44?`, `any_45?`, `any_46?`, `any_47?`, `any_48?`, `any_49?`, `any_50?`, `any_51?`, `any_52?`, `any_53?`, `any_54?`, `any_55?`, `any_56?`, `any_57?`, `any_58?`, `any_59?`, `any_60?`, `any_61?`, `any_62?`, `any_63?`, `any_64?` | `*[]` |
| Any Multi-Switch Mixed | `Any Multi-Switch Mixed [RvTools]` | `inputs?` | `output[]` |
| Any Passer | `Any Passer [RvTools]` | `input` | `output[]` |
| Any Passer Purge | `Any Passer Purge [RvTools]` | `input`, `Purge_VRAM` | `output[]` |
| [Get All Active](panels/Routing.md#get-all-active) | `GetAllActiveNode [RvTools]` | `type_filter`, `var_count`, `var_1`, `var_2`, `…` | `out_1`, `out_2`, `…` |
| [Get First](panels/Routing.md#get-first) | `GetFirstNode [RvTools]` | `type_filter`, `var_count`, `var_1`, `var_2`, `…` | `*` |
| [IF A Else B](panels/Routing.md#if-a-else-b) | `IF A Else B [RvTools]` | `on_true?`, `boolean`, `Purge_VRAM`, `on_false?` | `output[]` |

## Router / Modes

[Pair a bridge](tours/Routing.md#follow-the-controls)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| Fast Mode Switcher | `Fast Mode Switcher [RvTools]` | — | `oc` |
| [Fast Mode Toggle](panels/Routing.md#mode-bridge-set-and-fast-mode-toggle) | `Fast Mode Toggle [RvTools]` | — | `oc` |
| Fast Mode Toggle Native | `Fast Mode Toggle Native [RvTools]` | — | `oc` |
| [Mode Bridge Get](panels/Routing.md#mode-bridge-get) | `Mode Bridge Get [RvTools]` | — | — |
| [Mode Bridge Set](panels/Routing.md#mode-bridge-set-and-fast-mode-toggle) | `Mode Bridge Set [RvTools]` | — | `oc` |
| Mode Relay | `Mode Relay [RvTools]` | — | `oc` |
| Mute / Bypass Repeater | `Mute / Bypass Repeater [RvTools]` | — | `oc` |

## Router / Typed Passers

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| Audio Passer | `Audio Passer [RvTools]` | `audio` | `audio` |
| Basic Pipe Passer | `Basic Pipe Passer [RvTools]` | `pipe` | `pipe` |
| Boolean Passer | `Boolean Passer [RvTools]` | `input?` | `output` |
| Clip Passer | `Clip Passer [RvTools]` | `clip` | `clip` |
| Conditioning Passer | `Conditioning Passer [RvTools]` | `conditioning` | `conditioning` |
| ControlNet Passer | `ControlNet Passer [RvTools]` | `control_net` | `control_net` |
| Detailer Pipe Passer | `Detailer Pipe Passer [RvTools]` | `pipe` | `pipe` |
| Float Passer | `Float Passer [RvTools]` | `input` | `output` |
| Image Passer | `Image Passer [RvTools]` | `image` | `image` |
| Int Passer | `Int Passer [RvTools]` | `input` | `output` |
| Latent Passer | `Latent Passer [RvTools]` | `latent` | `latent` |
| Mask Passer | `Mask Passer [RvTools]` | `mask` | `mask` |
| Model Passer | `Model Passer [RvTools]` | `model` | `model` |
| Pipe Passer | `Pipe Passer [RvTools]` | `pipe` | `pipe` |
| SEGS Passer | `SEGS Passer [RvTools]` | `segs` | `segs` |
| String Passer | `String Passer [RvTools]` | `input` | `output` |
| VAE Passer | `VAE Passer [RvTools]` | `vae` | `vae` |
| WAN Model Passer | `WAN Model Passer [RvTools]` | `model` | `model` |

## Sampler

[Compare samplers](tours/Models.md#other-ways-to-sample)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| [Detailer (Advanced)](panels/Vision.md#detailer-advanced) | `Detailer (Advanced) [RvTools]` | `image`, `pipe`, `configuration` | `image[]`, `pipe` |
| [KSampler (Kargim)](panels/Sampling.md#ksampler-kargim) | `KSampler (Kargim) [RvTools]` | `allow_overwrite`, `steps`, `cfg`, `sampler_name`, `scheduler`, `denoise`, `tiled_decode`, `tile_size`, `preview_mode`, `seed`, `pipe?`, `model?`, `vae?`, `positive?`, `negative?`, `latent?`, `image?` | `pipe`, `model`, `vae`, `positive`, `negative`, `latent`, `image` |
| [KSampler Advanced](panels/Sampling.md#ksampler-advanced) | `KSampler Advanced [RvTools]` | `pipe`, `configuration` | `pipe` |
| [KSampler Pipe](panels/Sampling.md#ksampler-pipe) | `KSampler Pipe [RvTools]` | `pipe`, `positive`, `negative`, `configuration`, `latent?`, `image?` | `pipe`, `latent`, `image` |
| Qwen Image 2.1 Scheduler | `Qwen Image 2.1 Scheduler [RvTools]` | `steps`, `denoise`, `width`, `height`, `base_image_seq_len`, `base_shift`, `max_image_seq_len`, `max_shift`, `use_dynamic_shifting`, `time_shift_type`, `shift_terminal`, `num_train_timesteps`, `shift`, `pipe?`, `latent?` | `pipe`, `sigmas` |

## Settings

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| [Resolution Pipe](panels/Files.md#resolution-pipe) | `Resolution Pipe [RvTools]` | `configuration` | `pipe` |
| Resolution Scale | `Resolution Scale [RvTools]` | `width`, `height`, `configuration`, `factor?`, `divisible_by?` | `width`, `height`, `factor` |
| Smart Detection Settings | `Smart Detection Settings [RvTools]` | `model_name`, `task`, `quantization`, `user_input`, `confidence`, `nms_iou_threshold`, `detection_filter`, `select_index` | `settings` |
| Smart LM Settings | `Smart LM Settings [RvTools]` | `model`, `task`, `quantization`, `user_prompt`, `context_size`, `max_tokens`, `system_prompt?`, `result_format?` | `settings` |
| Smart Model Loader Settings | `Smart Model Loader Settings [RvTools]` | `template`, `model_mode`, `model_name`, `weight_dtype`, `clip_source`, `clip_type`, `clip_name1`, `clip_name2`, `clip_name3`, `clip_name4`, `clip_skip`, `vae_source`, `vae_name`, `audio_vae_source`, `audio_vae_name`, `loras`, `model_sampling`, `shift`, `base_shift`, `shift_video`, `shift_audio`, `sampler`, `steps`, `cfg`, `sampler_name`, `scheduler`, `denoise`, `flux_guidance`, `seed?`, `lcs_strength?`, `lcs_start_step?`, `lcs_end_step?` | `settings` |
| [Smart Sampler Settings](panels/Sampling.md#smart-sampler-settings) | `Smart Sampler Settings [RvTools]` | `configuration` | `pipe` |

## Text

[Review a list](tours/Prompts.md#review-a-list)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| [Danbooru Prompt Forge](panels/Prompts.md#danbooru-prompt-forge) | `Danbooru Prompt Forge [RvTools]` | `configuration`, `seed_input?` | `text` |
| Merge Strings | `Merge Strings [RvTools]` | `inputcount`, `Delimiter`, `return_as_list`, `string_1?`, `string_2?` | `string[]` |
| [Prompt Review](panels/Prompts.md#prompt-review) | `Prompt Review [RvTools]` | `configuration`, `prompts?`, `first_prompt?` | `prompts[]`, `first_prompt` |
| [Prompt Styler](panels/Prompts.md#prompt-styler) | `Prompt Styler [RvTools]` | `text_positive`, `configuration`, `text_negative?` | `text_positive`, `text_negative` |
| [Read Prompt Files](panels/Prompts.md#read-prompt-files) | `Read Prompt Files [RvTools]` | `configuration`, `seed_input?` | `prompt` |
| [Save Prompt](panels/Files.md#save-prompt) | `Save Prompt [RvTools]` | `configuration`, `text`, `filename_opt?`, `pipe_opt?` | `text[]` |
| [Smart Prompt](panels/Prompts.md#smart-prompt) | `Smart Prompt [RvTools]` | `configuration`, `seed_input?` | `prompt` |
| Split MiniMax Music 3 | `Split MiniMax Music 3 [RvTools]` | `configuration`, `song_json?` | `caption`, `lyrics` |
| Split YuE2 | `Split YuE2 [RvTools]` | `configuration`, `song_json?` | `style`, `lyrics` |
| String DeDuplicate | `String DeDuplicate [RvTools]` | `inputcount`, `dedup_inputs`, `weight_handling`, `string_1?`, `string_2?` | `text` |
| String from List | `String from List [RvTools]` | `list_input`, `configuration`, `index?` | `list item[]`, `size`, `wraps[]` |
| [String Multiline](panels/Prompts.md#string-multiline) | `String Multiline [RvTools]` | `configuration`, `input_string?`, `run_after?` | `string[]` |
| [Wildcard Processor](panels/Prompts.md#wildcard-processor) | `Wildcard Processor [RvTools]` | `configuration`, `wildcard_text?`, `substitutions?`, `seed_input?`, `run_after?` | `string[]` |

## Tools

[Try the seed controls](tours/Prompts.md#keep-a-variation)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| None | `None [RvTools]` | — | `value` |
| [Seed](panels/Prompts.md#seed) | `Seed [RvTools]` | `configuration` | `SEED` |
| Show Any | `Show Any [RvTools]` | `anything?` | `output[]` |
| Show Any Stop | `Show Any Stop [RvTools]` | `configuration`, `anything?` | `output[]` |
| Stop | `Stop [RvTools]` | `input` | `output[]` |
| [Workflow Migrator](Workflows.md#converting-older-workflows) | `Workflow Migrator [RvTools]` | `workflow_json?`, file and folder pickers | `converted_workflow`, `report` |

## Video

[Preview a trim](tours/Media.md#find-a-starting-frame)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| [Load Video (Pipe)](panels/Video.md#load-video-pipe) | `Load Video (Pipe) [RvTools]` | `configuration`, `pipe?` | `pipe` |
| Preview Video | `Preview Video [RvTools]` | `images`, `configuration`, `audio?`, `fps?`, `transition_plan?` | `images / video[]` |
| [Save Video with Generation Data](panels/Video.md#save-video-with-generation-data) | `Save Video Data [RvTools]` | `images`, `configuration`, `audio?`, `pipe_opt?`, `timing_opt?` | `images / video[]` |
| Split Video | `Split Video [RvTools]` | `video` | `images`, `audio`, `timing`, `report` |
| Trim to Shortest | `Trim to Shortest [RvTools]` | `configuration`, `images?`, `audio?`, `fps?` | `images`, `audio` |
| [Upscale Video](panels/Video.md#upscale-video) | `Upscale Video [RvTools]` | `video`, `configuration`, `resize_width?`, `resize_height?`, `audio?` | `video`, `report` |
| [Video Frame Consistency](panels/Video.md#video-frame-consistency) | `Video Frame Consistency [RvTools]` | `image`, `configuration`, `ref_image?`, `window_size?`, `reference_frame?` | `image[]` |

## Video / Captions

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| Apply Reviewed Lyric Captions | `Apply Reviewed Lyric Captions [RvTools]` | `footage`, `caption_review`, `audio?` | `video`, `srt` |
| [Render Lyric Captions (Pipe)](panels/Audio.md#render-lyric-captions-pipe) | `Render Lyric Captions (Pipe) [RvTools]` | `pipe`, `configuration` | `pipe` |

## Video / Guidance

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| Video AIO Preprocessor | `Video AIO Preprocessor [RvTools]` | `video`, `processor`, `frames_per_batch` | `prepared_video` |
| Video Guided Conditioning | `Video Guided Conditioning [RvTools]` | `plan`, `index`, `model`, `clip`, `vae`, `width`, `height`, `images?`, `audio_vae?`, `previous?` | `pipe`, `decoding` |
| Video Guided Decode | `Video Guided Decode [RvTools]` | `samples`, `vae`, `decoding`, `audio_vae?` | `images`, `audio` |

## Video / MiniMax

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| H3 Image Inputs | `H3 Image Inputs [RvTools]` | `require_images`, `images?` | `images[]`, `has_images`, `include_source_appearance` |
| MiniMax H3 Audio Plan Step (Pipe) | `MiniMax H3 Audio Plan Step (Pipe) [RvTools]` | `pipe`, `configuration` | `pipe` |
| [MiniMax H3 Segmented Conditioning (Pipe)](panels/Guidance.md#minimax-h3-segmented-conditioning-pipe) | `MiniMax H3 Segmented Conditioning (Pipe) [RvTools]` | `pipe`, `configuration` | `positive` |
| [Video Timeline Native Conditioning](panels/Guidance.md#video-timeline-native-conditioning) | `Video Timeline Native Conditioning [RvTools]` | `plan`, `index`, `clip`, `vae`, `width`, `height`, `images?`, `previous?`, `audio_vae?`, `reference_mode?` | `positive`, `latent`, `keep_frames`, `crop_start` |

## Video / Runs & Loops

[Keep and reopen a run](Workflows.md#video-timelines-and-saved-runs)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| Keep Calculator | `Keep Calculator [RvTools]` | `configuration`, `total_frames?`, `context_length?`, `overlap_frames?`, `image_loop_count?` | `frames_to_keep` |
| [Load Video Run](panels/Runs.md#load-video-run) | `Load Video Run [RvTools]` | `saved_run`, `storage?`, `backup?` | `source`, `audio`, `fps`, `width`, `height`, `frame_count`, `report`, `run_path`, `caption_context`, `model_family` |
| Loop Calculator | `Loop Calculator [RvTools]` | `images`, `configuration`, `total_frames?`, `context_length?`, `overlap_frames?` | `total_loops` |
| Loop Control | `Loop Control [RvTools]` | — | `control` |
| Loop End | `Loop End [RvTools]` | `loop`, `incomplete`, `value?` | `value`, `next_index`, `complete`, `run_path`, `report`, `audio`, `caption_context` |
| Loop Image Selector | `Loop Image Selector [RvTools]` | `loop_index`, `loop_positions`, `overlap`, `overlap_mode`, `inputcount`, `image_batch?`, `previous_frames?` | `ref_image`, `context_frames` |
| Loop Iteration | `Loop Iteration [RvTools]` | `state` | `loop`, `index`, `previous`, `plan`, `images`, `audio`, `conditioning_audio`, `prompts`, `first_part_prompt`, `width`, `height`, `reference_mode`, `visual_condition_strength`, `storage`, `render`, `report`, `fps` |
| [Loop Start](panels/Runs.md#loop-start) | `Loop Start [RvTools]` | `total`, `start_index`, `parts_per_queue`, `cache_iterations`, `initial_value?`, `stop_control?` | `loop`, `index`, `previous` |
| [Part Prompt Editor](panels/Runs.md#part-prompt-editor) | `Part Prompt Editor [RvTools]` | `configuration`, `run_path?` | `prompt_edits` |
| [Video Loop Start](panels/Runs.md#video-loop-start) | `Video Loop Start [RvTools]` | `storage`, `restart_part`, `parts_per_queue`, `reference_mode`, `visual_condition_strength?`, `plan?`, `previous?`, `run_path?`, `width?`, `height?`, `images?`, `audio?`, `conditioning_audio?`, `prompts?`, `first_part_prompt?`, `caption_audio?`, `caption_start?`, `stop_control?`, `prompt_edits?`, `caption_review?`, `creator_plan?`, `prepared_video?` | `loop`, `index`, `previous`, `plan`, `images`, `audio`, `conditioning_audio`, `prompts`, `first_part_prompt`, `width`, `height`, `reference_mode`, `visual_condition_strength`, `storage`, `render`, `report`, `fps` |
| Video Part Seed | `Video Part Seed [RvTools]` | `seed`, `index`, `increment` | `seed` |
| Video Run Gate | `Video Run Gate [RvTools]` | `generate`, `value?` | `value[]` |
| Video Run Info | `Video Run Info [RvTools]` | `source` | `fps`, `width`, `height`, `frame_count`, `duration`, `report` |
| [Video Run Storage](panels/Runs.md#video-run-storage) | `Video Run Storage [RvTools]` | `run_mode`, `disk_timeline`, `keep_files`, `output_directory` | `storage`, `generate`, `prepare` |

## Video / Scene

[Sample a scene](tours/Media.md#locate-a-scene)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| Apply Video Timeline Transitions | `Apply Video Timeline Transitions [RvTools]` | `source`, `context?`, `audio?` | `source` |
| Load Scene Analysis | `Load Scene Analysis [RvTools]` | `file` | `analysis` |
| [Scene Analysis Plan](panels/Video.md#scene-analysis-plan) | `Scene Analysis Plan [RvTools]` | `scene_plan`, `sampling`, `samples_per_scene`, `every_nth`, `max_frames`, `overlap`, `storage?`, `sample_fps?`, `max_windows?`, `memory_mb?`, `cuts_per_second?`, `preserve_source_boundaries?`, `save_run?`, `images?`, `image_assignment?`, `run_storage?`, `settings?` | `jobs`, `window_count`, `empty_descriptions`, `report` |
| Scene Analysis to H3 | `Scene Analysis to H3 [RvTools]` | `analysis?`, `performance_prompt?`, `jobs?`, `descriptions?`, `include_source_appearance?` | `manual_transition_times`, `next_part_prompts[]`, `main_prompt`, `first_part_prompt`, `report`, `scene_prompts[]` |
| Scene Description Collector | `Scene Description Collector [RvTools]` | `jobs`, `index`, `text`, `descriptions` | `descriptions` |
| [Scene Detector](panels/Video.md#scene-detector) | `Scene Detector [RvTools]` | `video`, `longest_side`, `threshold`, `window_width`, `min_content`, `min_scene_frames`, `gradual_threshold?`, `gradual_min_change?`, `manual_cut_times?`, `include_detected_cuts?` | `scene_plan` |
| Scene Frame Sampler | `Scene Frame Sampler [RvTools]` | `jobs`, `index` | `frame_source`, `context`, `assigned_image` |

## Video / Timeline

[Play the first cut](tours/Timeline.md#play-the-first-cut)　·　[Back to tasks](#jump-to-a-task)

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| [Append Video Clip](panels/Guidance.md#append-video-clip) | `Append Video Clip [RvTools]` | `images`, `keep_frames`, `fps`, `audio?`, `previous?`, `soundtrack?`, `storage?`, `generation_seed?`, `crop_start?` | `video`, `run_path` |
| Decode and Append Timeline | `Decode and Append Timeline [RvTools]` | `samples`, `vae`, `configuration`, `timeline?`, `crop_start?`, `keep_frames?`, `fps?`, `storage?`, `soundtrack?`, `generation_seed?` | `timeline`, `run_path` |
| Frame Timeline Loop Gate | `Frame Timeline Loop Gate [RvTools]` | `timeline`, `extensions` | `loop_timeline`, `has_extensions` |
| [Image Timeline Video](panels/Timeline.md#image-timeline-video) | `Image Timeline Video [RvTools]` | `pipe`, `configuration` | `pipe` |
| [Load Image Timeline (Pipe)](panels/Video.md#load-image-timeline-pipe) | `Load Image Timeline (Pipe) [RvTools]` | `configuration`, `pipe?` | `pipe` |
| Trim Frame Timeline | `Trim Frame Timeline [RvTools]` | `timeline`, `configuration`, `start?`, `count?` | `timeline`, `width`, `height`, `count` |
| [Video Timeline Creator (Pipe)](panels/Timeline.md#video-timeline-creator-pipe) | `Video Timeline Creator (Pipe) [RvTools]` | `configuration`, `pipe?` | `pipe` |
| [Video Timeline Studio (Pipe)](panels/VideoTimelineStudio.md#video-timeline-studio-pipe) | `Video Timeline Studio (Pipe) [RvTools]` | `configuration`, `pipe?` | `pipe` |
| Video Timeline Select | `Video Timeline Select [RvTools]` | `plan`, `native?`, `segmented?`, `wan?`, `guided?` | `value` |

## Video / WAN

| Display name | Serialized ID | Inputs and controls | Outputs |
|---|---|---|---|
| Video Timeline WAN Step | `Video Timeline WAN Step [RvTools]` | `plan`, `index`, `images`, `blend_mode`, `previous?` | `start_image`, `motion_tail`, `keep_frames`, `crop_start`, `audio_start`, `context_length`, `motion_frame_count`, `prompt` |
| [WAN LipSync Conditioning (Pipe)](panels/Guidance.md#wan-lipsync-conditioning-pipe) | `WAN LipSync Conditioning (Pipe) [RvTools]` | `pipe`, `configuration` | `pipe` |

[Back to tasks ↑](#jump-to-a-task)　·　[Open an example](../workflows/README.md)
