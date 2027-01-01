# Ocean, Midnight and custom node colors

[Home](../README.md)　/　[Installation](Installation.md)　/　[Visual tours](Visual_Tour.md)

Open **Settings → RvTools → Appearance → Node design**. **Ocean** is the starting palette for a new installation and appears in most node previews. An update keeps your saved choice.

Choose [**Midnight**](../.defaults/themes/midnight.json.example) to match the editor tours. The node and its expanded editor share the palette. Changing the theme keeps the current selection.

| [Character Studio](panels/CharacterStudio.md#generation-and-output) | [Video Timeline Creator](panels/Timeline.md#preview-and-shot-editor) |
|:---|:---|
| [![Midnight showing the blue shot selection and mint output picks](images/character-studio.webp)](images/character-studio.webp) | [![Midnight with shot 2 pinned while shot 3 plays](images/creator-pin.webp)](images/creator-pin.webp) |
| Blue marks the shots to render. Green marks the pictures to send downstream. | The blue outline follows the edited shot. The red line shows playback. |

In [Video Timeline Studio](Visual_Tour.md#video-timeline-studio), the blue outline marks the take being previewed. The green check marks the take in the cut. In [both media loaders](Visual_Tour.md#media-loaders), the green checks choose which sources to include.

## Ocean

![Ocean on the lettering, resizing and comparison panels](images/sign.webp)

## Read the canvas

Ocean uses a dark panel with blue controls. The title bar identifies a node family. The small RvTools badge distinguishes the pack's nodes when a graph mixes several packs.

| Family | Title color | Example |
|---|---|---|
| Loader | `#8131d0` purple | [Smart Model Loader](tours/Models.md) |
| Text | `#007d52` green | [Prompt Review](tours/Prompts.md) |
| Image | `#95541e` amber | [Image Comparer](tours/Images.md) |
| Mode controls | `#2e2e2e` neutral | [Fast Mode Toggle](tours/Routing.md) |
| Mode bridge | `#005a88` blue | [Mode Bridge Set and Get](tours/Routing.md) |
| Timeline | `#364b86` indigo | [Video Timeline Creator](tours/Timeline.md) · [Video Timeline Studio](tours/VideoTimelineStudio.md) |
| Audio | `#14676d` teal | [Load Audio](tours/Media.md) |

| Named mode controls in Ocean | Timeline controls in Midnight |
|:---|:---|
| ![Blue bridge titles and green and red toggle indicators](images/switches.webp) | [![Selected shot and time ruler with Midnight accents](images/tracks.webp)](panels/Timeline.md#reading-the-tracks) |

## Apply a design to an existing graph

Save a copy to preserve hand-picked colors. Choose **Reset RvTools node colors** to reapply the current palette, including inside subgraphs. Review the separate options for regular nodes and canvas groups if you want to extend the design beyond the pack.

## Make your own palette

Use **Edit themes** in Appearance, or start with the [Ocean file](../.defaults/themes/ocean.json.example).

1. Copy the file to `themes/custom/my-theme.json` under the installed pack. Use lowercase letters, digits, hyphens or underscores for the filename.
2. Keep the structure and version. Give `label` a distinct name. Change `node.category_titles` for headers and `tokens.accent` for highlighted controls.
3. Click **Reload theme files** and select the new label. Check a text field, an active toggle and a selected timeline shot for contrast.

A custom file with the same basename as an installed palette overrides it. Use a new filename to keep both choices available.
