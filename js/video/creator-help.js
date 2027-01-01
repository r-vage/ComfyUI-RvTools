/** Keep the control name short while exposing the same guidance on hover and to screen readers. */
import { button as panelButton, element as el } from '../panels/panel-controls.js';

export function describe(control, tip) {
    control.title = tip;
    control.setAttribute('aria-description', tip);
    return control;
}

export function button(text, tip, action, name = text) {
    return describe(panelButton(text, name, action), tip);
}

export const modeTips = {
    manual: 'Set shot lengths yourself. Add a shot or split one at the playhead.',
    video: 'Use the trimmed footage for timing and optional scene detection. Choose which video features to use below.',
    audio: 'Use the Timing recording for the timeline length. Fit duration rescales an existing edit to match.',
    story: 'Enter one prompt per line in Ordered prompts. The story brief guides Smart LM drafts across shots.',
};

export const videoTips = {
    duration: 'Use the combined length of trimmed clips in From video mode. A connected storyboard duration takes priority.',
    cuts: 'Look for scene changes when building from video without supplied cuts or ordered prompts.',
    describe: 'Analyze sampled video frames for each shot. Keep this on for Scene Motion with Target Appearance. For picture descriptions alone, choose another task and turn this off.',
    audio: 'Make embedded audio from the trimmed footage available as Video audio in the track menus.',
};

const cutSetting = tip => tip + ' After changes, click Detect scenes to refresh the timeline.';

export function cutRule({ mode, limit }) {
    if (mode === 'manual') return 'Manual mode ignores Cuts/s and uses only manual cuts.';
    if (limit === -1) return 'Keep all detected cuts.';
    if (limit === 0) return 'Skip detected cuts.';
    return 'Keep up to ' + limit + ' detected cut' + (limit === 1 ? '' : 's') + ' per whole second of footage.';
}

export const fieldTips = {
    max_resolution: 'Limit the long edge during mask prediction. Zero keeps the source size. Output always uses the source dimensions.',
    mask_threshold: 'Discard subject opacity at or below this value. Raise it to remove faint background traces.',
    frames_per_batch: 'Number of frames processed by BiRefNet together. One uses the least memory.',
    device: 'Use the current ComfyUI device or run BiRefNet on CPU.',
    precision: 'Float16 reduces GPU memory use. CPU uses float32.',
    motion_source: 'Automatic prefers the foreground when removal is on. Original preserves scene and camera details.',
    processor: 'Automatic follows Source motion. Select an installed processor to create a custom control video.',
    guide_batch: 'Number of frames processed together for motion guidance. Lower this to reduce memory use.',
    guidance: 'Anchor H3 to the opening picture, bridge consecutive pictures, or use the active picture as a reference.',
    shot_mode: 'Separate at cuts preserves exact boundaries. Group timed shots combines compatible H3 shots into fewer renders.',
    h3_capacity: 'Maximum H3 frames including warmup and padding. Use steps of 17 starting at 124.',
    opening_warmup: 'Hidden seconds before the first visible frame of part 1. Set to zero to start immediately.',
    warmup: 'Hidden seconds for later H3 renders or WAN InfiniteTalk transitions. Motion continuations use their own overlap.',
    max_group_seconds: 'Limit visible seconds in a grouped H3 render. Changes of picture and incompatible cuts still start new groups.',
    wan_context: 'Maximum WAN frames per render. Use steps of four starting at five.',
    wan_overlap: 'Frames of motion carried into a WAN InfiniteTalk extension. Keep this below the context length.',
    guide: 'Automatic chooses outlines or footage for H3, Canny for LTX and VACE, pose for SCAIL and depth for Wan 5B Depth. A processed video supplies its own pixels.',
    part_seconds: 'Maximum visible seconds of source motion per render. The model frame limit still applies.',
    strength: 'Influence of the motion control adapter. Increase to follow the driving video more closely.',
    audio_mode: 'Use only the final soundtrack, guide generation with the conditioning track, or retain generated audio.',
    h3_patch: 'Choose the H3 Fun ControlNet Union patch for depth, pose, edge or prepared controls.',
    ltx_lora: 'Choose the LTX Union Control adapter. Select already in shared model when Smart Model Loader applies it.',
    start: 'First second to keep from this source. Click Apply trim to refresh the timeline.',
    end: 'End time in the original source, in seconds. Use 0 to keep everything after the in point.',
    master: 'Default recording for inherited tracks. Automatic keeps separate connected tracks when available.',
    timing_audio: 'Sets the length in From audio mode. Use Fit duration to scale the current shots to this track.',
    conditioning_audio: 'Recording the model follows for lip sync or audio guidance. Isolate vocals extracts the voice from Soundtrack on Continue. Preview and export keep the mix. Requires ComfyUI-MelBandRoFormer and MelBandRoformer_fp16.safetensors.',
    soundtrack: 'Audio for preview and final playback. Choose Mute to leave the master soundtrack empty.',
    activity_audio: 'Recording used to find pauses or returning speech when distributing shots.',
    fit: 'Long recordings are trimmed. For a short recording, pad with silence or repeat it. Trim excess requires enough audio.',
    switch: 'Space shots evenly or shift their boundaries toward silence or returning sound on the Activity track.',
    search: 'Seconds to search around each evenly spaced cut for an audio change. Set 0 to keep even spacing.',
    direction: 'Shared visual instructions for every shot. Put recurring subjects, style and camera choices here.',
    sound: 'Describe ambience, dialogue or effects to include in the prompts. Choose actual recordings under Audio.',
    brief: 'Give Smart LM the story and continuity to follow while drafting shots.',
    storyboard: 'Write one prompt per shot in playback order. Click Build timeline to use the list. For media analysis, build the cuts first and leave the list empty.',
    duration: 'Default seconds per new shot. Recovered stories start with the average shot length. Existing shots keep their own durations.',
    count: c => (c.studio || c.count === -1 ? 'Use -1 for automatic. ' : '') +
        'Positive values request a shot count when building without ordered prompts or cuts. Additional reference pictures can increase it.',
    skip_tail_frames: (_, fps) => 'Build timeline removes this many frames once from the end of the entire edit at ' +
        fps + ' fps. Audio ends with the picture. Use 0 to keep all frames. Source files stay unchanged.',
    resolution: 'Inherit keeps the supplied size. Auto keeps the original 480 px scaling. Native uses a 768 px short edge. Video and MP presets target a pixel count and round both edges to multiples of 32. Custom uses your width and height.',
    aspect: 'Inherit uses the input shape. Auto follows the first picture or video. With a preset, the fallback is 4:3. Custom uses your width-to-height ratio.',
    image_fit: 'Crop to fill centers the picture and trims its edges. Fit with padding keeps the whole picture with black borders. Both preserve proportions for keyframes and H3 Active reference. Original scaling uses the source aspect for Active reference and may stretch keyframes. Changing this on a saved run restarts rendering from part 1.',
    width: 'Width in pixels for a custom resolution. Also sets the horizontal part of a custom aspect ratio.',
    height: 'Height in pixels for a custom resolution. Also sets the vertical part of a custom aspect ratio.',
    mode: cutSetting('Choose manual cuts, automatic detection or both (combined).'),
    threshold: cutSetting('Lower values catch smaller changes. Raise this to reduce unwanted cuts.'),
    gradual: cutSetting('Include fades and dissolves in scene detection.'),
    minimum: cutSetting('Minimum spacing in source frames between detected cuts. Increase this to reduce short shots.'),
    limit: settings => cutSetting(cutRule(settings) + (settings.mode === 'manual' ? '' :
        ' Use −1 for all or 0 for none. Manual cuts do not count toward the limit.')),
    samples: 'Maximum video frames sent to Smart LM per shot for analysis. More frames use more memory.',
    sample_fps: 'Frames sampled per second for descriptions, up to Samples per shot. Playback speed stays the same.',
    manual: cutSetting('In manual or combined mode, enter cut times in seconds from the start, separated by commas.'),
    picture: 'Choose the visual transition into the next shot. Cut switches immediately.',
    seconds: 'Length of the visual blend in seconds. Cut ignores this value.',
    motion: 'New shot starts a separate part at each cut. Automatic can continue motion when the picture and source stay the same. Continue motion requests a handoff wherever the model supports it.',
    influence: 'Percentage of the previous prompt to carry into the next shot where supported. Use 0 for no carryover.',
    image: 'Assign an existing picture to this shot. New reference uploads a picture just for this shot.',
    prompt: 'Describe what happens in this shot. Edit directly or review a Smart LM draft before applying it.',
    draft: 'Edit the suggestion here. The current shot prompt stays in place until you choose Apply.',
};

export function row(...children) {
    const line = el('div', 'ct-line');
    line.append(...children);
    return line;
}

export function overlay(form, title, className = '') {
    form.popup?.close();
    const dialog = form.popup = el('dialog', 'ct-dialog ' + className);
    dialog.setAttribute('aria-label', title);
    dialog.append(row(el('strong', 'ct-grow', title), button('Close', 'Return to the editor.', () => dialog.close())));
    dialog.onclose = () => {
        if (form.popup === dialog) form.popup = null;
        dialog.remove();
    };
    dialog.onclick = event => { if (event.target === dialog) dialog.close(); };
    dialog.onwheel = event => event.stopPropagation();
    form.root.append(dialog);
    return dialog;
}
