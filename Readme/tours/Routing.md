# 03　Switch paths from one place

[← Image tools](Images.md)　/　[All walkthroughs](README.md)　/　[Next · Models →](Models.md)

**Node previews**　[Wireless routing](../panels/Routing.md)

Install **ComfyUI-KJNodes** for these two examples. KJNodes carries named values between groups. RvTools handles the mode changes and picks which result to show.

## Try the switches

Open [wireless.json](../../workflows/wireless.json). In **01 / Control desk**, change the two rows on **Fast Mode Toggle**, then run. Look in **04** for the result. No model or source picture is needed.

![Four groups with a control desk, blue 07 base plate, two independent changes and the preview](../images/wireless.webp)

| Add label | Daylight | What reaches Image Preview |
|---|---|---|
| On | Off | The saved starting view, **07** plus **NORTH PIER / LAST FERRY** |
| Off | Off | The plain blue **07** plate |
| Off | On | The light, inverted plate |
| On | On | The light plate. Daylight has priority and starts from the original. |

## Follow the controls

![Add label and Daylight Mode Bridge Set nodes wired to a Fast Mode Toggle](../images/switches.webp)

1. In group **02**, connect the plate to KJNodes **Set** and name it `Plate`. In **03**, **Get** supplies the same picture to the lettering and inversion paths. Each result gets its own setter.
2. Connect a **Mode Bridge Get** beside the setter you want to control. Pair it by name with **Mode Bridge Set** in the control group. In the example the first pair uses `Add label`.
3. Connect the Set's `oc` to **Fast Mode Toggle**. Choose **Mute** as the off mode so the disabled choice drops out. Check that the corresponding setter dims when you turn the row off.

![Get Plate feeds two paths. Set Labelled is wired to the active Add label bridge while the Daylight setter and bridge are muted.](../images/paired.webp)

A Set/Get variable carries a picture, prompt or pipe. The matching bridge changes the state of a node. Their names can differ. Here the control named `Add label` operates on the variable `Labelled`.

## Follow the picture

![Get All Active Image in priority order, Any Multi-Switch and the labelled plate](../images/fallback.webp)

Set **Get All Active** to `IMAGE` and choose three variables. Connect each output to its own input on **one Any Multi-Switch**.

| Socket | Value | Reason for the order |
|---|---|---|
| `any_1` | `Daylight` | Prefer the inverted result when enabled. |
| `any_2` | `Labelled` | Otherwise show the lettering if available. |
| `any_3` | `Plate` | Keep an unmodified picture available on every run. |

To make lettering win, swap the first two links. To put the lettering on the inverted sign, feed the lettering stage from a switch between Daylight and Plate, then give Labelled first priority at the end.

**Get First** resolves the first active setter when the graph becomes a prompt. If the producer later returns `None`, that choice stays empty. **Get All Active → Any Multi-Switch** can fall through at execution time. For independent values such as image and mask, connect each getter output directly to its destination.

## Run the studio

Open [studio.json](../../workflows/studio.json) and run once. With all four switches off, group **04** displays the written brief and **08** displays the sign. [Open the whole canvas](../images/studio.webp) to follow the eight groups.

| Control desk in group 01 | A first experiment |
|:---|:---|
| ![Upload, Caption, Render and Find connected to a single toggle](../images/desk.webp) | **1.** Save [the lighthouse print](../images/lighthouse.webp). Turn on **Upload** and choose the file in **Load Image** in group **02**.<br><br>**2.** Enable **Find**. Leave **Render** off. Run to locate the lighthouse in your uploaded image.<br><br>**3.** Enable **Caption** and run again. Check group **04** for a description of the print. |

Caption and Find use Florence-2-large-ft and can download it on first use. To make a new picture, pick an [SDXL checkpoint](Models.md#render-the-poster) in **05** before turning on **Render**. The sampler starts with an empty latent. With Caption on, the uploaded picture supplies the words for the new render. With Caption off, edit the written brief in **04**.

### Compare the two paths

| Upload + Find | Upload + Caption + Render + Find |
|:---|:---|
| ![Find marks the lighthouse on the original teal and orange print](../images/lighthouse-box.webp) | ![The new painting shows a lighthouse under clouds, marked by Smart Detection](../images/studio-result.webp) |
| The original print reaches detection unchanged. | The sampler illustrates the caption. Detection runs on the new painting. |

In this run Florence described a painting with a lighthouse, rocks, water, boats and sky with clouds. The boats, viewpoint and colors changed because the sampler received only the description. To keep the original composition for detection, switch **Render** off.

### Trace the four choices

| Group | First choice | Fallback | Published value |
|---|---|---|---|
| 03 | Upload | Card | Reference |
| 04 | Caption | Brief | Prompt |
| 06 | Render | Reference | Artwork |
| 08 | Boxes | Artwork | Final preview |

[More routing patterns](../Workflows.md#routing-and-controls)　·　[Next · Generate the lighthouse poster →](Models.md)
