# Video Timeline Studio

[Home](../../README.md)　/　[Visual tour](../Visual_Tour.md#video-timeline-studio)　/　[Try the North Pier edit](../tours/VideoTimelineStudio.md)　/　[Node catalog](../Nodes.md#video--timeline)

Use Studio to build an edit, render it in parts and compare alternate takes. Keep [Video Timeline Creator](Timeline.md) for graphs that already use a separate planning and render loop. Studio uses the same shot editor and saved video checkpoints.

[Wiring](#connect-a-graph) · [Native Wan](#native-wan) · [Native LTX](#native-ltx-25) · [Build a cut](#make-the-first-cut) · [Audio](#choose-the-playback-audio) · [Motion guides](#reuse-a-foreground-or-motion-guide) · [Takes](#render-compare-and-deliver) · [Saved projects](#return-to-a-project)

To pan the ComfyUI canvas, hold the left mouse button and drag a group heading such as **Project**, **Project overview** or **Shot**. Empty space between controls, in the header, between takes, in the timeline toolbar and in the footer also works. Click a collapsible heading to open or close it. Panning works during rendering and stays off in the expanded editor.

## Connect a graph

**Video Timeline Studio Inputs → Video Timeline Studio (Pipe) → Video Timeline Studio Outputs**

[![The model pipe enters Studio Inputs on the left. Two pipe links connect the collapsed editor to Outputs, with source at the top right.](../images/controls/video-timeline-studio-wiring.webp)](../images/controls/video-timeline-studio-wiring.webp)

<details>
<summary>Read the numbered notes for Studio wiring</summary>

1. **Connect a model**　Connect Smart Model Loader to **Video Timeline Studio Inputs → model_pipe**. It supplies model 1, the text encoder, the video VAE and, for H3 or LTX, the audio VAE. Connect the final model after LoRAs and patches to **patched_model**. For native Wan you can also choose files inside Studio.
2. **Open Studio**　The editor is collapsed here to show the two links. Drop files in **Sources → Media library** or connect pictures, footage, recordings and prompts. Smart Folder and width and height overrides are optional.
3. **Send the cut**　Click **Output cut** to queue the selected takes through the connected workflow. Studio applies timeline transitions at delivery. A second transition node would apply them twice.

</details>

For a direct export, connect **Video Timeline Studio Outputs** to [Save Video with Generation Data](Video.md#save-video-with-generation-data).

| Studio output | Save input | What it carries |
|---|---|---|
| `source` | `images / video` | The selected cut with transitions applied. |
| `generation` | `pipe_opt` | The frame rate and generation metadata for the chosen parts. Use the separate `fps` output for other finishing nodes that take a number. |
| `audio` | `audio` | A separate soundtrack when available. For a VIDEO with embedded sound, leave **Audio input** off unless you want to replace it. |

The two input pairs work independently. Each patched input accepts a complete `MODEL` and replaces only the model from its pipe. Model 2 uses the encoder and VAEs from model 1. Single-stage renders skip the second pair. **WAN InfiniteTalk** also needs a single-speaker **infinitetalk_patch** and **audio_encoder**. Studio applies that speech patch to the selected model for each part.

| Stage | Loader pipe | Optional patched model | Example workflow |
| --- | --- | --- | --- |
| Model 1 or Wan HIGH | `model_pipe` | `patched_model` | **03** shared stack, then any active patches in **04–06** |
| Model 2 or Wan LOW | `model_2_pipe` | `patched_model_2` | **01 → Optional processing → Model 2 WAN Low** switches the whole **03B** group on or off. It starts muted. |

When leaving H3, turn off **04–06** and remove or disable H3 Turbo in **03** before using the shared loader. Load each LoRA once. Leave **03B** off for H3, LTX and single-model Wan. General two-stage sampling can use the second pair if you enable it.

## H3 first and last frames

Choose **First and last** with a compatible H3 model. Under **Sources**, set image assignment to **In order at scene cuts**. Add a starting picture for each shot and use **+ Last** beside a start to give it a [dedicated ending](#starting-and-ending-pictures). Leave **Target shots** on automatic and build the timeline.

For a continuous sequence, add the pictures as starts and leave all the **+ Last** slots empty. Two pictures give you one shot. With three pictures, the middle picture joins two shots. Ordered prompts, manual cuts and larger shot targets can add more shots. In **Prompts → Shot prompt**, set **Last frame** on any shot to override its ending. Older runs keep their previous closing frame when reopened.

For small H3 tests, try 512 × 288 or its portrait equivalent if you see blocks of color. For Wan 2.2 5B, try 832 × 480 or 480 × 832 if small frames show streaks. These are starting points, and you can still choose other sizes.

## Native Wan

Choose **Project → Model & size → Render family** and set **Wan guidance**. To change families in a saved run, choose **Branch project** first.

**Use connected inputs** uses the matching loader and any patched model. **Choosing a file in Studio overrides both connections for that stage**, including their LoRAs. The HIGH and LOW choices are independent. If you select an internal **Model 1** or **High-noise model**, choose **Text encoder** and **Video VAE** in Studio too. Use UMT5 XXL and match the VAE to the row below.

| Render family | Diffusion model and guidance | Video VAE | Frame rate |
| --- | --- | --- | --- |
| [Native Wan 2.1](https://huggingface.co/Comfy-Org/Wan-2.1/tree/main/split_files/diffusion_models) | Choose T2V (1.3B or 14B) for text, I2V 14B for a first frame, or the dedicated FLF2V 14B for first and last. Select **CLIP Vision H** for either image mode. | Wan 2.1 | 16 fps |
| [Native Wan 2.2 14B](https://huggingface.co/Comfy-Org/Wan-2.2/tree/main/split_files/diffusion_models) | Use the T2V high/low pair for text or the I2V high/low pair for either image mode. | Wan 2.1 | 16 fps |
| [Native Wan 2.2 5B](https://huggingface.co/Comfy-Org/Wan-2.2/tree/main/split_files/diffusion_models) | One TI2V model handles both text and first-frame shots. Try 832 × 480 at two seconds for a first test. | Wan 2.2 | 24 fps |

For a connected model 1, these **Smart Model Loader → Presets** work with the example internal LOW files. The presets use relative filenames, so check the selections if your models are in different folders.

| Shot | Loader preset | Studio’s **Low-noise model** |
| --- | --- | --- |
| Wan 2.2 5B, text or image | `Wan2.2_5B_TI2V` | None |
| Wan 2.2 14B, text | `Wan2.2_14B_T2V_High` | `wan/wan2.2_t2v_low_noise_14B_fp8_scaled.safetensors` |
| Wan 2.2 14B, image or two endpoints | `Wan2.2_14B_I2V_Remix_v3_High` | `wan/wan22RemixT2VI2V_i2vLowV30.safetensors` |
| Wan 2.1, first frame | `Wan2.1_14B_I2V_480p` or `Wan2.1_14B_I2V_720p` | None |

For **Wan 2.2 14B** with separate LoRAs, set both selectors to **Use connected inputs**. Pick HIGH in **03**, turn on **01 → Optional processing → Model 2 WAN Low** and choose the matching LOW file in **03B → Model**. Studio applies the sampling shift to both stages. LOW continues on the same latent at the project size without adding noise.

For four-step T2V, use **LoRA Stack → Presets** to pair `Wan2.2_14B_T2V_4step_High` in **03** with `Wan2.2_14B_T2V_4step_Low` in **03B**. For **Remix v3 I2V**, pair `Wan2.2_14B_I2V_4step_High` in **03** with `Wan2.2_14B_I2V_4step_Low` in **03B**. These presets use the Wan2.2-Lightning I2V A14B adapters. Skip extra acceleration LoRAs on already accelerated models.

- In **Render → Sampler & seed**, **Template** uses 10 high-noise steps and 10 low-noise steps for the dual model. **4 steps** uses 2 + 2 with CFG 1. Supply compatible accelerated weights or apply the matching LoRAs to both stages yourself. **Custom** lets you set the schedule, shift and split. At CFG 1, the negative prompt has no effect.
- For **First and last**, set **Reference** and **Last frame** in **Prompts → Shot prompt**. **Timeline → Part planning** sets the maximum part length. When one image-guided shot needs several parts, each continuation starts from the previous part’s last kept frame. The final part uses the closing image.
- Native Wan generates silent clips. Add a soundtrack for the final cut. For speech-driven lip sync, choose **WAN InfiniteTalk**. Studio plans and delivers it at **25 fps** to match the speech encoder. Keep the Studio frame rate connected through finishing and export.

## Native LTX 2.5

The **LTX2.5_22B_Dev_Distilled** preset includes the Dev transformer, distilled LoRA, projected text encoder and both VAEs. For footage-driven generation, **LTX2.3_22B_Dev_Union_Control** and **Wan2.1_1.3B_VACE** supply the base models for their respective Studio modes. Select the Union Control adapter in Studio when using LTX 2.3.

Select **Project → Model & size → Native LTX 2.5**. To switch families on a saved run, choose **Branch project** first. In Smart Model Loader use the [2.5 transformer](https://huggingface.co/Lightricks/LTX-2.5/tree/main/diffusion_models), [projected Gemma 4 12B](https://huggingface.co/Lightricks/LTX-2.5/tree/main/text_encoders) as an external `ltxv` encoder, and the [2.5 video and audio VAEs](https://huggingface.co/Lightricks/LTX-2.5/tree/main/vae). The ComfyUI templates use Distilled. With Dev, the tested setup adds the [distilled sampling LoRA](https://huggingface.co/Lightricks/LTX-2.5/tree/main/loras) at strength 1 in the shared loader.

| LTX guidance | Setup |
|---|---|
| Text to video | Write the shot prompt and optional sound direction. Pictures remain available for drafting. |
| First frame | Assign a reference to each shot. For either this mode or text, enable **2× spatial upscale** to run eight steps at half size and three refinement steps with the [spatial model](https://huggingface.co/Lightricks/LTX-2.5/tree/main/latent_upscale_models). Turn it off for eight full-size steps. |
| First and last | Add a start and use **+ Last** to set its destination, or let the next reference supply it. Set **Prompts → Shot prompt → Last frame** to override it. Each pair gets a separate full-size pass. |

Studio samples video and sound together at 24 fps. Continuations trim the repeated frame and its audio together. When a first/last shot needs extra frames to reach the model’s frame interval, Studio fits the generated sound to the shot while preserving pitch. Leave the final soundtrack empty to hear the generated sound.

The template supplies the sampling schedule and CFG. Set **Base seed** in **Render → Sampler & seed**. To override one part, select it and set **Render → Takes & retakes → Part seed**. The spatial refinement uses seed 42. Under **Timeline → Part planning**, adjust the maximum seconds per part or group compatible prompts. Long image-guided shots continue from the preceding part’s final frame. Check each join because direction and appearance can change.

For motion transfer choose **LTX Union Control** at 25 fps with the [2.3 Union adapter](https://huggingface.co/Lightricks/LTX-2.3-22b-IC-LoRA-Union-Control) and a matching 2.3 model, or [WAN VACE](https://huggingface.co/Comfy-Org/Wan-2.1/blob/main/split_files/diffusion_models/wan2.1_vace_1.3B_fp16.safetensors) at 16 fps. Provide driving footage in **Sources**. Choose **Canny edges** for a first test.

### Starting and ending pictures

In **Sources → Media library → Images**, add the starting pictures first. Drop a closing picture on **+ Last** beside any start. For example, two starts with their own endings make two shots in an automatic stills-only timeline. Moving or replacing a start keeps its ending attached. Remove the ending alone to return to the usual sequence. Removing a start removes its pair from the draft. The files stay on disk.

Choose **First and last** in native Wan 2.1 FLF2V, native Wan 2.2 14B, native LTX, H3 or H3 lip-sync, or choose a VACE mode with both frames. For H3 use **In order at scene cuts**. Click **Build timeline** to apply library edits. The **Last frame** selector on a shot overrides its pair. Without either, the next shot supplies the end. At the final shot Studio uses the following library start when available, otherwise the shot's own start. Dedicated last images never advance the automatic starting sequence. Single-frame and text modes ignore them.

### Guided Wan models

Use the connected model, UMT5 XXL and the matching Wan VAE. **Sources → Motion control** sets up the guide. **Render → Sampler & seed** offers optional starting settings. Applying a preset switches to local single-stage sampling and leaves the seed alone. A sampling shift of zero keeps the connected model's shift.

| Family | What to provide | Sampling preset |
|---|---|---|
| WAN VACE · 16 fps | Wan 2.1 VAE and driving footage. **Reference only** uses a still for appearance. Frame modes guide the opening or both ends of each shot. **+ reference** keeps the appearance guide across splits. | UniPC, simple, 20 steps, CFG 4, shift 8 |
| WAN SCAIL Preview · 24 fps | Wan 2.1 VAE, one character picture per shot and footage or an NLF pose render. Optional CLIP Vision H adds appearance features. **Pose start** and **Pose end** specify fractions of denoising from 0 to 1. | DPM++ SDE, simple, 6 steps, CFG 1, shift 7. Load the LightX2V 14B I2V distillation LoRA on the patched input first. |
| Wan 2.2 5B Depth · 24 fps | Wan 2.2 TI2V 5B, Wan 2.2 VAE, WanVideoWrapper and `wan2.2-ti2v-5b-controlnet-depth-v1.safetensors` under `models/controlnet`. Add a start for image guidance or leave it empty for text. Use Depth Anything V2 with footage or supply a depth video. | UniPC, simple, 20 steps, CFG 5, shift 8. Start with depth strength 1 and block interval 3. |

For SCAIL **Align to reference**, build the shots with pictures before preparing the guide. Start with one visible performer. Enhanced pose rendering uses SCAIL-Pose, WanAnimatePreprocess, NLF weights and `vitpose-l-wholebody.onnx` plus `yolov10m.onnx` in `models/detection`. A supplied pose render bypasses these preprocessors.

Try a short test before rendering a full SCAIL project. DPM++ SDE can evaluate the model twice per step, and moving 14B weights between RAM and VRAM can make even six steps slow. Check the first frames for artifacts. The VACE anchors also guide the model without guaranteeing an exact pixel match.

## Video Timeline Studio (Pipe)

[![Part 2 has two takes. The arrows mark Retake part 2, Compare and Use take.](../images/controls/video-timeline-studio-pipe.webp)](../images/controls/video-timeline-studio-pipe.webp)

<details>
<summary>Read the numbered notes for Video Timeline Studio</summary>

1. **Retake one part**　Choose the middle block on the Parts track. Edit its prompt or seed and leave **Retake range** on **Only this part** to keep the surrounding takes.
2. **Compare the framing**　Select **Take 2** and open **Compare**. The wider shot on the left is in the cut. The closer view on the right is a candidate.
3. **Keep the new take**　Choose **Use take** and check the next boundary with **Join**. The green check marks the take that **Output cut** will send downstream.

</details>

## Make the first cut

Click **New project**, enter a name or keep **Untitled**, then choose the render family in **Project → Model & size**. The first file upload creates the project folder under Smart Folder or `output/runs` and puts the file in `sources/`. Studio adds a number if the name is taken. **Save project** writes the editable `project.json` there. You can also save an empty project before uploading anything.

If you connect an image generator, **Save project** stores its images as PNGs in `sources/`. Once all connected images are saved, **Calculate parts**, prompt generation and rendering use those copies. **Build timeline** reads the connected batch again to discover new slots. To update an existing saved slot before rendering, open its thumbnail in **Sources → Media library**, click **Reset**, then **Build timeline** and **Save project**.

In **Sources → Media library**, drag files over **Images**, **Footage** or **Recordings**. Drop on the heading, the **+** or empty space to add files. Drop directly on a thumbnail to replace that source. **Foreground** and **Motion guide** each take one video. The highlighted card shows **Add** or **Replace** on the side away from the pointer. If you miss a card inside Studio, the canvas stays unchanged.

- **Project** shows the current setup. Click an overview row to go to its controls. Use **All controls** to search the five tabs. Pinned sections keep controls at the top. Stacked sections expand in place.
- **Sources** keeps pictures and footage in wrapping rows. Open **Motion control** to choose a guide and set up its preparation. Set the timing, vocal guide and final mix separately under **Audio routing**.
- **Timeline** sets the source, shot count, timing and transitions. **Build timeline** applies changes to source order and ordered prompts. Drag a cut for fine adjustments. **Part planning** sets the render limits, grouping and warmup available for the selected model.
- **Prompts** opens with **Global direction** for shared instructions, sound and the Story card. **Shot prompt** edits one shot. **Grouped prompt** shows the text for a render part after **Calculate parts**. In **Smart LM** setup, **Match model** uses the bundled Wan 2.2 writer for native Wan and the LTX 2.3 I2V writer for native LTX 2.5. Select a different task to override it.
- **Render** contains **Sampler & seed**, **Part timings**, **Takes & retakes** and **Review & output**. For local sampling controls turn off **Use loader settings**. The first part uses the base seed. **Increment by part** adds the zero-based part index, even on resume. A part seed overrides that calculation. A retake that uses only part seeds leaves the next base seed and the recall button unchanged.

  In **Render → Sampler & seed**, use **−** and **+** to adjust the base seed by one. The dice choose one random base for each render or retake. The recycle button recalls the last base seed. The pin creates a new fixed random seed. Type `-1`, `-2` or `-3` to randomize, increment or decrement the base per render.

Choose **Timeline → Build timeline → From video**. With **Target shots** at **-1**, the default in new projects, Studio keeps scene boundaries and divides long scenes into balanced, editable shots. **Default (s)** limits each automatic shot. Wan and LTX also respect shorter limits in **Timeline → Part planning**.

| Render family | Default limit per automatic shot | Continuous 22.7 s clip |
|---|---|---|
| H3 | 10 s | 3 shots |
| Native Wan or native LTX 2.5 | 5 s | 5 shots |
| WAN VACE, LTX Union Control or Wan 2.2 5B Depth | 5 s | 5 shots |
| WAN SCAIL Preview | 81 context frames at 24 fps, or 3.375 s | 7 shots |

Native Wan and LTX accept **Max part (s)** from 1 to 15 whole seconds. Native LTX runs at 24 fps. LTX Union Control runs at 25 fps and allows up to 60 seconds per part. Longer parts need more memory. VACE and SCAIL also respect **WAN context**. InfiniteTalk uses overlapping speech windows and keeps its existing shot timing.

For **WAN InfiniteTalk**, **Calculate parts** fits each render inside **WAN context**. The first part starts directly from its assigned picture. For later parts, choose **Timeline → Transitions → Motion**. To change one cut, select the outgoing shot and open **Selected transition**.

- Use **New shot** to change the pose or framing. Studio uses the incoming picture for the overlap and counts it toward **Later warmup (s)**. At 25 fps, a 1-second warmup in an 81-frame window with **WAN overlap** set to 9 leaves 56 visible frames. Studio discards 9 picture frames and 16 generated frames. Zero seconds keeps just the hidden overlap. Warmup gives the model time to reframe, with no guarantee that it will follow the prompt.
- Use **Continue motion** for uninterrupted action. Studio supplies the last visible frames of the selected take and keeps the assigned picture as the appearance reference. With 9 overlap frames, up to 72 new frames fit. Automatic splits within a shot work the same way. At a shot boundary, only **Continue motion** carries the pose across.

**Render → Part timings → Render summary** shows the actual counts. Early cuts can have less preceding audio for warmup. A short sequence after a fresh cut can supply fewer motion frames. Studio discards hidden frames and unused end padding before joining the cut. **Branch project** to try these settings on a run saved with the older timing.

Enter **1** to keep one continuous shot with one prompt, or request a higher count. A positive count turns off automatic subdivision by duration. Scene boundaries, ordered prompts and manually edited timing still take priority. Existing projects keep their saved count.

**For lip-sync with cuts first**, leave **Ordered prompts** empty. Use **From video** for the clip's timing, or **From audio** for a recording. Enter your cut times in **Timeline → Detect scenes → Manual cuts (seconds)** or detect them from the footage. Click **Build timeline** and check the boundaries. With **describe** enabled for footage, choose **Prompts → Smart LM → Analyze sources**. Review the drafts and use **Apply to shot** or **Apply all**, then **Calculate parts**. You can do this without rebuilding the timeline.

**To write as you go**, set **Target shots** and **Default (s)** under **Timeline → Build timeline**. Leave **Ordered prompts** blank and click **Build timeline**. Open **Prompts → Shot prompt** and use **←** and **→** beside the shot number. Each arrow moves the playhead to the shot’s start and shows its assigned picture when available. With **Pin edit** on, the arrows in the card move the pin. The arrows below the player browse while keeping the prompt pinned.

**For a written list**, choose **Timeline → Build timeline → Story** and click **Edit story prompts**. This opens the Story card under **Prompts → Global direction**. Give Smart LM an optional **Story brief**. **Target shots** follows the number of nonblank lines in **Ordered prompts**. Clearing the list restores your previous target. On a fresh timeline, 35 prompts need 34 interior cuts for exact timing. Leave the cut list empty to distribute the shots. Studio flags excess cuts and a saved target above the prompt count.

Click **Build timeline** to apply the list, then **Prompts → Smart LM → Generate prompts** to develop the shots. You can also start with a brief and empty shots. **Analyze sources** describes the media independently of the list. Smart LM may include speaker labels such as `(S1)` and `(S2)` in H3 drafts. Studio keeps those labels when passing the draft to the next shot. You can edit them in **Shot prompt**.

**Calculate parts** reports shots missing a prompt or usable reference. Rendering checks only the parts you asked for. A picture used solely as a **Draft reference** in text-to-video mode cannot guide the render. A reviewed part prompt can cover its shots, and a video-driven edit can use its guide throughout without shot prompts.

**Skip tail frames** applies once to the end of the whole timeline when you click **Build timeline**. Leave it at **0** to keep every frame, including a partial final second. For example, enter **6** at 24 fps to remove the last quarter second of picture and sound. Studio uses the current render family's output rate. Rebuilding with the same value keeps the same end time. Set it back to **0** and rebuild to use the full duration again. Source files and prepared clips stay intact.

For an even split, turn off **cuts** under **Timeline → Detect scenes → Video uses** and leave **Manual cuts (seconds)** empty. Enabling **cuts** runs detection during **Build timeline**. If you merged everything into one unlocked shot covering the full video, **Build timeline** can split it again with **Target shots** at **-1**. The first shot keeps the merged text. The new shots start with empty prompts.

Use **Reset timeline** beside **Build timeline** to start over in the same project. Both choices keep your sources, trims, prepared videos, global direction, ordered prompts, manual cut times and settings.

- After rendering, choose **Clear takes only** to unlock the render settings. This keeps your shots, prompts, drafts and per-part overrides. Change the settings, then render part 1 again.
- Choose **Clear timeline** to clear the takes and all shots, including locked shots, their prompts and drafts, calculated parts and per-part overrides. Adjust the timing settings and click **Build timeline**.

**Undo** restores the edit. The previous run stays available through **Project → Open run**. Use **Save project** to keep the new draft when reopening the project.

A shot is an editing unit. A part is one model render. H3 video-to-video starts with **Timeline → Part planning → Max part (s)** at 10. Warmup adds hidden frames inside the model capacity. A smaller part limit or longer warmup can require additional parts. Click **Calculate parts** and check **Render → Part timings** before rendering.

After **Build timeline**, click **Render part 1** to calculate the plan and sample only the opening part. This is a quick way to check a new setup before committing to the full sequence. **Calculate parts** lets you review the same plan without sampling. **Resume unfinished** renders all missing parts in order. If a later part is disabled, hover over the button to see which part needs to finish first.

For **H3 video to video** with **Motion outlines** or **Reference footage**, select Ref2VA weights in the shared loader. Memory use depends on the output size, guide video and warmup in the current part. If sampling runs out of memory, try **Project → Model & size → Resolution → 480p** and keep the aspect ratio. To shorten each render while retaining the shot prompts, lower **Timeline → Part planning → Max part (s)** and click **Calculate parts**. H3 still renders at least 124 frames per part, including warmup and padding.

New Studio projects start with **Timeline → Transitions → Motion** set to **New shot**. With H3 lip-sync and **First frame**, each shot starts from its assigned picture even when the previous shot used the same picture. A long shot can still continue across multiple parts. Saved projects keep their motion settings.

For a long continuous take, try **Timeline → Part planning → Warmup → H3 anti-drift**. Start with **Native H3 → Active reference**, REF2VA weights and one picture. Use **Continue motion** across shots that share the same action. Splits within one shot qualify automatically. **Calculate parts** reports the number of protected joins. For a saved run, branch the project first.

Anchor Protection holds the scene’s first visible frame together with motion from the previous picked take. Keystone Attention gives that frame more influence on appearance and lighting. Each protected join uses 39 hidden frames (1.625 seconds) inside H3 capacity, in place of its ordinary motion guide. The cut keeps its edited length. A shorter preceding part uses the usual shorter guide. **New shot** or a different picture starts a fresh anchor.

The option starts off. It also works with **Native H3 with source audio** and **H3 lip-sync**. Supplied audio stays on its original clock. First and last guidance and H3 video to video keep their own controls. Expect extra sampling time and a small continuation file beside each eligible take. Keep those files with the run. For a change of pose or camera angle, use **New shot** to avoid a sudden jump.

To combine compatible short shots, choose **Automatic** under **Timeline → Transitions → Motion** and **Group timed shots** under **Timeline → Part planning**. Automatic can carry movement across cuts when the picture and source stay the same. To change one join, select the outgoing shot and enable **Timeline → Selected transition → Transition override**.

For **H3 lip-sync → First frame**, enable **Guide opening early** to ask H3 to cut from the assigned picture to the shot’s framing and starting pose during warmup. With two seconds of warmup, the prompt places the camera cut at **00:00.667**. The first 48 frames are discarded at 24 fps. Warmup gives the model time to change pose, but cannot guarantee the result.

Set **Opening warmup (s)** to zero and **Later warmup (s)** to three to keep the picture at the start and cue later fresh shots at **00:01.000**. Continuations, timed shot sequences and explicit part prompts keep their own instructions. Check **Grouped prompt** after **Calculate parts**. A saved run keeps its original prompts. Use **Branch project** to try new instructions separately.

For **H3 video to video**, open **Prompts → Global direction → H3 generation template** to preview or edit how H3 uses the target picture, motion guide and audio. You can open it with a rendered cut. Saving updates the shared template for new runs. Saved runs keep their original instructions. Smart LM uses its own task for source analysis.

Shots keep their source timing. Parts use whole output frames. A cut at 0.138 seconds lands after 3 frames at 24 fps, or 0.125 seconds. The rows line up at shared cuts. Hover over a part to see its frame count and rendered duration. Studio rounds up the end of the video to include the last fraction of a frame and fits saved audio to that length. Clicking a cut leaves its timing intact. Drag horizontally to move it.

Click the **Shots** row to edit text or the **Parts** row to inspect the corresponding render. **Grouped prompt** shows the final text even for a part containing just one shot. An explicit part override stays in effect until you choose **Rebuild from shots** and apply the draft.

Drag the lower-right corner of **Shot prompt** or **Reviewed draft** to change its height. The browser remembers each height separately and reuses it across shots and projects.

For singing, select the render family, then open **Prompts → Global direction** and click **Lip sync**. Studio adds instructions for following the current audio and resting during instrumental passages or silence. For **H3 lip-sync** it also asks the model to preserve the assigned picture’s subject, setting and lighting while following each shot’s pose and framing. Click again to add a missing line to an older prompt. Your existing text stays in place. Choose audio routing separately.

For H3, click **N/A** below **Global sound** to set both `overall_soundscape` and `non_diegetic_music` to `N/A`. Studio plays the routed soundtrack or silence, including on existing takes. New H3 renders still sample the joint video and audio latent, but Studio skips decoding the generated sound. The **Clear** button beside each shortcut empties only its own field. **Undo** restores the previous text.

For reference footage, use **Prompts → Smart LM → Analyze shot** to try [Scene Motion](Timeline.md#smart-lm-setup-in-creator) on one shot. Check the framing first, then any appearance details from the assigned picture, then the movement. **Analyze changed** prepares new drafts for unlocked shots whose inputs or analysis settings changed. This includes edits to the active task, such as switching **Measure framing** on or off.

## Choose the playback audio

To hear the footage, select **Original footage** and click **Build preview**. With **Master → Automatic** and **Soundtrack → Inherit**, Studio uses the trimmed footage’s audio when there is no separate recording. Reopening a run keeps these choices even if the saved motion guide is silent.

For H3 video to video and LTX Union Control, check **Sources → Audio routing → Audio mode**. **Generate model audio** keeps the model’s sound in the rendered cut unless you use the H3 **N/A** shortcut. To replace it on an existing take, set **Sources → Audio routing → Soundtrack** to **Video audio** and open **Cut so far**. This changes playback without sampling again. To have the recording guide movement, choose **Guide with conditioning track** before rendering. If Audio mode is locked, remove the last take or choose **Reset timeline → Clear takes only**.

## Reuse a foreground or motion guide

With a guided render family, **Sources → Motion control** has [two collapsible cards](../images/video-timeline-studio-motion.webp). In **Source motion**, choose the guide type and adjust the model controls. In **Guide preparation**, choose how Studio gets the control frames. You can set both up before adding footage. If the selected family has no motion guide, use **Model and size →** to switch families.

Open **Sources → Media library**. Each of the two extra slots accepts one video covering the combined, trimmed footage. The original footage still supplies cuts, timing and embedded audio. Adding a prepared video does not append another clip to the edit.

- **Foreground** accepts the subject on black. Drop a video here to skip BiRefNet. **Use for analysis** controls whether Smart LM sees the foreground.
- **Motion guide** accepts the final control frames. Click the guide type on the card or open **Sources → Motion control**. Choose **Motion outlines** for H3 outlines or **Pose** for a DWPose video before uploading. The model still needs any control patch or LoRA required by the mode.

For **Canny edges** and **Motion outlines**, the automatic processor retries empty maps with more sensitive thresholds (0.10 and 0.25). If the background has edges but the subject is missing, choose **Canny** and lower the thresholds manually. Explicit settings and supplied control videos stay unchanged. For **WAN SCAIL Preview**, use an NLF pose render with framing similar to your reference picture.

With an empty Footage row, a supplied foreground can provide the timing itself. A supplied guide alone can drive a render. Smart LM needs footage or a foreground to describe the subject.

Click **Prepare** on an empty slot as soon as you add footage. You can play and scrub the result before **Build timeline**. Preparing a clip leaves the shots, cuts and pending images alone.

On the **Motion guide** card, choose **Motion source → Foreground** to keep the background out of the outlines. Studio reuses the foreground or extracts it first. **Automatic** uses the foreground when background removal is enabled. **Original** keeps the background even if a foreground is ready. Changing the source clears the affected generated guide. Click **Prepare** again to replace it.

For H3, the **Guide** setting also has an **Automatic** option. Without a target image or visual prompt, that option previews the footage directly. Choose **Motion outlines** to prepare outlines before adding a target.

In **Sources → Motion control → Guide preparation**, enable **Prepare motion guide** to choose a processor for outlines. ComfyUI's **Canny** accepts thresholds from 0.01 to 0.99 in steps of 0.01. **CannyEdgePreprocessor** from ControlNet Auxiliary Preprocessors accepts integers from 0 to 255. Each processor remembers its own values.

Lower **High threshold** to pick up missing edges. Lower **Low threshold** to connect faint segments to stronger edges. Raising either value reduces detail. Keep Low at or below High. If dark sleeves disappear against black after background removal, try **Low 0.05** and **High 0.10** with ComfyUI's Canny, then prepare the guide again. Increase the values if too many fabric details appear.

Enabled steps also fill the slots when analysis or rendering needs a full clip. Sampling a few frames for analysis alone does not create an entire foreground video. You can follow each preparation step in the status bar.

Studio keeps generated clips in the project's `prepared/` folder. Changing the trim, source order or processing settings invalidates affected generated clips. **Clear** detaches the selected video and leaves its file on disk.

A saved run keeps its own render guide for retakes. To change it, clear the takes or choose **Branch project** for a separate draft.

### Match the motion to the render

Check **Sources → Motion control → Match motion fps** before preparing a guide. Studio shows the footage rate and the render family's rate. For example, 30 fps footage advances by 1.25 source frames per H3 frame at 24 fps. With matching enabled, Studio estimates the intermediate positions on the RGB footage or foreground before extracting outlines, depth or pose. Exact timestamps keep the original frame. Turn matching off to sample whole frames. Original footage, audio and shot times stay intact.

Under **Sources → Media library → Footage**, a status such as **24 → 25 fps · Preparation required** shows the next conversion. **VFR** means the intervals between frames vary. **Prepare fps** matches the trimmed footage and keeps its background visible, even when **Motion source** is set to **Foreground**. **Active** means Studio uses this copy for scene detection, background removal, Smart LM video analysis and motion guides. Click **Preview fps** to inspect it. The original clips remain available for trimming, audio and conversion to other rates.

You can skip manual preparation. Each action prepares only what it needs.

- **Build timeline** prepares matched footage when it needs scene detection. It leaves background removal and motion guides for later.
- **Foreground → Prepare** removes the background from the active footage. For example, two seconds at 30 fps give H3 48 frames to process at 24 fps.
- **Motion guide → Prepare** follows **Motion source**. It prepares the foreground first if needed. A supplied foreground or finished guide stays separate from the original footage.
- **Resume unfinished** prepares any missing inputs required by the render. If you change to a different frame rate, Studio starts from the original clips and regenerates affected foregrounds and guides.

Studio samples the trimmed playlist as one sequence. Interpolation stops at clip boundaries. The working copy contains pictures only, so the original recordings and embedded audio keep their own timing. If the source already has the required constant rate, Studio uses it directly. Supplied outlines, pose maps and other finished controls keep their existing pixels. Supply these at the model rate for the smoothest motion.

To switch models on a rendered project, choose **Branch project**, change **Render family** and click **Calculate parts**. Check the new frame counts, then **Resume unfinished**. Studio keeps the shot times, cuts and shot prompts. You can skip **Build timeline** and Smart LM. The branch reuses compatible foreground and footage files and prepares missing copies and generated guides before sampling. The earlier takes stay in the original project. Click **Save project** to keep the new branch.

For **H3 video to video**, **Timeline → Part planning → Use preceding source motion** follows the footage through automatic splits. The assigned picture stays active as the appearance reference. Studio uses the last 1, 5 or 22 visible frames of the selected take to guide the end of **Later warmup (s)**. It chooses the longest of those lengths that fits the warmup and the uninterrupted motion available. At 24 fps, half a second gives 12 hidden frames with guidance from the last 5. One second gives 24 with guidance from the last 22. Zero disables this handoff.

**Render → Part timings → Render summary** shows the frame counts after **Calculate parts**. H3 supports render lengths from 124 to 362 frames in steps of 17. If warmup and visible frames exceed **H3 capacity**, Studio splits the shot into more parts.

At 24 fps, 10 visible seconds and 2 seconds of warmup need 288 frames. H3 rounds up to 294. After decoding, Studio removes the first 48 and the last 6, keeping exactly 240. The extra end frames follow the next available source motion at continuous splits. Only visible frames can guide the next part. For exactly 10 visible seconds, **2.25 seconds** of warmup uses all 54 hidden frames at the start and leaves zero end padding. Shorter parts can need different padding.

A manual or detected cut, a new source clip, a changed reference or a per-shot **New shot** starts fresh. When there is less footage available than the requested warmup, Studio holds the first available pose for the remaining hidden frames. Turn the option off to hold the incoming pose for the entire warmup. If a pause appears just before a join, check the end of the outgoing take and its prompt. You can retake that part on its own.

## Render, compare and deliver

**Resume unfinished** generates missing parts in order. **Stop after part** finishes the current part and saves it.

Rendering just the next unfinished part also saves the pending prompts and seed overrides for later parts. Reopen the run to continue with those settings.

**Live** shows the KSampler still as each step runs. It can show the first frame of warmup. If you see only the progress bar, enable **Render → Sampler & seed → Live preview** and choose **Latent2RGB** in ComfyUI's preview method setting before queuing the next render. Studio reads this setting when you start a render or retake.

Switch to **Source** to see the input or **Cut so far** to play finished parts at preview size before final blends. Turn off **Live preview** to skip sampler stills and the extra encoding between parts.

1. Click a completed part. Change the part seed or prompt, then click **Retake part**. To carry its new motion forward, choose **Include following parts** before rendering.
2. Click a take to preview it. **Compare** plays the current cut on the left and the candidate on the right. **Join** loops the neighboring boundary. **Details** shows the recorded prompt and settings.
3. **Use take** changes the selection. Choose **Include following parts** to preview and pick the sequence from the same render. **Check join** means a preceding take changed. With short H3 parts, one warmup can use frames from several takes. Review each flagged join. **Project → Restore cut** restores the previous picks and keeps parts completed since that selection.
4. **Output cut** queues the workflow with the picked video. A normal workflow queue also uses the selected cut. Enable **Output completed prefix** under **Render → Review & output** to finish a partial run. Preview and retake actions stop at Studio.

Select a take under the preview and click **Remove take**. Removing a preview leaves the picked cut unchanged. If you remove a picked take with alternatives, choose its replacement in the dialog. If it is the only take for that part, the dialog lists the range that must be cleared to keep the cut continuous. Cancel and render a replacement first to keep later parts.

While rendered parts remain, **Project → Restore cut** reverses the removal. Removing the last take unlocks render settings in the same project and keeps your shots and prompts. Use **Undo** to bring the run back. The saved files stay on disk.

If a long shot spans several parts, picking a retake carries its shot prompt into unfinished parts of that shot. Studio keeps any manual part prompts. To replace one with the updated shot text, select that part and use **Grouped prompt → Rebuild from shots → Apply to draft**.

## Return to a project

In **Project → Project & runs**, choose **Open project → Refresh projects…**, then select the project. This restores the last saved edit, including unbuilt image changes, shots, prompt drafts, sampler settings and the linked run. Click **Save project** again after editing or starting a run to update the same `project.json`. A linked run supplies the latest completed takes.

Studio uses `<Smart Folder>/<project>/` or `output/runs/<project>/`. The folder stays fixed when the date changes. New projects with the same name get a numbered folder. Renaming a draft and saving it creates a separate copy. For a rendered project, use **Branch project** first.

- `sources/` holds dropped pictures, footage, recordings and supplied guides. On save, Studio also copies available older input files and captures connected media. **Reset** on a connected slot reads that input again.
- `prepared/` holds generated foregrounds, motion guides and lossless working copies for the frame rates you use. These copies can take considerable disk space on long clips.
- Each render run has its own subfolder. Keep the whole project in its original location, including hidden version and backup folders.

Choose **Open run → Refresh runs…**, then select a checkpoint from the same dropdown. Studio reads the saved canvas, timing, media and current picks. After reloading a workflow, use **Refresh takes** to reconnect its previews while keeping draft edits. Older checkpoints may lack the original video or individual shot drafts. A finished MP4 alone cannot supply these inputs.

For a remake, check **Timeline → Build timeline → Story**, then **Prompts → Global direction**. Studio keeps saved story briefs and ordered prompts. For older native H3 runs, it restores the ordered list and shared prompts when they reproduce every saved clip prompt. It can also read a brief directly connected to the story writer. A missing brief stays blank. If the archived list disagrees with the cut, the saved shot prompts remain available.

Choose **Reset timeline → Clear takes only** to keep the shot timing. Edit **Ordered prompts**, click **Build timeline**, then **Calculate parts** to check the assembled prompts. Locked shots, individual edits and explicit part overrides keep their own text. In **Sources → Media library**, a legacy recording saved identically for conditioning and playback appears once. **Audio routing** still lets you select a different track for either role.

For runs that use footage for cuts and audio, Studio reopens the original uploads when every clip still matches the saved file size and modification time. If a clip has moved or changed, you can still resume with the saved cuts and audio. Restore the original clips to analyze the footage again.

Changing the final soundtrack or a picture blend updates playback and delivery without sampling. Timing and conditioning changes can require a new run. **Calculate parts** shows where that run would start. **Resume unfinished** reuses compatible earlier parts.

Manual prompts and seed overrides follow the same shots when a timing edit changes their part numbers. For a shot split into several parts, each edit stays with its position within the shot. If a split disappears or the shot group changes, Studio asks you to **Calculate parts** before rendering. Check the warnings and use **Undo** to recover an unmatched draft. The original run keeps its saved prompts.

Save the ComfyUI workflow separately to keep the graph, model loaders and connections. Text field heights stay in the browser. **Branch project** keeps the saved sources and unlocks a separate model, canvas or grouping plan.

The output includes the run path, timing, caption context, generation pipe and **parts_json**. Use **parts_json** for the selected seed, effective prompt and settings of each part when mixing takes.
