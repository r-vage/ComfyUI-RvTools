# Character Studio

[All node previews](../Visual_Tour.md)　/　[Character nodes](../Nodes.md#character)　/　[Make a photo series](../tours/CharacterStudio.md)

The **Park walk** example follows one character from a portrait and an orange hoodie to two versions of a wave. Open a picture to enlarge it. The editor uses [Midnight](../Node_Design.md).

[Wiring](#connect-the-three-nodes) · [Identity](#identity) · [Wardrobe](#wardrobe) · [Views](#dressed-views) · [Poses](#pose-references) · [Takes and picks](#generation-and-output)

## Connect the three nodes

Search for **Character Studio**. Connect the two `pipe` links as shown. The middle node is collapsed here so you can see both ends.

[![Character Studio Inputs feeds the collapsed Studio editor, which feeds Outputs. Arrows mark model_pipe, the editor and refined_path.](../images/controls/character-studio-wiring.webp)](../images/controls/character-studio-wiring.webp)

<details>
<summary>Read the numbered notes for the three nodes</summary>

1. **Bring in the model**　Connect [Smart Model Loader](Models.md#smart-model-loader) to `model_pipe` for Qwen Image 2.1 generation. [Smart Folder](Files.md#smart-folder) can supply the destination through `folder_pipe`. You can also drop pictures directly into the editor.
2. **Open the editor**　Uncollapse **Character Studio (Pipe)** and name your project. Use **Expand** for a larger view of the same controls. **Project → Save** stores a revision.
3. **Send your picks**　Connect `images` to **Preview Image**. For finished files, connect `refined_path` to **IO Generation Data → output_path** and its pipe to **Save Images → pipe_opt**.

</details>

## Character Studio (Pipe)

To pan the ComfyUI canvas, hold the left mouse button and drag a group heading or empty space in the node. You can also drag the blank margins beside a portrait. Click a collapsible heading to open or close it. Panning works during rendering and stays off in the expanded editor.

| Tab | Start here |
|---|---|
| Project | Choose the size and start a run. [Use input](../tours/CharacterStudio.md#share-a-resolution) copies connected dimensions. |
| Character | Approve a face and an outfit. **Simple** can go straight to posing. **Proportions** uses two dressed views. |
| Scene | Describe the setting or [draw a placement mask](../tours/CharacterStudio.md#choose-a-scene) on a picture. |
| Poses | Write a list, use the automatic planner or ask Smart LM to draft directions. |
| Generation | Mark shots to render on the left. Choose the images to send downstream on the right. |

### Live sampling

**Generation → Sampling → Live preview** is on by default for portraits, outfits, dressed views and shots. Choose **Latent2RGB** in ComfyUI’s **Preview method** setting before starting a render. If previews are off, the footer still shows progress.

The right pane shows the current sampler frame and step. **Image 1 / 2** means the first of two images in this batch, even if you selected shots 2 and 7. You can expand or close the editor while sampling. Studio discards the preview frames and returns to the finished candidate or gallery.

## Identity

Open **Character → Identity**. With **Draw crop**, you can frame a face even when the detector is unavailable.

[![A blue crop box encloses the hair, ears and chin of a man wearing glasses. The three arrows mark Draw crop, Generate face and the approval button.](../images/controls/character-studio-identity.webp)](../images/controls/character-studio-identity.webp)

<details>
<summary>Read the numbered notes for Identity</summary>

1. **Frame the head**　Leave a small margin around the hair and chin. Keep the collar outside the box so the portrait contributes as little clothing as possible.
2. **Choose the portrait**　**Crop** keeps the pixels in the box. **Restore** preserves the angle and expression. **Generate face** uses the crop as an identity reference for a new frontal portrait.
3. **Keep a face**　Click **Approve face** to keep the result. Unapproved previews are temporary. Pick an earlier face in **Approved faces** if you prefer it.

</details>

[Remove the background or adjust the portrait instructions →](../tours/CharacterStudio.md#restore-a-portrait)

## Wardrobe

Start with **From source**. You can tell Qwen what to include and exclude before the first extraction.

[![An orange hoodie, jeans and a boot on white beside the source photo. Outfit details, the Include field and Extract outfit are marked.](../images/controls/character-studio-wardrobe.webp)](../images/controls/character-studio-wardrobe.webp)

<details>
<summary>Read the numbered notes for Wardrobe</summary>

1. **Describe the outfit**　Put recurring details such as *orange zip hoodie, dark jeans and black boots* in **Outfit details**. Studio uses them again when making shots.
2. **Name the exceptions**　**Include** and **Exclude** apply to the flat lay. Try *hood and zipper* and *hair and glasses*. Check **Wardrobe instructions** if you want to change the extraction prompt.
3. **Check the result**　**Extract outfit** uses the original photo. The example shows one boot. To request its pair, choose **Edit flat lay**, enter *both boots* in **Include** and click **Render edit**. Selecting the mode alone starts no render. Approve the outfit when it looks right.

</details>

## Dressed views

Choose **Character → Proportions → Preparation → Proportions**. Preview the guides, then open **Views**. If you have finished views already, drop each picture into its own slot.

If a slim character’s legs look too long, keep **Build** on **Slim**, set **Body height** to **Short** and click **Preview guides**. Check the hips and knees before generating new views. **Unspecified** keeps the original proportions.

[![Studio compares the approved front and rear of the same hooded character. The front and rear actions sit beside their respective thumbnails.](../images/controls/character-studio-views.webp)](../images/controls/character-studio-views.webp)

<details>
<summary>Read the numbered notes for Views</summary>

1. **Start with the front**　Check the face and outfit together. Approve the front before generating the rear.
2. **Check the back**　Compare the hood, seams, length of the jeans and boots. Replacing the approved front calls for another rear review.
3. **Compare the views**　Select **Compare**, then click a second thumbnail. Pick a guide to judge the silhouette or the other dressed view to check consistency.

</details>

[Choose Simple, Manual description or Proportions](../tours/CharacterStudio.md#choose-how-to-describe-the-body) · [Match with Qwen or Fit to guide](../tours/CharacterStudio.md#match-a-render-to-its-guide)

## Pose references

Choose **Poses → Pose source → Pose references**. Here the third photo supplies the seated wave. To work without pose pictures, try the [Automatic Shot Planner](../tours/CharacterStudio.md#make-the-shot-list).

[![Three references appear in one row. The third shows the seated wave. Smart LM Direct Chat and Describe 3 poses are inside References.](../images/controls/character-studio-poses.webp)](../images/controls/character-studio-poses.webp)

<details>
<summary>Read the numbered notes for Pose references</summary>

1. **Collect references**　Use **Add poses** to add several images at once or append another batch. Each photo supplies one shot.
2. **Describe the poses**　Choose a compatible vision model in **Smart LM · Direct Chat**. **Describe 3 poses** requests three separate text drafts. The button count follows the number of pictures.
3. **Inspect the pose**　Check the hand, camera angle and framing against the draft. Edit and apply the direction. Studio sends the accepted text to generation. The pose photo stays out of the Qwen reference set.

</details>

## Generation and output

Take 01 contains three shots. Take 02 contains a closer version of shot 03. **Compare** shows both waves, and **Review output · 3** tells you that three images are currently picked.

[![Shot 03 is marked in blue for regeneration. Two takes of the wave appear side by side. Green checks mark all three pictures in take 01.](../images/controls/character-studio-pipe.webp)](../images/controls/character-studio-pipe.webp)

<details>
<summary>Read the numbered notes for takes and picks</summary>

1. **Render one shot**　The blue **03** marks the shot for **Generate selected**. Change its direction or seed, then start a take. **Resume unfinished** continues a stopped batch.
2. **Compare takes**　Click either version to inspect it. Use **← →** to change shots and **↑ ↓** to change takes. Browsing leaves the picks alone.
3. **Choose the output**　Green checks mark the picks. Choose **All takes · 4** to include both versions, then **Review output**. Remove an unwanted picture with **×**. **Queue picks** sends the remaining images through the active workflow.

</details>

[See the output order and project folders](../tours/CharacterStudio.md#choose-output)　·　[↑ Character Studio](#character-studio)　·　[Next · Timeline Creator →](Timeline.md)
