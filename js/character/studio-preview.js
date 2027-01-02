/** Image-space review and normalized drawing. The stored source never changes. */
import { element as el } from '../panels/panel-controls.js';
import { button, describe } from '../video/creator-help.js';
import { box, text } from './layout/controls.mjs';

// One temporary pane follows the render across embedded and expanded layouts.
// Sampler frames never become references, gallery entries or workflow values.
export class SamplerPreview {
    constructor() {
        this.image = el('img');
        this.image.alt = 'Live sampler preview';
        this.image.draggable = false;
        this.count = text('', 'grow mono');
        this.steps = text('', 'muted mono');
        this.bar = el('progress', 'cs-progress');
        this.bar.setAttribute('aria-label', 'Sampling progress');
        this.waiting = text('Waiting for the next image…', 'muted');
        this.panel = box('gallery', box('row cs-live', text('Live preview', 'tag'), this.count, this.steps),
            box('stage', this.image, this.waiting), this.bar);
    }
    mount(shell) {
        // Expanding or closing the dialog rebuilds the gallery around the same live image.
        if (!shell.contains(this.panel)) shell.querySelector('.workspace > .gallery')?.replaceWith(this.panel);
    }
    frame(blob, loop) {
        const previous = this.url;
        this.image.src = this.url = URL.createObjectURL(blob);
        this.image.hidden = false;
        this.waiting.hidden = true;
        if (loop?.total) this.count.textContent = 'Image ' + (loop.index + 1) + ' / ' + loop.total;
        if (previous) URL.revokeObjectURL(previous);
    }
    step({value, max}) {
        if (this.bar.position === 1) return;
        this.steps.textContent = 'Step ' + value + ' / ' + max;
        this.bar.max = max;
        this.bar.value = value;
    }
    clear() {
        if (this.url) URL.revokeObjectURL(this.url);
        this.url = null;
        this.image.removeAttribute('src');
        this.image.hidden = true;
        this.count.textContent = this.steps.textContent = '';
        this.waiting.hidden = false;
        this.bar.value = 0;
    }
}

const clamp = n => Math.max(0, Math.min(1, n));
const round = n => Math.round(clamp(n) * 10000) / 10000;

function drawing(form, image, face) {
    const c = form.config, canvas = el('canvas', 'cs-draw');
    const key = face ? 'crop' : 'rect', paint = !face && form.brush !== 'rectangle';
    const point = event => {
        const bounds = canvas.getBoundingClientRect();
        return [round((event.clientX - bounds.left) / bounds.width), round((event.clientY - bounds.top) / bounds.height)];
    };
    let start, current, draft;
    const source = new Image();
    const draw = () => {
        if (!source.naturalWidth) return;
        const [w, h] = face ? [source.naturalWidth, source.naturalHeight] : form.dimensions();
        const scale = Math.min(1, 1200 / Math.max(w, h));
        canvas.width = Math.round(w * scale); canvas.height = Math.round(h * scale);
        const W = canvas.width, H = canvas.height, ctx = canvas.getContext('2d');
        const [x, y, zoom] = face ? [0, 0, 1] : c.framing;
        const factor = Math.min(source.width / w, source.height / h) / zoom;
        const cw = Math.round(w * factor), ch = Math.round(h * factor);
        ctx.drawImage(source, Math.round((source.width - cw) * x), Math.round((source.height - ch) * y), cw, ch, 0, 0, W, H);
        const accent = getComputedStyle(canvas).getPropertyValue('--rv-accent').trim() || '#50c7fa';
        const overlay = el('canvas'); overlay.width = W; overlay.height = H;
        const layer = overlay.getContext('2d');
        layer.fillStyle = layer.strokeStyle = ctx.strokeStyle = accent;
        layer.lineCap = layer.lineJoin = 'round';
        if (face || ['rectangle', 'combined'].includes(c.mask_mode)) {
            const [a, b, d, e] = draft ?? c[key], rect = [a * W, b * H, (d - a) * W, (e - b) * H];
            if (!face) layer.filter = 'blur(' + c.feather * scale + 'px)';
            layer.fillRect(...rect); layer.filter = 'none';
            ctx.lineWidth = 2; ctx.setLineDash([6, 4]); ctx.strokeRect(...rect);
        }
        if (!face && ['paint', 'combined'].includes(c.mask_mode)) {
            for (const stroke of current ? [...c.strokes, current] : c.strokes) {
                layer.globalCompositeOperation = stroke.erase ? 'destination-out' : 'source-over';
                layer.lineWidth = Math.min(W, H) * stroke.size;
                layer.beginPath();
                for (const [px, py] of stroke.points) layer.lineTo(px * W, py * H);
                if (stroke.points.length === 1) layer.lineTo(stroke.points[0][0] * W + .01, stroke.points[0][1] * H);
                layer.stroke();
            }
        }
        ctx.globalAlpha = .35; ctx.drawImage(overlay, 0, 0);
    };
    canvas.onpointerdown = e => {
        if (e.button !== 0 || !face && c.mask_mode === 'connected') return;
        e.preventDefault(); canvas.setPointerCapture(e.pointerId); start = point(e);
        if (paint) current = { erase: form.brush === 'erase', size: form.strokeSize, points: [start] };
    };
    canvas.onpointermove = e => {
        if (!start) return;
        const [x, y] = point(e);
        if (current) current.points.push([x, y]);
        else draft = [Math.min(x, start[0]), Math.min(y, start[1]), Math.max(x, start[0]), Math.max(y, start[1])];
        draw();
    };
    canvas.onpointerup = () => {
        if (current) form.edit(() => c.strokes.push(current));
        else if (draft && draft[2] > draft[0] && draft[3] > draft[1]) form.edit(() => { c[key] = draft; });
        start = current = draft = null;
    };
    canvas.onpointercancel = () => { start = current = draft = null; draw(); };
    source.onload = draw;
    source.src = form.url(image);
    form.redraw = draw;
    return describe(canvas, face ? 'Drag to set the face crop, then choose Crop or Restore.' : 'Drag to set the placement area or draw mask strokes.');
}

export function preview(form) {
    const c = form.config, box = el('div', 'gallery cs-preview'), stage = el('div', 'stage cs-stage');
    const header = el('div', 'row cs-head'), film = el('div', 'ct-scroll cs-film');
    const items = [];
    const add = (file, title) => { if (file) items.push({ file, title }); };
    const focus = form.focus;
    const face = focus === 'Identity' && form.drawing && c.sources.face;
    const scene = focus === 'Scene' && form.drawing && c.sources.scene;
    if (focus === 'Proportions' && c.mode === 'proportions') {
        add(c.prepared.front, 'Front guide'); add(c.prepared.rear, 'Rear guide');
    } else if (focus === 'Scene') {
        add(c.prepared.scene, 'Prepared scene'); add(c.prepared.mask, 'Placement mask');
        add(c.sources.scene, 'Source scene'); add(c.sources.mask, 'Connected mask');
    } else if (focus === 'Poses') {
        for (const [i, shot] of c.shots.entries()) add(shot.reference, 'Pose ' + (i + 1));
        c.sources.poses?.forEach((image, i) => {
            if (!items.some(item => item.file === image)) add(image, 'Pose ' + (i + 1));
        });
    }
    const roles = items.length && ['Scene','Poses','Proportions'].includes(focus) ? []
        : focus === 'Wardrobe' ? ['outfit'] : focus === 'Identity' ? ['face']
        : c.mode === 'simple' ? ['face', 'outfit']
        : focus === 'Views' ? ['front', 'rear'] : ['face', 'outfit', 'front', 'rear'];
    for (const role of roles) {
        const label = role[0].toUpperCase() + role.slice(1);
        const current = form.reference('candidates', role), approved = form.reference('approved', role);
        add(current, label + (approved === current ? ' · Approved' : ' · Candidate'));
        const raw = c.mode === 'proportions' && current && c.prepared['raw_' + role];
        if (raw && raw !== approved && raw !== current) add(raw, label + ' · Before fitting');
        const base = c.mode === 'proportions' && c.prepared['base_' + role];
        if (base && ![current, raw, approved, c.sources[role]].includes(base)) add(base, label + ' · Edit source');
        if (approved !== current) add(approved, label + ' · Approved');
        if (![current,approved].includes(c.sources[role])) add(c.sources[role], label + ' · Source');
        if (focus === 'Views' && c.mode === 'proportions') add(c.prepared[role], label + ' guide');
    }
    if (!items.length) add(c.sources.scene, 'Scene');
    const index = Math.max(0, items.findIndex(item => item.file === form.current));
    const item = items[index];
    header.append(el('strong', 'heading grow', face || scene ? 'Draw on source' : item?.title ?? 'Reference preview'));
    if (face || scene) stage.append(drawing(form, face || scene, !!face));
    else if (item) {
        const shown = form.compare && items.length > 1 ? [item, items[form.compareIndex === index || !items[form.compareIndex]
            ? (index + 1) % items.length : form.compareIndex]] : [item];
        for (const {file, title} of shown) {
            const img = el('img'); img.src = form.url(file); img.alt = img.title = title; stage.append(img);
        }
        if (items.length > 1) {
            const compare = button('Compare', 'Click another thumbnail to compare it with this view.', () => {
                form.compare = !form.compare; form.compareIndex = undefined; form.render();
            });
            compare.setAttribute('aria-pressed', !!form.compare); header.append(compare);
        }
    } else {
        const empty = el('div', 'cs-empty');
        empty.append(el('strong', '', 'Start with a face and an outfit'),
            el('div', '', 'Drop a portrait here or open Identity to import a connected image.'));
        stage.append(empty);
        form.drop(stage, 'face');
    }
    if (form.gallery.current) header.append(button('Back to gallery','Return to the last viewed take.', () => form.back()));
    items.forEach(({ file, title }, i) => {
        const tile = button('', title, () => {
            if (form.compare && !form.drawing) form.compareIndex = i;
            else form.current = file;
            form.drawing = false; form.render();
        });
        tile.className = 'cs-tile'; tile.setAttribute('aria-pressed', index === i && !form.drawing);
        const image = el('img'); image.loading = 'lazy'; image.src = form.url(file, true); image.alt = title;
        tile.append(image, el('span', '', title.split(' · ')[0])); film.append(tile);
    });
    box.append(header, stage);
    if (items.length > 1) box.append(film);
    return box;
}
