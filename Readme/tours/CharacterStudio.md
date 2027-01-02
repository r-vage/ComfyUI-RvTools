# 08　Make a photo series in Character Studio

[← Video and audio](Media.md)　/　[All walkthroughs](README.md)　/　[Numbered controls](../panels/CharacterStudio.md)　/　[Node catalog](../Nodes.md#character)　/　[Workflow wiring](../Workflows.md#character-datasets)

In **Park walk**, you make a front view, a rear view and a seated wave. Then you try a closer wave and send both versions to a preview. The screenshots use a sample project with synthetic pictures. Bring a portrait and an outfit of your own. The bundled `studio.json` covers [wireless routing](Routing.md#run-the-studio).

[![Take 01 shows the whole seated figure. Take 02 frames the wave more closely. Only shot 03 is marked for regeneration.](../images/character-studio.webp)](../images/character-studio.webp)

[Wire the nodes](#wire-the-three-nodes) · [Try three shots](#try-three-shots) · [Choose a scene](#choose-a-scene) · [Plan poses](#make-the-shot-list) · [Review takes](#review-and-send-takes) · [Reopen a project](#keep-a-project-editable)

The node has five tabs. **Project** includes resolution, **Character** includes Identity, Wardrobe, Proportions and Views, and **Scene**, **Poses** and **Generation** prepare the shots. Use **Expand** in the header or right-click the node and choose **Expand Character Studio…** for more room. Both sizes use the same live controls. Closing the larger view keeps your edits. Use **Project → Save** to store them in the project.

## Wire the three nodes

Search for **Character Studio** in **🫦 RvTools → Character**. Select Qwen Image 2.1 with its text encoder and VAE in [Smart Model Loader](../panels/Models.md#smart-model-loader). Connect [Smart Folder](../panels/Files.md#smart-folder) to set a destination for new projects. Without it Studio creates projects directly in ComfyUI output.

```mermaid
flowchart LR
    M[Smart Model Loader] -->|model_pipe| I[Character Studio Inputs]
    F[Optional Smart Folder] -->|folder_pipe| I
    D[Optional integer inputs] -->|width and height| I
    R[Optional pictures and mask] --> I
    I --> E["Character Studio (Pipe)"]
    E --> O[Character Studio Outputs]
    O -->|images| P[Preview Image]
    O -->|images| S[Set pose_series]
```

You can leave all image inputs disconnected. Drop pictures directly into the editor or click **Add** in the relevant section. For a small workflow, connect `images` directly to **Preview Image**. In a grouped workflow, use KJNodes **Set** beside Outputs and **Get** in the receiving groups. The editor can open a run, preview guides and review pictures with the model disconnected. [See the three nodes on the canvas](../panels/CharacterStudio.md#connect-the-three-nodes).

## Try three shots

1. In **Project**, enter *Park walk*, choose a portrait size and click **New Run**. The example uses 1152 × 2048. Try a smaller size first if needed.
2. In **Character → Identity**, [crop a head](../panels/CharacterStudio.md#identity) and approve it. In **Wardrobe**, [extract the outfit](../panels/CharacterStudio.md#wardrobe) and approve it. Start with **Simple** under **Proportions**. You can try the two dressed references later.
3. In **Scene**, choose **Prompt only** and enter *A tree-lined park in soft afternoon light.* In **Poses**, choose **Manual prompt list** and paste the three lines below into **Directions**.

   ```text
   Stand facing the camera, arms relaxed, full length.
   Turn away to show the back of the hoodie, full length.
   Sit on a park bench and raise one hand in a wave. Look toward the camera.
   ```

4. Click **Build shots**. In **Generation**, select all three and click **Generate selected**. Wait for take 01 to finish.
5. In take 01, clear the blue render selection and mark **03**. Add *Frame from the waist up* to **Shot direction**, change **Shot seed** and click **Regenerate shot**. Take 02 now holds just that version.
6. Click **Compare** on shot 03. Choose **All takes · 4**, then **Review output · 4**. With **Preview Image** connected, **Queue picks** sends four images to it. [Inspect the selection](#choose-output).

## Project and resolution

[![Project shows two takes, four images and three picks above the project controls and a fixed 1152 by 2048 resolution.](../images/character-project.webp)](../images/character-project.webp)

### Share a resolution

- To use a single size across Studio and another stage, connect the same integer values to **width** and **height** on **Character Studio Inputs** and to that stage. Each connected edge overrides the corresponding Studio value when you save or generate. You can connect either edge independently.
- **Resolution → Use input** reads the connected values now. Smart Folder can supply either missing edge when it has dimensions enabled. Unspecified edges keep their local values. This button also works before **New Run**. It leaves the saved project unchanged until you save or generate.
- For a one-time copy from Smart Folder, connect only its pipe and click **Use input**. Later folder changes leave Studio's working size alone. For local sizing, choose a preset, megapixel target or fixed pixels in **Resolution**.

Check the size in the header before preparing the character views. A change clears size-dependent views and guides. Existing takes retain their original pixels. Generate a new take to use the new resolution. In a refinement branch, encode the selected image at its actual size.

## Prepare a character

| Editor section | What to do | What to check on the right |
|---|---|---|
| **Project** | Name the project. **New Run** captures connected pictures. You can also drop files onto the source controls. | Use **Load Run** to reopen an existing project. Revision `0` opens the latest save. |
| **Project → Resolution** | Choose the size here or click **Use input** to read connected dimensions. Older projects keep their last working size. | The header shows the working size. Use multiples of 32 for Qwen. |
| **Character → Identity** | Add a face. Use **Detect face** with an installed YOLO face detector or **Draw crop**. Choose **Crop** to keep the selected head, **Restore** for the original angle or **Generate face** for a new frontal portrait. | Check the hair, ears and chin. Keep collars and shoulders out of the reference. Click **Approve face** to use it. |
| **Character → Wardrobe** | Add a photo. Set **Include** and **Exclude** before clicking **Extract outfit**. One render creates the flat lay. | Check footwear, fabric and accessories. Choose **Approve outfit** when the candidate looks right. |
| **Character → Proportions** | Choose **Simple**, **Manual description** or **Proportions** in **Preparation**. | In **Proportions**, use **Preview guides** and **Compare** to inspect both views before sampling. In **Manual description**, enter the build in your own words. |
| **Character → Views** | In **Proportions** or **Manual description**, generate and approve the front first, then the rear. You can also import either finished view. | Review hands, clothing, height and face before approving. Use **+** or the dice to vary the next render. This changes **Base seed** across Studio and keeps existing shot seeds fixed. |

**Base seed** sits directly below **Face crop** in Identity and above the outfit image in Wardrobe. Both controls edit the same seed. [See Identity](../panels/CharacterStudio.md#identity) · [See Wardrobe](../panels/CharacterStudio.md#wardrobe)

### Restore a portrait

Draw a box around one head from the top of the hair to the chin. Leave a small margin around the ears. You can go straight to either action. Both start from the original photo and the current box, even after several previews.

- **Restore** asks Qwen to recover detail while keeping the original angle and expression.
- **Generate face** asks Qwen to create a fresh, centered portrait of that person looking directly into the camera. With no source photo, it uses your notes and the working canvas.

**Remove background** is off by default. **Detect face** and **Crop** keep the background within the selected box. To keep clothing out of the reference, enable **Remove background** and preview the crop again. To recover the background from the original, switch it off and repeat the crop. Previous approvals stay intact.

**Head isolated** means Studio placed the head on white. The cutout is square and keeps the head's proportions. A square crop in a 512 × 768 project produces a 512 × 512 portrait. Full-body views and shots still use 512 × 768. When enabled, removal also applies to portrait previews and to older face references used for new renders.

Studio uses a local 19-class SegFormer face parser in `models/face_parsing/` or an Anzhc HeadHair segmentation model in `models/ultralytics/segm/`. It downloads nothing. If **No head mask** appears, review the manual crop for clothing before approval.

Use **Shared identity** for features to keep in every picture. Put lighting and close-up framing in **Portrait instructions**. Only **Restore** and **Generate face** use those instructions. If an earlier run has a headshot prompt in **Shared identity**, click **Move to portrait**. This keeps the approved face. Changing shared identity clears dependent character views at the next save or generation.

**Use input** appears for connected sources. **Original** resets the crop and shows the imported portrait. **Detect face**, **Crop**, **Restore** and **Generate face** give temporary previews. You can try different crops and zoom levels without adding a revision to an existing project. **Save** records your settings. To keep the picture, click **Approve face** before you reload.

The **Approved faces** strip keeps each distinct approval. In an older workflow, click **Show approved faces** to find them in saved revisions. Choose **Use face 1** to return to the first face while keeping your current shots and takes. Changing the active face clears dependent full-body views. Approving a different front requires reviewing the rear again.

### Correct an outfit

Put colors, fabrics and other details you want in every shot in **Outfit details**. Use **Include** and **Exclude** for the flat lay only. For example, enter *both boots, silver pendant* in **Include** and *detached hair on the left, handbag on the right and its chain strap* in **Exclude**. You can leave either field empty. Excluding hair here leaves the character's hairstyle alone.

- Select **From source** and click **Extract outfit**. Qwen uses image 1 as a white canvas and image 2 as the original photo. Studio adds **Outfit details**, **Include** and **Exclude** to the extraction instructions on the first pass.
- If you want another pass, select **Edit flat lay**. Switching modes leaves the queue alone. Adjust **Include** and **Exclude**, then click **Render edit**. For removals, Qwen sees just the current outfit candidate. If you enter an item in **Include**, Studio also supplies the original photo as image 2 when it differs from the candidate. Describe the missing item and where it belongs.
- Open **Wardrobe instructions** to edit the starting prompt for either action. Both reset buttons restore just their own instructions. Your lists and shared outfit details stay in place. Use **Project → Save** to keep changes without running Qwen.

Review the candidate against the previous approval with **Compare**. Qwen can change small details during an edit. **Approve outfit** makes the new reference active. A different approval requires fresh dressed views and keeps earlier takes.

### Choose how to describe the body

- **Simple** uses the approved face and outfit. Skip Views and continue to Scene or Poses.
- **Manual description** adds **Body description** to both full-body views and every shot. Try *Slender build, large bust, narrow waist, wide hips.* Open **Views** to generate and approve the two views from this text. You can also go straight to Scene or Poses. Until you approve both views, shots use the face and outfit directly. Editing the description clears dependent views and keeps earlier takes.
- **Proportions** uses the selectors and two approved full-body views. Adjust the settings, preview the guides, then generate and approve the front followed by the rear. Changing a selector clears the dependent views.

**Body height** adjusts the relative lengths of the legs and torso while keeping the same framing. Try **Short** with **Slim** for shorter legs, **Medium** for balanced proportions or **Tall** for longer legs. **Unspecified** keeps the original guide. Check both guides before approving the new views.

Switching modes keeps the inactive description and selectors. Each mode uses views approved for that mode. In Generation, check the reference order and the text that will accompany each shot.

| [Preview the guides](../images/character-guides.webp) | [Compare the dressed views](../images/character-views.webp) |
|:---|:---|
| [![Front and rear guides shown together in Proportions](../images/character-guides.webp)](../images/character-guides.webp) | [![Approved front and rear views with their guide thumbnails underneath](../images/character-views.webp)](../images/character-views.webp) |
| **Preview guides** shows the shape before sampling. Check the shoulders, waist and leg length. | In **Views**, choose **Compare** and the rear thumbnail. Check the hood, seams and boots from both sides. |

### Match a render to its guide

**Edit silhouette** is on by default in Proportions. The front starts from the guide outline with room inside for Qwen to draw the person. Denoise is capped at 0.95 and can be lower for short schedules. Check **Last render** in Generation for the effective setting. Qwen uses the portrait for face and hair and fits the outfit to that shape. For the rear, Qwen uses the rear guide as a reference and shows the approved person from behind. If the front retains gray surfaces, turn off **Edit silhouette**, set denoise to 1 and regenerate the front.

At **Huge** and **Very huge**, Edit silhouette uses the head and shoulders from the approved front for the rear render. This reduces the chance of copying the front torso onto the back. Turn off Edit silhouette to use the whole front for that step. Pose renders and Outputs always use the full approved view.

You can edit an existing dressed view, including one from a saved run. In **Views**, use **Compare** to check the candidate against the guide.

1. Choose **Match with Qwen** beside the front. This optional second pass sends the original dressed render and the front guide. It asks for the same person, clothing and stance with the new proportions. Check the face and details closely. Changing **Base seed** and repeating starts from the original render.
2. Approve the edited front or use **Undo front edit**. If you already generated the rear, approving a changed front clears the rear approval and keeps the previous rear as an edit source. Choose **Match with Qwen** beside the rear and review it again. Try **+** before editing if front details carry over to the back. You can also generate a fresh rear.
3. If Qwen still misses the outline, **Fit to guide** beside the front or **Fit to guide** beside the rear adjusts visible torso widths on a copy without sampling. Use a centered, full-length figure on a plain light background with the arms held apart. Fitting can stretch garment details and skips the chest if the sleeves hide its outline. Use **Undo front fit** or **Undo rear fit** to return to the candidate before fitting.

The Qwen edit and the width adjustment are independent. You can use either one alone. Neither changes an approval until you approve the replacement. Changing the body controls keeps the previous renders available for Qwen edits. Changing the approved face, outfit or working size clears those edit sources.

| Qwen operation | Image 1 | Image 2 | Image 3 | Image 4 |
|---|---|---|---|---|
| Restore | Original face crop | — | — | — |
| Generate face | Head from the original crop, or a blank canvas for text alone | — | — | — |
| Simple pose or Manual description pose without both approvals | Canvas or scene | Face | Outfit | — |
| Manual description front | Canvas | Face | Outfit | — |
| Manual description rear | Canvas | Outfit | Approved front | — |
| Proportions front | Front guide | Face | Outfit | — |
| Proportions rear | Rear guide | Outfit | Approved front or its head and shoulders | — |
| Match front or rear with Qwen | Dressed render | Matching guide | — | — |
| Proportions pose or Manual description pose with both approvals | Canvas or scene | Approved front | Face | Approved rear |

The first picture sets the output size. Studio keeps the saved originals and full-size views. It limits larger secondary inputs to approximately one megapixel for Qwen conditioning. For a first check try 512 × 768. Increase the size before preparing the final character. The model may carry guide shading into clothing or hands. Review at full size and regenerate or supply a replacement when needed.

## Choose a scene

**Scene** keeps the approved character when you change the setting.

For a studio series, enter *plain white background* in **Environment**. A shot that names a park bench still asks for the bench on the white set. The next generation or retake uses the current environment, so you can keep your shot list.

- **Prompt only** uses the environment text. Try *A leafy park on a sunny day, light coming from the left.*
- **Describe scene** sends the source picture to a vision model. Choose a model, compatible task, context size and maximum response length. Click **Describe scene**, edit the draft and click **Use description** when you want to replace the current environment.
- **Masked placement** uses the original scene. Set **Frame X**, **Frame Y** and **Zoom** to choose a crop at the output aspect ratio. Draw a rectangle, paint and erase strokes, use a connected mask, or combine them. Supply the connected mask at the original scene dimensions. White marks the area to replace.

Click **Preview placement** and inspect the crop and mask thumbnails. Both use the same framing. Keep room for hands, feet and shadows. **Feather** softens drawn edges. Black regions keep the cropped scene pixels. Use **Edit framing** to adjust the composition again.

## Make the shot list

In **Poses**, choose one source and click **Build shots**. Rebuilding replaces the directions and clears gallery picks. Earlier takes stay available by shot position with their original prompt, seed and ID. If you shorten the list, the remaining positions reappear when you build a longer list again. To change one shot, use **Edit shot** and edit **Accepted direction** in place.

Changing the outfit keeps the body settings, silhouette guides, shot list and previous takes. Generate and approve the new dressed views in **Character → Views**. To reuse the same poses, go straight to **Generation**.

| Source | What goes into the review list |
|---|---|
| Single prompt | One direction and the base seed |
| Manual prompt list | One shot per nonempty line |
| Automatic Shot Planner | Set **Shots**, **Body position**, **Pose category**, **Framing** and **Expression** to build directions from the Shot Planner files. |
| Photo Series | Smart LM drafts from the brief or ordered cues, with the available scene, face and outfit |
| Pose references | Use **Add poses** repeatedly or select multiple images at once, up to 100. Choose a vision model and **Describe** to build one draft per picture with the I2PSave instruction. **Use input** replaces the list with connected pictures. |

In **Automatic Shot Planner**, choose **All**, **Everyday**, **Sports** or **Sexy** for the pose category. **Random** cycles through the expressions in `prompts/shot_planner/expressions.json`. Choose a specific expression to use it in every direction or **Off** to leave the expression unspecified.

[![Three shots requested in Automatic Shot Planner, filtered to seated everyday poses, wide framing and a smile. The earlier take remains in the gallery.](../images/character-planner.webp)](../images/character-planner.webp)

For three variations on the bench, try **Seated**, **Everyday**, **Wide** and **Smile**. The gallery still shows the earlier take while you set the filters. To start from specific pictures instead, [add pose references and review their descriptions](../panels/CharacterStudio.md#pose-references).

**Build shots** starts a fresh list of 1–100 directions. Studio cycles through matching poses and expressions independently until it reaches **Shots**. **Balanced** distributes shots across framings that have matching poses. If a fixed framing has no matches, change the framing, body position or category.

After building a list, **Analyze selected poses** or **Analyze this pose** refreshes drafts without replacing the plan. **Apply draft** accepts one reviewed direction. **Apply selected drafts** uses the nonempty drafts of checked shots. You can also type a direction. Attaching or replacing a pose picture preserves the accepted text and seed. The picture guides the description and stays out of the numbered Qwen inputs.

The automatic seed policy shares a seed for Single and Photo Series and assigns individual seeds to the other sources. Shared and per-shot choices override the policy when building the list. Edit **Shot seed** for an existing shot. The arrows move the shot with its ID, direction, seed, picture and takes.

## Review and send takes

### Render or regenerate

**Generation** uses the loader's sampler settings by default. Turn **Use loader sampler** off to set steps, CFG, denoise, sampler and scheduler. **Tiled VAE** reduces decode memory.

1. Choose shots in **Generation**. Blue marks control rendering. **Select all** and **Select none** apply to the plan. With a take open, **Select take** marks its shots, **Clear** clears all marks, and **Edit plan** returns to the complete list.
2. **Generate selected** starts one numbered take for the marked shots. **Stop after shot** finishes the current shot. ComfyUI's Stop interrupts immediately. The connected editor keeps each completed shot. If you regenerate a single shot while take 2 is paused, it goes into take 3. **Resume unfinished** can still finish take 2. With no pending batch, Resume renders missing or changed shots, including changes to the text encoder through **Smart Model Loader Settings**.
3. Choose a take in the right pane. Use **Numbers** to keep thumbnails on the right, or **Images** to move them to Generation. Selecting a thumbnail changes the preview. Mark a shot from an earlier take to reuse its saved direction and seed with the current character and scene. Early projects store the full prompt only. For those, Studio reuses the saved seed with the plan’s direction.
4. Edit **Shot direction** or **Shot seed** before generating. **Regenerate shot** renders just this shot. The seed buttons step down or up, randomize each run, reuse the last queued seed or create a fixed random value. **Base seed** applies to new plans and character renders. Existing shots have their own seeds.

### Choose output

Use **← →** to browse shots and **↑ ↓** to change takes. **Compare** shows the same shot position across takes. Choose a version to view it. When inspecting a reference, **Back to gallery** restores the last preview.

Green checks control downstream output. **Pick image** toggles the current picture. **Pick take** adds a batch. **All takes** includes every rendered version, including several versions of the same shot. For example, three complete ten-shot takes give 30 images. **Review output** lets you inspect the list, open any image and remove individual picks.

[![Output review groups the first three images under Take 01 and the second version of shot 03 under Take 02.](../images/character-review.webp)](../images/character-review.webp)

In **Park walk**, remove shot 03 from take 01 with **×** to send just the two standing shots and the closer wave. The full-length wave stays in the project. [See the blue and green controls](../panels/CharacterStudio.md#generation-and-output).

Until you choose a gallery selection, Studio automatically picks the newest render for each shot and sends them in plan order. Once you set or clear picks yourself, later renders keep that selection. Explicit selections go out by take number, then shot position. **Save** records your choices. **Queue picks** runs the active canvas with that selection. An ordinary ComfyUI queue also reads the selection without generating new Studio takes.

Outputs keeps images, masks, actual generation prompts, seeds and shot IDs in the same order. A take without placement has an all-black mask. Separate sockets return the approved face, outfit, front and rear where available, plus the relative run path and project JSON.

**Save finished images** by connecting `refined_path` to **IO Generation Data → output_path**, then its pipe to **Save Images → pipe_opt**. Use a simple filename prefix such as `photo`. To connect groups, feed `refined_path` into a KJNodes **Set** named `output_path` beside Outputs and use **Get** beside IO Generation Data. Send the files from Save Images to Save Prompt to put matching captions beside the PNGs.

Both `project_path` and `refined_path` are absolute folder paths. The first is the named project folder, and the second points to its `refined/` subfolder. The existing `run_path` still identifies the editable checkpoint directory relative to ComfyUI output.

If you use the separate **Character Studio – Qwen 2.1** workflow, `pose_series` carries the selected pictures. Before **Queue picks**, use **00 → Finishing stages** to choose **02 refinement**, **03 mouth**, **04 eyes**, **05 adjustments** and **07 TXT captions**. Group **06** always saves PNGs to `refined/`. Turn off all five switches to save the original picks.

## Keep a project editable

Enter a name before **New Run** or the first upload. Studio creates a folder with that name in the destination supplied by Smart Folder. For example, three new runs named *Harbor* in the same destination use `Harbor/`, `Harbor_1/` and `Harbor_2/`. Smart Folder controls the optional date in the parent path. Reopening or renaming an existing project keeps its original folder, including older timestamped paths.

| Folder | Contents |
|---|---|
| `sources/` | Imported pictures, masks and pose references |
| `approved/faces/` | Numbered face approvals. Outfit and character approvals appear in `approved/`. |
| `takes/take-01/` | The first batch of selected shots in this project |
| `takes/take-02/` | The next batch or single-shot retake. Numbers continue across outfits and rebuilt shot lists. |
| `refined/` | Finished images and matching captions. The saver creates this folder on the first write. |
| `project/` | The editable run, including `run.json`, earlier revisions, PNGs and full-precision NPY files |

For older projects that mixed several shot lists in one take folder, **Load Run** recovers earlier takes from the saved revisions. **Project → Save** organizes misplaced exports into the numbered folders. It checks each PNG against the project copy and leaves edited files in place.

The readable PNGs are independent copies. **Save** can recreate missing source, approval and take copies. Keep the entire project folder when moving a run. For early projects with only a timestamped folder, keep that folder too. Studio opens it in place and writes readable copies and finished images to a named folder beside it. The workflow alone cannot restore the media on another machine.

Stopping an outfit or character render before it finishes leaves your settings in the editor. You can save them or render again. If the editor disconnected during a batch, open **Project → Load Run** and choose revision `0` for the latest checkpoint.

Opening a previous revision runs no inference. Saving changes from it appends a revision and preserves the later work. If another editor saved first, reopen the latest run. Review the saved model information against the connected Smart Model Loader before generating again. The external loader and folder retain their own settings.

[↑ Try three shots](#try-three-shots)　·　[Numbered controls](../panels/CharacterStudio.md)　·　[All walkthroughs](README.md)　·　[Next · Video Timeline Studio →](VideoTimelineStudio.md)
