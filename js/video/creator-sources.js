import { api } from '../comfy/index.js';
import { element as el } from '../panels/panel-controls.js';
import { button } from './creator-help.js';
import { uid } from './creator-state.js';

const kinds = ['image', 'video', 'audio'];
const assignmentTips = {
    'In order at scene cuts': 'Advance at each cut, then hold the last image.',
    'Cycle at scene cuts': 'Advance at each cut and restart at image 1 after the last image.',
    'Equal time at scene cuts': 'Switch near equal time intervals using the existing cuts.',
    'At manual cuts only': 'Advance only at manual cuts, then hold the last image.',
    'Per source clip': 'Use the clip at the start of each shot. With stills alone, use equal spans of the edit.',
};
const accepted = { image: 'image/*', video: 'video/*,.mkv,.mov', audio: 'audio/*,.wav,.flac,.m4a' };

function editSources(form, kind, edit) {
    if (kind !== 'image') return form.edit(state => edit(state.config.media));
    // Staging pictures should leave the current movie and calculated parts intact.
    form.controller.edit(state => {
        state.remember();
        state.editImages(edit);
    });
}

async function upload(file, kind, signal) {
    const data = new FormData();
    data.append(kind === 'image' ? 'images' : kind, file, file.name);
    const path = kind === 'audio' ? 'audio' : 'load_' + kind;
    const response = await api.fetchApi('/rvtools/' + path + '/upload', { method: 'POST', body: data, signal });
    const result = await response.json();
    if (!response.ok || kind === 'image' && !result.files?.length) throw Error(result.error ?? result.errors?.[0] ?? 'Upload failed.');
    return kind === 'image' ? result.files[0] : [result.subfolder, result.name].filter(Boolean).join('/');
}

async function addFiles(form, files, kind, existing, shot = null, parent = null) {
    const signal = form.events.signal, current = form.config, additions = [];
    try {
        if (form.uploadSources) additions.push(...await form.uploadSources(files, kind));
        else for (const file of files) {
            form.status.textContent = 'Opening ' + file.name;
            additions.push({ file: await upload(file, kind, signal) });
        }
        if (signal.aborted || current !== form.config || !additions.length) return;
        if (shot) {
            form.edit(() => {
                const target = form.config.shots.find(s => s.id === shot.id);
                if (!target) return;
                const image = { id: uid(), kind, ...additions[0], shot_only: true };
                form.config.media.push(image);
                form.config.pending_images?.push(image);
                target.image = image.id;
                target.manual_image = true;
                form.config.automatic = false;
            });
            return;
        }
        editSources(form, kind, sources => {
            if (parent) {
                if (sources.some(m => m.id === parent.id) && !sources.some(m => m.end_for === parent.id)) {
                    sources.push({ id: uid(), kind, ...additions[0], shot_only: true, end_for: parent.id });
                }
                return;
            }
            if (existing) {
                const item = sources.find(m => m.id === existing.id);
                if (!item) return;
                item.original_file ??= item.file;
                Object.assign(item, additions.shift());
                delete item.missing;
                item.start = item.end = 0;
            }
            for (const source of additions) sources.push({ id: uid(), kind, ...source });
        });
        if (kind !== 'image') await form.run('capture');
    } catch (error) {
        if (!signal.aborted) form.status.textContent = error.message;
    }
}

export function shotPicture(form, shot) {
    const input = el('input');
    input.type = 'file'; input.accept = accepted.image;
    input.onchange = () => addFiles(form, [...input.files], 'image', null, shot);
    return button('+ New', 'Upload a picture just for this shot. Other shots keep the shared reference.', () => input.click(), 'New reference');
}

function speaker() {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    const path = document.createElementNS(svg.namespaceURI, 'path');
    path.setAttribute('d', 'M3 9h4l5-4v14l-5-4H3z M16 9a4 4 0 0 1 0 6 M19 6a8 8 0 0 1 0 12');
    svg.append(path);
    return svg;
}

export function dropTile(form, kind, multiple, add) {
    const box = el('div', 'ct-tile');
    const file = el('input'); file.type = 'file'; file.accept = accepted[kind]; file.multiple = multiple; file.hidden = true;
    file.onchange = () => add([...file.files]);
    box.append(file);
    if (form.mediaDrops) {
        // Studio delegates file drops across the whole library, including the space between tiles.
        form.mediaDrops.set(box, add);
        return {box, file};
    }
    box.ondragover = event => { event.stopPropagation(); event.preventDefault(); box.classList.add('ct-over'); };
    box.ondragleave = () => box.classList.remove('ct-over');
    box.ondrop = event => {
        event.preventDefault(); event.stopPropagation(); box.classList.remove('ct-over');
        if (event.dataTransfer.files.length) add([...event.dataTransfer.files]);
    };
    return {box, file};
}

function tile(form, kind, item, drawer) {
    const {box, file} = dropTile(form, kind, !item, files => addFiles(form, files, kind, item));
    if (!item) {
        const add = button('+', 'Choose ' + kind + ' files or drop them here to add sources in order.', () => file.click(), 'Add ' + kind);
        add.className = 'ct-drop'; box.append(add); return box;
    }
    const ref = form.url(item);
    const tip = form.name(item) + (item.missing ? ' · Replace or remove this unavailable source.'
        : ' · Open to preview or reorder. Drop a file here to replace this source.');
    const open = form.openSource[kind] === item.id;
    const summary = button('', tip, () => {
        form.openSource = open ? {} : { [kind]: item.id };
        form.open('Sources','Media');
        form.body.querySelector('.ct-source-drawer')?.scrollIntoView({block:'nearest'});
    }, 'Inspect ' + kind + ' ' + form.name(item));
    summary.className = 'ct-thumb';
    summary.setAttribute('aria-expanded', open);
    if (item.missing) {
        summary.classList.add('ct-redo');
        summary.textContent = '!';
    } else if (kind === 'audio') summary.append(speaker());
    else if (ref) {
        const thumb = el(kind === 'image' || item.file ? 'img' : 'video');
        thumb.draggable = false;
        if (thumb.tagName === 'IMG') {
            thumb.alt = ''; thumb.loading = 'lazy';
            thumb.src = kind === 'video' ? api.apiURL('/rvtools/load_video/thumbnail?' + new URL(ref, location.href).searchParams) : ref;
        } else {
            thumb.muted = true; thumb.preload = 'metadata'; thumb.src = ref + '#t=' + (item.start || .001);
        }
        summary.append(thumb);
    } else summary.textContent = '…';
    box.append(summary);
    if (open) sourceDetails(form, kind, item, file, ref, drawer);
    return box;
}

function imagePair(form, start, end, drawer, index) {
    const pair = el('div', 'vs-image-pair');
    const first = tile(form, 'image', start, drawer);
    first.dataset.dropLabel = 'Replace image ' + index;
    pair.append(first);
    if (end) {
        const last = tile(form, 'image', end, drawer);
        last.dataset.dropLabel = 'Replace last image for ' + index;
        last.classList.add('vs-last');
        pair.append(last);
    } else {
        const {box, file} = dropTile(form, 'image', false, files => addFiles(form, files, 'image', null, null, start));
        box.dataset.dropLabel = 'Add last image for ' + index;
        const add = button('+ Last', 'Optional closing picture for this start in First and last modes. Build timeline to apply. A shot’s Last frame selection takes priority.',
            () => file.click(), 'Add last image for ' + index);
        add.className = 'ct-drop';
        box.append(add);
        pair.append(box);
    }
    return pair;
}

function sourceDetails(form, kind, item, file, ref, drawer) {
    const details = el('div', 'ct-stack');
    details.append(el('strong', 'ct-source-name', form.name(item)));
    const controls = el('div', 'ct-line');
    const move = direction => editSources(form, kind, all => {
        const a = all.findIndex(s => s.id === item.id);
        let b = a + direction;
        while (all[b] && (all[b].kind !== kind || all[b].end_for)) b += direction;
        if (all[b]) [all[a], all[b]] = [all[b], all[a]];
    });
    if (!item.end_for) controls.append(button('←', 'Move this source one place earlier in the row.', () => move(-1), 'Move source left'),
        button('→', 'Move this source one place later in the row.', () => move(1), 'Move source right'));
    controls.append(
        button('Replace', kind === 'image' ? 'Choose a new picture for this slot. Build timeline updates its uses.'
            : 'Choose a new file for every use of this slot. This resets its trim points.', () => file.click()),
        button('×', 'Remove this slot from Sources. The file stays on disk.',
            () => editSources(form, kind, sources => form.controller.state.remove(item, sources)), 'Remove source'));
    if (item.binding && item.file) controls.append(button('Reset', 'Remove the local replacement and read the connected source again.', () => {
        editSources(form, kind, all => {
            const source = all.find(s => s.id === item.id);
            delete source.file;
            delete source.storage;
        });
        if (kind !== 'image') form.run('capture');
    }));
    if (ref && !item.missing) {
        const preview = el(kind === 'image' ? 'img' : kind, 'ct-source-preview');
        preview.src = ref; preview.controls = true; drawer.append(preview);
    }
    details.append(controls);
    if (kind !== 'image') {
        const trim = el('div', 'ct-line');
        const refresh = () => form.run(form.config.shots.length && !form.config.pending_images ? 'build' : 'capture');
        trim.append(form.number(item, 'start', 'In (s)', 0), form.number(item, 'end', 'Out (0 = end)', 0),
            button('Apply trim', 'Use the selected interval. Build timeline applies pending image changes.', refresh),
            button('Reset trim', 'Use the full source again and refresh timing.', () => {
                form.edit(() => { item.start = item.end = 0; }); refresh();
            }));
        details.append(trim);
    }
    drawer.append(details);
}

export function assignmentControls(form) {
    const modes = form.controller.spec.imageAssignments;
    // A browser refresh can load the new editor before Python supports assign_images.
    if (!Array.isArray(modes) || !modes.length) {
        return el('span', 'ct-hint', 'Restart ComfyUI and reload this page to enable image assignment.');
    }
    const controls = el('div', 'ct-line ct-assignment');
    const assign = button('Assign images',
        'Replace references on unlocked shots, including manually chosen pictures. Keep cuts, prompts and timing. Undo restores the previous references.',
        () => form.run('assign_images'));
    assign.disabled = !form.config.shots.some(s => !s.locked) || !form.controller.state.imageSources.some(m => !m.shot_only);
    controls.append(form.choice(form.config, 'image_assignment', 'Image assignment', modes,
        'Build timeline follows this order. Assign images also replaces manual references on unlocked shots.', modes[0]),
        assign, el('span', 'ct-hint', assignmentTips[form.config.image_assignment ?? modes[0]]));
    return controls;
}

export function buildButton(form) {
    const build = button('Build timeline',
        'Apply source order, image assignment and ordered prompts. Keep manual references and edited cuts. Use Detect scenes to refresh cuts.',
        () => form.run('build'));
    if (form.config.pending_images) build.className = 'ct-primary';
    return build;
}

export function sources(form) {
    const grid = el('div', 'ct-sources');
    if (form.config.removed.length) grid.append(button('Restore slots',
        'Read connected sources again, including removed slots.', () => {
            form.edit(() => { form.config.removed = []; });
            form.run('capture');
        }));
    for (const kind of kinds) {
        const row = el('div', 'ct-source ct-card');
        if (form.mediaDrops) row.dataset.kind = kind;
        if (kind === 'video' && form.config.studio && form.config.run?.source_guidance?.prepared_guide) {
            const originals = form.config.original_media?.filter(m => m.kind === 'video') ?? [];
            const header = el('div', 'ct-line');
            header.append(el('strong', '', 'Footage'), el('span', 'ct-hint', String(originals.length)));
            if (originals.length && originals.every(m => m.file)) {
                header.append(button('Preview', 'Review the original uploads used by the saved run.',
                    () => form.run('preview_video'), 'Preview original footage'));
            }
            header.append(el('span', 'ct-hint', 'Clear takes or branch the project to change sources.'));
            row.append(header);
            grid.append(row);
            continue;
        }
        const sources = kind === 'image' ? form.controller.state.imageSources : form.config.media.filter(m => m.kind === kind);
        const items = sources.filter(m => !m.end_for);
        const line = el('div', 'ct-line');
        line.append(el('strong', '', ({image:'Images',video:'Footage',audio:'Recordings'})[kind]), el('span', 'ct-hint', String(items.length)));
        if (kind === 'image') {
            line.append(el('span', 'ct-grow'), buildButton(form));
            if (form.config.pending_images) line.append(button('Discard', 'Restore the images used by the current timeline.',
                () => form.controller.edit(state => { state.remember(); delete state.config.pending_images; }), 'Discard image changes'));
        }
        if (kind === 'audio') line.append(form.audioChoice('master', 'Use'));
        const slots = el('div', 'ct-slots'), drawer = el('div', 'ct-source-drawer');
        slots.dataset.kind = kind;
        if (kind === 'image' && form.config.studio) {
            const ends = new Map(sources.filter(m => m.end_for).map(m => [m.end_for, m]));
            items.forEach((item, i) => slots.append(imagePair(form, item, ends.get(item.id), drawer, i + 1)));
        } else for (const item of items) slots.append(tile(form, kind, item, drawer));
        row.append(line, tile(form, kind), slots);
        if (drawer.childElementCount) row.append(drawer);
        grid.append(row);
    }
    return grid;
}
