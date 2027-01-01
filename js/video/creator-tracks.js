/** All lanes, media playback and draggable edges share the same presentation clock. */
import { element as el } from '../panels/panel-controls.js';
import { button, describe, overlay } from './creator-help.js';
import { clamp, times } from './creator-state.js';

const fmt = n => Number(n.toFixed(3));
const percent = n => (n * 100) + '%';
const track = (form, parent, id, name, tip, visible = true) => {
    const row = el('div', 'ct-lane');
    row.dataset.track = id;
    row.title = tip;
    row.hidden = !(form.tracks[id] ?? visible);
    row.append(el('span', 'ct-lane-name', name));
    const cells = el('div', 'ct-cells');
    row.append(cells); parent.append(row); return cells;
};

const labelSteps = [.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400, 21600, 43200];

function timeRuler(form, lane, total) {
    const scale = el('div', 'ct-scale');
    lane.append(scale);
    // Measure the time axis after mounting. Both node resizing and timeline zoom change its width.
    form.rulerObserver?.disconnect();
    form.rulerObserver = new ResizeObserver(([{ contentRect: { width } }]) => {
        if (!width) return;
        const pixels = total ? width / total : Infinity;
        const gap = 12 + 10 * String(Math.floor(total)).length;
        const step = labelSteps.find(s => s * pixels >= gap + (s < 1 ? 14 : 0)) ?? Math.ceil(total);
        const minor = pixels >= 14 ? .5 : pixels >= 7 ? 1 : step / 5;
        const marks = document.createDocumentFragment();
        for (let i = 0; i * minor <= total + 1e-8; i++) {
            const time = i * minor;
            const mark = el('span', 'ct-tick');
            mark.style.left = percent(total ? time / total : 0);
            if (time % step === 0) {
                const label = el('span', '', time + 's');
                if (time && (total - time) * pixels < 4 * label.textContent.length) label.style.transform = 'translateX(-100%)';
                mark.append(label);
            }
            marks.append(mark);
        }
        scale.replaceChildren(marks);
    });
    form.rulerObserver.observe(scale);
}

function peaks(form, lane) {
    const { peaks, soundtrack_duration: duration } = form.ui;
    if (!peaks?.length) { lane.append(el('span', 'ct-hint', 'No soundtrack')); return; }
    // One path follows live palette changes without repainting a canvas in JS.
    const wave = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    wave.setAttribute('class', 'ct-wave');
    wave.setAttribute('viewBox', '0 0 2048 60');
    wave.setAttribute('preserveAspectRatio', 'none');
    wave.setAttribute('aria-label', 'Soundtrack waveform');
    const path = document.createElementNS(wave.namespaceURI, 'path');
    const bars = [];
    for (let x = 1; x < 2048; x += 3) {
        let t = x / 2048 * form.total / duration;
        if (form.config.audio.fit === 'repeat') t %= 1;
        const h = Math.max(1, (peaks[Math.floor(t * peaks.length)] ?? 0) * 58);
        bars.push('M' + x + ' ' + fmt((60 - h) / 2) + 'v' + fmt(h));
    }
    path.setAttribute('d', bars.join(''));
    wave.append(path);
    lane.append(wave);
}

function videoStrip(form, lane) {
    const videos = form.videos;
    if (!videos.length) { lane.append(el('span', 'ct-hint', 'No footage')); return; }
    for (const clip of videos) {
        const cell = el('div', 'ct-film');
        cell.title = form.name(clip.item) + ' · ' + fmt(clip.length) + ' s after trimming. Click to preview here.';
        cell.style.flex = clip.length;
        const count = Math.max(1, Math.round(14 * clip.length / form.videoLength));
        const source = form.url(clip.item);
        if (source) {
            for (let i = 0; i < count; i++) {
                const picture = el('video');
                picture.muted = true; picture.preload = 'metadata';
                picture.src = source + '#t=' + ((clip.item.start || 0) + (i + .5) * clip.length / count);
                cell.append(picture);
            }
        }
        lane.append(cell);
    }
}

function toolbar(form, content, view, t) {
    const bar = el('div', 'ct-line ct-toolbar');
    const shots = form.config.shots;
    const split = button('Split','Split the shot at the playhead.',() => form.change('split'),'Split shot');
    const merge = button('Merge','Join this shot with the next. Unlock both shots first.',() => form.change('merge'),'Merge shot');
    const edit = el('select','ct-edit');
    edit.setAttribute('aria-label','Edit shot');
    describe(edit,'Add, duplicate, move or delete the selected shot.');
    edit.add(new Option('Edit shot…',''));
    const options = {};
    for (const [action,label] of Object.entries({add:'Add after',duplicate:'Duplicate',left:'Move earlier',right:'Move later',delete:'Delete shot'})) {
        const option = options[action] = new Option(label,action);
        edit.add(option);
    }
    edit.onchange = () => { if (edit.value) form.change(edit.value); };
    form.syncTools = () => {
        const i = form.index;
        split.disabled = !form.row || form.position <= t[i] || form.position >= t[i+1];
        merge.disabled = !shots[i+1] || form.row.locked || shots[i+1].locked;
        options.duplicate.disabled = options.delete.disabled = !form.row;
        options.left.disabled = !i;
        options.right.disabled = !shots[i+1];
    };
    const zoom = el('input','ct-zoom');
    Object.assign(zoom,{type:'range',min:1,max:12,step:.25,value:form.zoom});
    zoom.setAttribute('aria-label','Timeline zoom');
    describe(zoom,'Magnify the timeline for precise cuts. Use Shift and the wheel to scroll along the timeline.');
    const resize = () => {
        form.zoom = Number(zoom.value);
        content.style.width = percent(form.zoom);
        if (view.isConnected) form.follow();
    };
    zoom.oninput = resize;
    resize();
    const fit = button('Fit','Show the complete edit.',() => { zoom.value = 1; resize(); });
    const tracks = button('Tracks','Show or hide timeline tracks.',() => {
        const dialog = overlay(form,'Timeline tracks');
        for (const [id,label] of Object.entries({refs:'References',prompts:'Prompts',footage:'Footage',audio:'Audio',transitions:'Transitions',parts:'Render parts'})) {
            const item = el('label','ct-line'), check = el('input');
            check.type = 'checkbox';
            const lane = content.querySelector('[data-track="' + id + '"]');
            check.disabled = !lane;
            check.checked = !!lane && !lane.hidden;
            check.onchange = () => show(id,check.checked);
            item.append(check,document.createTextNode(label + (lane ? '' : ' · Calculate parts first')));
            dialog.append(item);
        }
        dialog.showModal();
    });
    tracks.className = 'ct-tracks-button';
    function show(id, visible) {
        form.tracks[id] = visible;
        const lane = content.querySelector('[data-track="' + id + '"]');
        if (lane) lane.hidden = !visible;
        bar.querySelector('[data-toggle="' + id + '"]')?.setAttribute('aria-pressed', visible);
        if (visible && lane) view.scrollTop = lane.offsetTop + lane.offsetHeight - view.clientHeight;
    }
    const summary = !shots.length && form.ui.preview?.footage ? 'Source preview' : shots.length + ' shots';
    bar.append(el('strong','ct-title','Timeline'),el('span','ct-hint',summary + ' · ' + fmt(form.total) + ' s'),
        split,merge,edit,el('span','ct-grow'),tracks);
    for (const [id,label] of [['prompts','Prompts'],['parts','Parts']]) {
        const lane = content.querySelector('[data-track="' + id + '"]');
        const b = button(label,'Toggle the ' + label.toLowerCase() + ' track.',() => show(id,lane.hidden));
        b.dataset.toggle = id;
        b.disabled = !lane;
        b.setAttribute('aria-pressed',!!lane && !lane.hidden);
        bar.append(b);
    }
    bar.append(el('span','ct-hint','Zoom'),zoom,fit);
    return bar;
}


export function timeline(form) {
    const shots = form.config.shots, t = times(shots), total = t.at(-1) || form.total, fps = form.fps;
    const box = el('section','ct-timeline'), view = el('div','ct-scroll'), content = el('div','ct-tracks');
    view.append(content);
    const ruler = track(form,content,'time','Time','Click to seek or drag to scrub. Zoom in to see half-second labels.');
    timeRuler(form, ruler, total);
    const lane = track(form,content,'shots','Shots','Select a shot or drag an edge to move a cut.');
    const prompts = track(form,content,'prompts','Prompts','Hover to read a shot prompt. The diamond marks a locked prompt.');
    const refs = track(form,content,'refs','References','Pictures assigned to each shot.',false);
    videoStrip(form, track(form,content,'footage','Footage','Source clips in playback order after trimming.',!!form.videos.length));
    peaks(form, track(form,content,'audio','Audio','Soundtrack volume. Click to seek to an audible cue.',
        !!form.ui.peaks?.length || form.config.media.some(m => m.kind === 'audio')));
    const transitions = track(form,content,'transitions','Transitions','Visual blend and motion into the next shot.',
        form.config.transition.picture !== 'cut' || shots.some(s => s.transition));
    const lanes = [lane,refs,prompts,transitions];
    const head = form.head = el('div', 'ct-head');
    ruler.append(head);
    function moment(event, dragging = false) {
        const rect = ruler.getBoundingClientRect();
        let value = clamp((event.clientX - rect.left) / rect.width, 0, 1) * total;
        if (form.snap) {
            if (!dragging) value = t.find(x => Math.abs(x - value) * rect.width < 5 * total) ?? value;
            value = Math.round(value * fps) / fps;
        }
        return clamp(value, 0, total);
    }
    shots.forEach((s, i) => {
        const slot = form.config.media.find(m => m.id === s.image);
        const effect = s.transition ?? form.config.transition;
        const labels = [(i + 1) + '   ·   ' + fmt(s.duration) + ' s', slot ? form.name(slot) : '—',
            (s.locked ? '◆ ' : '') + (s.prompt || 'Empty'), i + 1 < shots.length ? effect.picture + '  /  ' + effect.motion : 'End'];
        lanes.forEach((lane, k) => {
            const cell = el('div', 'ct-cell', labels[k]);
            cell.style.width = percent(s.duration / total);
            cell.title = labels[k]; cell.dataset.shot = i;
            cell.dataset.origin = s.origin;
            cell.classList.toggle('ct-current', i === form.index);
            if (k === 0) {
                cell.classList.add('ct-clip');
                const title = el('strong','',String(i+1).padStart(2,'0') + (s.locked ? ' ◆' : ''));
                if (s.draft != null) title.append(el('span','ct-dot',' ●'));
                cell.replaceChildren(title,el('small','',fmt(s.duration) + ' s'));
            }
            if (k <= 1 && slot && form.url(slot)) {
                const img = el('img'); img.src = form.url(slot); img.draggable = false;
                img.alt = form.name(slot);
                if (k === 0) cell.prepend(img); else cell.replaceChildren(img);
            }
            lane.append(cell);
        });
        if (i) {
            const edge = el('div', 'ct-edge');
            const origin = {manual: 'Manual cut', detected: 'Detected cut', distributed: 'Distributed cut'}[s.origin] ?? 'Shot boundary';
            edge.title = origin + ' at ' + fmt(t[i]) + ' s. Drag to adjust both shots without changing their combined length.';
            edge.dataset.origin = s.origin;
            edge.style.left = percent(t[i] / total);
            edge.onpointerdown = event => {
                if (event.button !== 0) return;
                form.pausePreview();
                event.preventDefault(); event.stopPropagation();
                edge.setPointerCapture(event.pointerId);
                // A click must not quantize a source cut onto the output frame grid.
                const dragged = e => Math.abs(e.clientX - event.clientX) >= 4;
                const move = e => clamp(moment(e, true), form.snap ? (Math.floor(t[i-1] * fps + 1e-6)+1)/fps : t[i-1]+.001,
                    form.snap ? (Math.ceil(t[i+1] * fps - 1e-6)-1)/fps : t[i+1]-.001);
                edge.onpointermove = e => {
                    const value = dragged(e) ? move(e) : t[i];
                    edge.style.left = percent(value / total); form.readout.textContent = 'Cut ' + fmt(value) + ' s';
                };
                edge.onpointerup = e => {
                    edge.onpointermove = null;
                    if (!dragged(e)) {
                        edge.style.left = percent(t[i] / total);
                        form.seek(form.position);
                        return;
                    }
                    const value = move(e);
                    if (!form.pinned) { form.position = value; form.index = i; }
                    form.edit(state => state.moveBoundary(i, value));
                };
                edge.onpointercancel = () => form.render();
            };
            lanes[0].append(edge);
        }
    });
    form.partBounds = null;
    if (form.config.parts?.length) {
        const parts = track(form,content,'parts','Render parts', 'A shot can span several model renders. Underlined parts need regeneration.');
        parts.parentElement.classList.add('ct-render-parts');
        const plan = form.config.parts;
        const rate = form.config.fps || fps;
        const starts = new Map(shots.map((s, i) => [s.id, t[i]]));
        // Draw shared cuts on the edit clock. A technical split inside a shot
        // has no edit boundary, so use its actual output frame instead.
        const bounds = plan.map((part, i) => {
            const first = part.shots?.[0];
            if (starts.has(first) && plan[i - 1]?.shots?.at(-1) !== first) return starts.get(first);
            return part.start / rate;
        });
        bounds.push(total);
        form.partBounds = bounds;
        plan.forEach((part, i) => {
            const cell = el('div', 'ct-cell', String(i + 1));
            cell.style.width = percent((bounds[i + 1] - bounds[i]) / total);
            cell.title = 'Part ' + (i + 1) + ' · ' + part.count + ' frames';
            if (form.config.run?.restart && i >= form.config.run.restart - 1) {
                cell.classList.add('ct-redo');
                cell.title += ' · Regenerate when resuming this edit.';
            }
            parts.append(cell);
        });
    }
    content.onpointerdown = e => {
        if (!total || e.target.closest('.ct-lane-name') || e.button !== 0) return;
        e.preventDefault(); form.pausePreview(); content.setPointerCapture(e.pointerId);
        form.seek(moment(e));
        content.onpointermove = event => form.seek(moment(event));
        content.onpointerup = content.onpointercancel = () => {
            content.onpointermove = null;
            form.select(form.atTime());
        };
    };
    box.append(toolbar(form,content,view,t),view);
    return box;
}
