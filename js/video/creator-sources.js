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

async function upload(file, kind, signal) {
    const data = new FormData();
    data.append(kind === 'image' ? 'images' : kind, file, file.name);
    const path = kind === 'audio' ? 'audio' : 'load_' + kind;
    const response = await api.fetchApi('/rvtools/' + path + '/upload', { method: 'POST', body: data, signal });
    const result = await response.json();
    if (!response.ok || kind === 'image' && !result.files?.length) throw Error(result.error ?? result.errors?.[0] ?? 'Upload failed.');
    return kind === 'image' ? result.files[0] : [result.subfolder, result.name].filter(Boolean).join('/');
}

async function addFiles(form, files, kind, existing, shot = null) {
    const signal = form.events.signal, additions = [];
    try {
        for (const file of files) {
            form.status.textContent = 'Opening ' + file.name;
            additions.push(await upload(file, kind, signal));
        }
        if (signal.aborted || !additions.length) return;
        form.edit(() => {
            if (existing) {
                existing.original_file ??= existing.file;
                existing.file = additions.shift();
                delete existing.missing;
                existing.start = existing.end = 0;
            }
            for (const file of additions) {
                const id = uid();
                form.config.media.push({ id, kind, file });
                if (shot) {
                    const target = form.config.shots.find(s => s.id === shot.id);
                    if (target) { target.image = id; form.config.automatic = false; }
                }
            }
        });
        await form.run('capture');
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

function tile(form, kind, item, drawer) {
    const box = el('div', 'ct-tile');
    const file = el('input'); file.type = 'file'; file.accept = accepted[kind]; file.multiple = !item; file.hidden = true;
    file.onchange = () => addFiles(form, [...file.files], kind, item);
    box.ondragover = event => { event.stopPropagation(); event.preventDefault(); box.classList.add('ct-over'); };
    box.ondragleave = () => box.classList.remove('ct-over');
    box.ondrop = event => {
        event.preventDefault(); event.stopPropagation(); box.classList.remove('ct-over');
        if (event.dataTransfer.files.length) addFiles(form, [...event.dataTransfer.files], kind, item);
    };
    box.append(file);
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

function sourceDetails(form, kind, item, file, ref, drawer) {
    const details = el('div', 'ct-stack');
    details.append(el('strong', 'ct-source-name', form.name(item)));
    const controls = el('div', 'ct-line');
    const move = direction => form.edit(() => {
        const all = form.config.media, same = all.filter(s => s.kind === kind), target = same[same.indexOf(item) + direction];
        if (target) {
            const a = all.indexOf(item), b = all.indexOf(target);
            [all[a], all[b]] = [target, item];
        }
    });
    controls.append(button('←', 'Move this source one place earlier in the row.', () => move(-1), 'Move source left'),
        button('→', 'Move this source one place later in the row.', () => move(1), 'Move source right'),
        button('Replace', 'Choose a new file for every use of this slot. This resets its trim points.', () => file.click()),
        button('×', 'Remove this slot and clear its assignments. The file stays on disk.', () => form.edit(state => state.remove(item)), 'Remove source'));
    if (item.binding && item.file) controls.append(button('Reset', 'Remove the local replacement and read the connected source again.', () => {
        form.edit(() => { delete item.file; }); form.run('capture');
    }));
    if (ref && !item.missing) {
        const preview = el(kind === 'image' ? 'img' : kind, 'ct-source-preview');
        preview.src = ref; preview.controls = true; drawer.append(preview);
    }
    details.append(controls);
    if (kind !== 'image') {
        const trim = el('div', 'ct-line');
        trim.append(form.number(item, 'start', 'In (s)', 0), form.number(item, 'end', 'Out (0 = end)', 0),
            button('Apply trim', 'Rebuild timing using the selected interval. The original source stays intact.', () => form.run('build')),
            button('Reset trim', 'Use the full source again and refresh timing.', () => {
                form.edit(() => { item.start = item.end = 0; }); form.run('build');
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
    assign.disabled = !form.config.shots.some(s => !s.locked) || !form.config.media.some(m => m.kind === 'image');
    controls.append(form.choice(form.config, 'image_assignment', 'Image assignment', modes,
        'Choose how newly built shots get references. Click Assign images to update existing shots.', modes[0]),
        assign, el('span', 'ct-hint', assignmentTips[form.config.image_assignment ?? modes[0]]));
    return controls;
}

export function sources(form) {
    const grid = el('div', 'ct-sources');
    if (form.config.removed.length) grid.append(button('Restore slots',
        'Read connected sources again, including removed slots.', () => {
            form.edit(() => { form.config.removed = []; });
            form.run('capture');
        }));
    for (const kind of kinds) {
        const row = el('div', 'ct-source ct-card'), items = form.config.media.filter(m => m.kind === kind);
        const line = el('div', 'ct-line');
        line.append(el('strong', '', ({image:'Images',video:'Footage',audio:'Recordings'})[kind]), el('span', 'ct-hint', String(items.length)));
        if (kind === 'audio') line.append(form.audioChoice('master', 'Use'));
        const slots = el('div', 'ct-slots'), drawer = el('div', 'ct-source-drawer');
        slots.dataset.kind = kind;
        for (const item of items) slots.append(tile(form, kind, item, drawer));
        row.append(line, tile(form, kind), slots);
        if (drawer.childElementCount) row.append(drawer);
        grid.append(row);
    }
    return grid;
}
