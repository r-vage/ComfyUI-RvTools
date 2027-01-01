/** Full-length alternatives to processing the footage. Keep these out of the playlist. */
import { api } from '../comfy/index.js';
import { element as el } from '../panels/panel-controls.js';
import { button, describe, fieldTips, row } from './creator-help.js';
import { automaticGuideTarget, canMatchFootage } from './creator-preview.js';
import { dropTile } from './creator-sources.js';
import { clone } from './creator-state.js';

const titles = { foreground: 'Foreground', guide: 'Motion guide' };

const libraryNames = { image: 'images', video: 'footage', audio: 'recordings', foreground: 'foreground', guide: 'motion guide' };
const slotNames = { image: 'image', video: 'footage', audio: 'recording' };

function dropHint(form, card, tile, files) {
    const kind = card.dataset.kind, prepared = kind in titles;
    if (!tile || (prepared && form.config.run)) return { error: 'Clear takes or branch first' };
    if (prepared && files.length > 1) return { error: 'Use one video' };
    // A desktop drag may hide names and MIME types until drop. The upload route validates the files.
    const types = files.map(file => file.type.split('/')[0]).filter(t => ['image', 'audio', 'video'].includes(t));
    if (kind === 'image' && types.some(t => t !== 'image')) return { error: 'Use image files' };
    if (kind === 'audio' && types.includes('image')) return { error: 'Use audio or video' };
    if ((kind === 'video' || prepared) && types.some(t => t !== 'video')) return { error: 'Use video files' };
    if (tile.dataset.dropLabel) {
        if (files.length > 1) return { error: 'Drop one image here or add several on the Images card' };
        return { label: tile.dataset.dropLabel };
    }
    if (tile.parentElement.classList.contains('ct-slots')) {
        const index = [...tile.parentElement.children].indexOf(tile) + 1;
        return { label: 'Replace ' + slotNames[kind] + ' ' + index };
    }
    return { label: (prepared && form.config.prepared?.[kind] ? 'Replace ' : 'Add ') + libraryNames[kind] };
}

export function enableMediaDrops(form, signal) {
    const shell = form.shell;
    let active, over, expiry;
    function clear() {
        clearTimeout(expiry);
        if (active) {
            delete active.dataset.dropHint;
            active.style.removeProperty('--vs-drop-top');
            active.classList.remove('vs-hint-left', 'vs-drop-error');
            over?.classList.remove('ct-over');
            active = over = null;
        }
    }
    function handle(event) {
        const data = event.dataTransfer;
        if (!data?.types.includes('Files')) return;
        const dropping = event.type === 'drop';
        const files = dropping ? [...data.files] : [...data.items].filter(item => item.kind === 'file');
        const card = event.target.closest('.ct-source');
        // Leave workflow imports and non-file drags to ComfyUI. A missed media drop must not add a canvas node.
        if (files.length && files.every(file => /^(application\/json|text\/)/.test(file.type))) return;
        event.preventDefault();
        event.stopPropagation();
        const tile = event.target.closest('.ct-tile') ?? card?.querySelector(':scope > .ct-tile');
        const busy = form.pending || form.uploading;
        const { label, error } = card && !busy ? dropHint(form, card, tile, files) : {};
        data.dropEffect = label ? 'copy' : 'none';
        if (dropping || !card || busy) {
            clear();
            if (dropping && !busy && files.length) {
                if (label) form.mediaDrops.get(tile)(files);
                else form.status.textContent = error || 'Drop files on a card in Sources → Media library.';
            }
            return;
        }
        if (active !== card || over !== tile) clear();
        active = card;
        over = tile;
        // An external drag cancelled by the desktop can stop sending dragover without a final dragleave.
        clearTimeout(expiry);
        expiry = setTimeout(clear, 1500);
        const bounds = card.getBoundingClientRect();
        // The start of a wrapping image grid can be above the visible inspector, including at canvas zoom.
        const hidden = Math.max(0, form.body.getBoundingClientRect().top - bounds.top);
        if (hidden) card.style.setProperty('--vs-drop-top', 100 * hidden / bounds.height + '%');
        else card.style.removeProperty('--vs-drop-top');
        card.classList.toggle('vs-hint-left', event.clientX > bounds.left + bounds.width / 2);
        card.classList.toggle('vs-drop-error', !!error);
        tile?.classList.toggle('ct-over', !!label);
        if (card.dataset.dropHint !== (error || label)) card.dataset.dropHint = error || label;
    }
    for (const name of ['dragenter', 'dragover', 'drop']) shell.addEventListener(name, handle, { capture: true, signal });
    shell.addEventListener('dragleave', event => {
        if (!shell.contains(event.relatedTarget)) clear();
    }, { signal });
    shell.addEventListener('dragend', clear, { signal });
    signal.addEventListener('abort', clear, { once: true });
}

// Drop stale thumbnails immediately. Python also checks resolved file versions on each queue.
export function preparationKeys(c, fps) {
    const p = c.preprocess ?? {}, family = c.planning.model;
    const motion = c.planning.motion[family];
    const rate = motion?.match_fps && motion.guide !== 'Prepared control video' ? fps : null;
    const source = c.media.filter(m => m.kind === 'video').map(m => [m.file, m.binding, m.start, m.end]);
    const fg = c.prepared?.foreground;
    const mask = fg && !fg.key ? fg.file :
        [p.model, p.max_resolution, p.mask_threshold, p.frames_per_batch, p.device, p.precision, rate];
    const foreground = JSON.stringify([source, mask]);
    const fromForeground = p.motion_source === 'Foreground' || (p.motion_source === 'Automatic' && p.remove_background);
    const guide = JSON.stringify([fromForeground || !source.length ? foreground : source, family, motion?.guide,
        motion?.scail_pose, motion?.scail_pose === 'Align to reference' && [c.width, c.height, c.aspect, c.resolution,
            c.image_fit, c.shots.map(s => [s.image, s.duration]), c.media.filter(m => m.kind === 'image' && !m.end_for)],
        motion?.match_fps, automaticGuideTarget(c), p.processor, p.processors?.[p.processor], p.guide_batch]);
    const keys = { foreground, guide };
    for (const role of Object.keys(c.prepared ?? {})) {
        if (role.startsWith('footage_')) keys[role] = source.length ? JSON.stringify(source) : foreground;
        if (role.startsWith('foreground_')) keys[role] = foreground;
        if (role.startsWith('reference_')) keys[role] = JSON.stringify([source, c.prepared.guide?.file]);
    }
    return keys;
}

export function showMotionRate(form, library) {
    const c = form.config, model = c.planning.model, motion = c.planning.motion[model];
    if (!motion) return;
    const fps = form.controller.spec.planning.fps[model];
    const inputs = (c.run && c.original_media || c.media).filter(m => m.kind === 'video' && !m.missing);
    if (!inputs.length && !c.run) return;
    const rates = [...new Set(inputs.map(m => m.source_vfr ? 'VFR' : m.source_fps).filter(Boolean))];
    const clock = (rates.length ? rates.join(' / ') + ' → ' : '') + fps + ' fps';
    const enabled = canMatchFootage(c);
    const active = enabled && c.prepared?.['footage_' + fps];
    const same = inputs.every(m => !m.source_vfr && m.source_fps === fps);
    const status = c.run ? 'Saved with run' : motion.guide === 'Prepared control video' ? 'Control frames' : !motion.match_fps ? 'Whole frames'
        : active ? 'Active' : same ? 'Matches source' : rates.length ? 'Preparation required' : 'Check on prepare';
    const badge = el('span', 'ct-hint', clock + ' · ' + status);
    if (active) {
        badge.title = 'Working footage for detection, foreground, analysis and motion guides. The original supplies audio and other frame rates.\n' + active.file;
    }
    const line = row(badge);
    if (enabled) {
        line.append(button(active || same ? 'Preview fps' : 'Prepare fps',
            'Use a matched copy for scene detection, background removal, Smart LM and motion guides. This button keeps the background visible and preserves the original.',
            () => form.run('preview_matched')));
    }
    library.querySelector('.ct-source[data-kind="video"]')?.append(line);
}

function enable(form, role) {
    const p = form.config.preprocess ??= clone(form.controller.spec.preprocessing.defaults);
    p[role === 'guide' ? 'prepare_guide' : 'remove_background'] = true;
}

function motionSource(form) {
    const c = form.config, defaults = form.controller.spec.preprocessing.defaults;
    const p = c.preprocess ?? defaults;
    const label = el('label'), select = el('select');
    select.setAttribute('aria-label', 'Motion source');
    select.add(new Option('Auto · ' + (p.remove_background ? 'Foreground' : 'Original'), 'Automatic'));
    select.add(new Option('Original', 'Original'));
    select.add(new Option('Foreground', 'Foreground'));
    select.value = p.motion_source;
    select.onchange = () => form.edit(() => {
        if (select.value === 'Foreground') enable(form, 'foreground');
        (c.preprocess ??= clone(defaults)).motion_source = select.value;
    });
    label.append(el('span', '', 'Motion source'), describe(select, fieldTips.motion_source +
        ' Foreground enables background removal and reuses a prepared subject when available.'));
    return label;
}

async function supply(form, role, files) {
    if (files.length !== 1) {
        form.status.textContent = 'Choose one video matching the full trimmed footage.';
        return;
    }
    const signal = form.events.signal, current = form.config;
    try {
        form.status.textContent = 'Opening ' + files[0].name;
        const [slot] = await form.uploadSources(files, 'video');
        if (!slot || signal.aborted || current !== form.config || form.pending || current.run) return;
        form.edit(() => {
            enable(form, role);
            const mode = current.planning.motion[current.planning.model]?.guide;
            if (role === 'guide' && mode && mode !== 'Automatic') slot.mode = mode;
            (current.prepared ??= {})[role] = slot;
        });
        await form.run('capture');
    } catch (error) {
        if (!signal.aborted) form.status.textContent = error.message;
    }
}

export function preparedSlot(form, role) {
    const c = form.config, guide = role === 'guide', title = titles[role];
    const slot = c.prepared?.[role], saved = guide && c.run?.source_guidance?.prepared_guide;
    const mode = c.planning.motion[c.planning.model]?.guide;
    const ready = !!(saved || slot && !slot.missing);
    const mismatch = guide && !saved && !slot?.key && slot?.mode && mode && mode !== 'Automatic' && slot.mode !== mode;
    const status = saved ? 'Saved with run' : slot?.missing ? 'Missing' : slot?.key ? 'Generated' : slot ? 'Supplied' : 'Empty';
    const section = el('div', 'ct-source ct-card vs-prepared');
    section.dataset.kind = role;
    const description = el('div', 'ct-stack');
    const actions = row();
    const { box, file } = dropTile(form, 'video', false, files => {
        if (!c.run) supply(form, role, files);
    });
    const choose = () => file.click();
    const preview = () => {
        if (!c.run && !c.preprocess?.[guide ? 'prepare_guide' : 'remove_background']) form.edit(() => enable(form, role));
        form.run('preview_' + role);
    };
    const addTip = 'Choose or drop a video matching the trimmed footage. ' +
        (guide ? 'Supply the selected mode’s finished guide, such as outlines or DWPose.' : 'Supply the subject on black to skip BiRefNet.');
    const thumb = button(ready ? '▶' : '+', ready ? 'Preview ' + title : addTip, ready ? preview : choose,
        (ready ? 'Show ' : 'Add ') + title);
    thumb.className = ready ? 'ct-thumb' : 'ct-drop';
    if (ready && slot && !slot.missing && !saved) {
        const image = el('img');
        image.alt = '';
        image.loading = 'lazy';
        const path = slot.file.split('/'), filename = path.pop();
        const query = new URLSearchParams({ filename, subfolder: path.join('/'), type: slot.key || slot.storage === 'output' ? 'output' : 'input' });
        image.src = api.apiURL('/rvtools/load_video/thumbnail?' + query);
        thumb.replaceChildren(image);
    }
    const direct = guide && ['Reference footage', 'Prepared control video'].includes(mode);
    const use = button(ready || direct ? 'Preview' : 'Prepare',
        ready || direct ? 'Show the selected clip in the player.' :
            'Prepare the full trimmed clip as soon as footage is added. You can do this before or after Build timeline.',
        preview, (ready || direct ? 'Preview ' : 'Prepare ') + title);
    const inactive = guide && !mode && !saved;
    use.disabled = !!(inactive || mismatch || (!ready && (c.run || slot)));
    thumb.disabled = ready ? use.disabled : !!c.run;
    box.append(thumb);
    actions.append(use);
    if (!c.run && slot) {
        actions.append(button('Replace', addTip, choose, 'Replace ' + title),
            button('Clear', 'Detach this video. The file stays on disk. Enabled steps can run again.',
                () => form.edit(() => { delete c.prepared[role]; }), 'Clear ' + title));
    }
    const info = saved || (mismatch ? 'Guide changed to ' + mode + '. Replace or clear the supplied ' + slot.mode + ' video.'
        : inactive ? 'Choose a video-to-video model to use this guide.'
        : slot?.label || (slot && [slot.mode, slot.file.split('/').pop()].filter(Boolean).join(' · '))
        || (direct && 'This mode uses the footage directly. Drop a different guide to override it.')
        || (guide ? 'Supply a finished guide or prepare one from footage.' : 'Use a subject on black or extract it from footage.'));
    const note = el('span', 'ct-hint ct-source-name', info);
    note.title = slot?.file ? info + '\n' + slot.file : info;
    const header = row(el('strong', '', title), el('span', 'ct-hint', status));
    if (guide && mode && !c.run) {
        header.append(button(mode + ' ↗', 'Choose the guide type in Sources → Motion control. Pose uses DWPose for H3.',
            () => form.open('Sources', 'Motion'), 'Choose motion guide type'));
    }
    description.append(header, note);
    if (guide && mode && !c.run && mode !== 'Prepared control video' && (!slot || slot.key)) {
        description.append(motionSource(form));
    }
    description.append(actions);
    section.append(box, description);
    return section;
}
