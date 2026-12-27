/** Image slot editor and preview. Copyright (c) 2026 r-vage. Apache-2.0. */
import { api } from '../comfy/index.js';
import { button, element } from '../panels/panel-controls.js';
import { runActions } from '../panels/panel-run.js';
import { createRvToolsImageBrowser, invalidateImageBrowserThumbnail, invalidateImageBrowserThumbnailSource } from '../image/image-browser.js';
import { imageFiles, imageURL, imageParams } from '../image/image-loader-api.js';
import { GROUPS, LABELS } from './image-timeline-state.js';
import { LoaderEditor, block, choices, group, iconButton, note, numberLabel, numeric, title, toggle } from './loader-editor.js';

const fileKey = file => file ? `${file.source}/${file.filename}` : '';
const anchors = [['left', 'center', 'right'], ['top', 'center', 'bottom']];
const position = row => `${anchors[0].indexOf(row.crop_x) * 50}% ${anchors[1].indexOf(row.crop_y) * 50}%`;

export class ImageTimelineForm {
    constructor(controller) {
        this.controller = controller;
        this.lists = {};
        this.sizes = new Map();
        this.request = 0;
        this.source = 'input';
        this.events = new AbortController();
        this.ui = new LoaderEditor(controller, false, {
            render: () => this.render(),
            add: () => this.edit(state => state.add()),
            choose: () => { void this.loadList(this.source); this.browser.open(); },
            select: id => this.select(id),
            reorder: (id, dest) => this.edit(state => state.move(id, dest)),
            include: id => this.update(id, { enabled: !this.config.images.find(row => row.id === id).enabled }),
            remove: () => this.edit(state => state.remove(this.state.editor.activeId)),
            close: () => this.browser.close(),
            restore: (config, id) => {
                this.view = null;
                controller.edit(state => { state.config = config; state.editor.activeId = id; });
            },
            thumbnail: file => api.apiURL('/rvtools/load_image/thumbnail?' + new URLSearchParams(imageParams(file.filename, file.source))),
        });
        this.status = this.ui.status;
        this.frame = this.ui.screen;
        this.picture = block('eit-picture');
        this.image = element('img');
        this.image.alt = 'Timeline image preview';
        this.image.draggable = false;
        this.guide = block('eit-guide');
        this.image.onload = () => {
            this.sizes.set(this.previewKey, [this.image.naturalWidth, this.image.naturalHeight]);
            this.previewSize();
        };
        this.image.onerror = () => { this.status.textContent = 'Image unavailable. Choose another file or refresh the list.'; };
        this.picture.append(this.image, this.guide);
        this.frame.append(this.picture);
        this.picture.onpointerdown = event => this.startCrop(event);
        this.picture.onpointermove = event => this.moveCrop(event);
        this.picture.onlostpointercapture = () => {
            if (!this.drag) return;
            const { id, crop_x, crop_y } = this.drag;
            this.drag = null;
            const row = this.state.active();
            if (row?.id === id && (row.crop_x !== crop_x || row.crop_y !== crop_y)) this.update(id, { crop_x, crop_y });
        };
        for (const host of [this.frame, this.ui.strip]) {
            host.ondragover = event => {
                if (!event.dataTransfer.types.includes('Files')) return;
                event.preventDefault(); event.stopPropagation(); host.classList.add('ml-drop');
            };
            host.ondragleave = event => { if (!host.contains(event.relatedTarget)) host.classList.remove('ml-drop'); };
            host.ondrop = event => {
                host.classList.remove('ml-drop');
                if (!event.dataTransfer.files.length) return;
                event.preventDefault(); event.stopPropagation();
                void this.upload(event.dataTransfer.files, { append: host === this.ui.strip });
            };
        }
        this.previous = iconButton('left', 'Previous slot', () => this.ui.step(-1));
        this.next = iconButton('right', 'Next slot', () => this.ui.step(1));
        this.count = element('small');
        this.sizeLabel = element('small');
        this.ui.under.append(block('line ml-transport', this.previous, this.count, this.next, block('grow'), this.sizeLabel));
        this.canvasNote = note('');
        this.meta = block('eit-metadata');
        this.review = button('Review output', 'Review output', () => this.reviewOutput());
        this.updateActions = runActions(controller, {
            playText: 'Update previews', playLabel: 'Update image previews',
            runLocally: () => {
                if (this.hasDimensionInputs()) return false;
                this.refreshPreviews();
                return true;
            },
            beforeRun: () => this.refreshPreviews(),
        });
        this.updateActions.querySelector('button').classList.add('primary');
        this.ui.footer.append(this.review, this.updateActions);
        this.browser = createRvToolsImageBrowser({
            source: this.source, popoverClass: 'rv-image-picker',
            buildThumbnailURL: (file, source) => '/rvtools/load_image/thumbnail?' + new URLSearchParams(imageParams(file, source)),
            fetchThumbnail: url => api.fetchApi(url, { cache: 'no-store' }),
            onSourceChange: source => { this.source = source; return this.loadList(source); },
            onSelect: (filename, source) => {
                this.edit(state => { const row = state.active() ?? state.add(); if (row) state.update(row.id, { file: { filename, source } }); });
            },
            onRefresh: source => this.refresh(source), onUpload: files => this.upload(files),
        });
        this.browser.element.addEventListener('click', () => { if (!this.lists[this.source]) void this.loadList(this.source); }, { capture: true, signal: this.events.signal });
        this.ui.replace.replaceWith(this.browser.element);
        this.resize = new ResizeObserver(() => this.previewSize());
        this.resize.observe(this.frame);
    }

    get state() { return this.controller.state; }
    get config() { return this.state.config; }

    edit(action, input) {
        this.ui.remember(input);
        this.numericEdit = !!input;
        try { this.controller.edit(action, false); }
        finally { this.numericEdit = false; }
    }

    update(id, values, input) {
        this.edit(state => state.update(id, values), input);
    }

    select(id) {
        this.controller.edit(state => { state.editor.activeId = id; }, false);
    }

    pipeLink() { return this.controller.node.inputs?.find(input => input.name === 'pipe')?.link ?? null; }
    hasDimensionInputs() { return this.pipeLink() !== null; }
    refreshPreviews() {
        this.previewKey = ''; this.sizeKey = null; this.sizes.clear(); this.syncSummaries();
        if (!this.hasDimensionInputs()) this.status.textContent = 'Previews updated locally. No workflow queued.';
    }
    async loadList(source, refresh = false) {
        const request = ++this.request;
        try {
            const files = await imageFiles(source, refresh);
            if (this.dead || request !== this.request) return;
            this.lists[source] = files;
            if (this.source === source) this.browser.setFiles(files, this.state.active()?.file?.source === source ? this.state.active().file.filename : '');
        } catch (error) { if (!this.dead && request === this.request) this.browser.setStatus(error.message, true); }
    }
    async refresh(source) {
        invalidateImageBrowserThumbnailSource(source); await this.loadList(source, true);
        if (this.dead) return;
        this.previewKey = ''; this.metadataKey = null; this.sizeKey = null; this.sizes.clear(); this.syncSummaries();
        return { message: `Refreshed ${this.lists[source]?.length ?? 0} images` };
    }
    async upload(files, { append = false } = {}) {
        const accepted = [...files].filter(file => file.type.startsWith('image/') || /\.(png|jpe?g|webp|bmp|gif|tiff?)$/i.test(file.name));
        const id = append ? null : this.state.active()?.id, epoch = this.epoch;
        if (!accepted.length) return { errors: ['No supported images'] };
        try {
            const body = new FormData(); for (const file of accepted) body.append('images', file, file.name);
            const response = await api.fetchApi('/rvtools/load_image/upload', { method: 'POST', body, signal: this.events.signal });
            const result = await response.json(); if (!response.ok) throw Error(result.error ?? 'Upload failed.');
            if (this.dead || epoch !== this.epoch) return result;
            const loaded = result.files ?? [], reused = result.reused ?? 0, uploaded = loaded.length - reused;
            const counts = [uploaded && `Uploaded ${uploaded}`, reused && `Reused ${reused}`].filter(Boolean);
            const message = [...counts, ...(result.errors ?? [])].join(' · ');
            if (!loaded.length) {
                this.status.textContent = message;
                return { ...result, message };
            }
            // A reselected path can have new content on disk. Keep other previews cached.
            for (const filename of new Set(loaded)) {
                invalidateImageBrowserThumbnail(filename, 'input');
                this.sizes.delete(`input/${filename}`);
            }
            this.previewKey = ''; this.metadataKey = null; this.sizeKey = null;
            this.edit(state => {
                for (const [index, filename] of loaded.entries()) {
                    const row = index === 0 && id ? state.config.images.find(row => row.id === id) : null;
                    if (row) state.update(id, { file: { source: 'input', filename } });
                    else state.add({ source: 'input', filename });
                }
            });
            this.status.textContent = message;
            if (uploaded || !loaded.every(filename => this.lists.input?.includes(filename))) await this.loadList('input', true);
            return { ...result, message };
        } catch (error) {
            if (!this.dead) this.status.textContent = error.message;
            return { errors: [error.message], message: error.message };
        }
    }
    render() { this.syncSummaries(); }

    syncSummaries() {
        if (this.dead) return;
        const ui = this.ui, rows = this.config.images, row = this.state.active(), file = row?.file;
        const count = rows.filter(slot => slot.enabled && slot.file).length;
        if (ui.active?.id !== row?.id) this.view = null;
        ui.sync(rows, row, `${count} included · ${rows.length} / 128 slots`, slot => title(slot.fit));
        this.previous.disabled = ui.index <= 0;
        this.next.disabled = !row || ui.index === rows.length - 1;
        this.count.textContent = `${numberLabel(ui.index)} / ${String(rows.length).padStart(2, '0')}`;
        this.review.disabled = !count;
        const key = fileKey(file);
        if (this.previewKey !== key) {
            this.previewKey = key;
            this.status.textContent = '';
            this.source = file?.source ?? 'input';
            this.browser.setSource(this.source);
            this.browser.setFiles(this.lists[this.source] ?? [], file?.filename ?? '');
            if (file) this.image.src = imageURL(file.filename, file.source) + `&cb=${Date.now()}`;
            else this.image.removeAttribute('src');
        }
        this.picture.hidden = !file;
        ui.empty.hidden = !!file;
        ui.name.textContent = row ? `${numberLabel(ui.index)} · ${file?.filename || 'Empty slot'}` : 'Drop images to begin';
        ui.name.title = key;
        if (!this.view || (row?.fit !== 'crop' && this.view === 'Crop guide')) this.view = row?.fit === 'crop' ? 'Crop guide' : 'Output';
        if (!this.numericEdit) {
            const views = row?.fit === 'crop' ? ['Source', 'Crop guide', 'Output'] : ['Source', 'Output'];
            ui.views.replaceChildren(...views.map(label => toggle(label, label === this.view, () => {
                this.view = label; this.render();
            }, !!file)));
            this.settings(row);
            this.syncMetadata();
        }
        this.previewSize();
    }

    settings(row) {
        const ui = this.ui, setSize = patch => this.edit(state => Object.assign(state.config, patch));
        if (ui.tab === 2) {
            const dim = key => numeric(title(key), this.config[key], (n, field) =>
                this.edit(state => { state.config[key] = n; }, field), 8192);
            const { width, height } = this.config;
            ui.settings(group('Canvas size', block('pair', dim('width'), dim('height')),
                block('line', button('Auto', 'Automatic size', () => setSize({ width: 0, height: 0 })),
                    button('Swap', 'Swap dimensions', () => setSize({ width: height, height: width })),
                    button('1 ∶ 1', 'Square', () => setSize({ width: width || height || 1080, height: width || height || 1080 }))),
                note('Zero follows the first included image. Connected dimensions override local values.')),
                group('Preview dimensions', this.canvasNote, note(this.hasDimensionInputs()
                    ? 'Resolve inputs runs this loader and its required upstream nodes once.' : 'Local edits update immediately.')));
            return;
        }
        if (!row?.file) {
            ui.settings(group('Images', note('Drop files on the filmstrip to append or on the preview to replace. Empty slots are skipped.'),
                button('Choose image…', 'Choose image', ui.actions.choose)));
            return;
        }
        const update = (patch, input) => this.update(row.id, patch, input);
        if (ui.tab === 1) {
            ui.settings(ui.blend(row, this.controller.spec.blend_modes, update));
            return;
        }
        if (ui.tab === 3) {
            const used = this.config.images.findIndex(slot => slot.use_metadata);
            ui.settings(group('Image metadata', note(used < 0 ? 'No data source selected.' : 'Data source · ' + numberLabel(used)), this.meta));
            return;
        }
        const anchorsVisible = ['crop', 'inherit'].includes(row.fit);
        const grid = block('nine');
        for (const y of anchors[1]) for (const x of anchors[0]) {
            const b = toggle(title(y) + ' ' + x, y === row.crop_y && x === row.crop_x, () => {
                if (row.fit === 'crop') this.view = 'Crop guide';
                update({ crop_x: x, crop_y: y });
            });
            b.title = b.textContent;
            b.replaceChildren(element('i'));
            grid.append(b);
        }
        ui.settings(group(ui.name.textContent, block('line', toggle(row.enabled ? '✓ Included' : 'Excluded', row.enabled,
            () => ui.actions.include(row.id)))),
        group('Framing', choices({ pad: 'Pad', crop: 'Crop', stretch: 'Stretch', inherit: 'Inherit' }, row.fit, fit => {
            this.view = fit === 'crop' ? 'Crop guide' : 'Output'; update({ fit });
        }), anchorsVisible && block('focus', grid, block('', element('strong', '', title(row.crop_x) + ' · ' + title(row.crop_y)),
            note(row.fit === 'crop' ? 'Choose an anchor or drag the guide.' : 'Inherited fit previews as Pad. The renderer decides the final fit.')))),
        group('Output canvas', button('Edit canvas →', 'Edit canvas', () => ui.show(2))));
    }

    startCrop(event) {
        if (event.button !== 0 || this.view !== 'Crop guide') return;
        event.preventDefault();
        const { id, crop_x, crop_y } = this.state.active();
        this.drag = { id, crop_x, crop_y, x: event.clientX, y: event.clientY,
            initial: [anchors[0].indexOf(crop_x), anchors[1].indexOf(crop_y)] };
        this.picture.setPointerCapture(event.pointerId);
    }

    moveCrop(event) {
        if (!this.drag) return;
        const box = this.picture.getBoundingClientRect(), cut = this.guide.getBoundingClientRect();
        const dest = (i, start, delta, range) => range > 1 ? anchors[i][Math.min(2, Math.max(0,
            Math.round(this.drag.initial[i] + 2 * (delta - start) / range)))] : anchors[i][this.drag.initial[i]];
        this.drag.crop_x = dest(0, this.drag.x, event.clientX, box.width - cut.width);
        this.drag.crop_y = dest(1, this.drag.y, event.clientY, box.height - cut.height);
        this.previewSize();
    }

    reviewOutput() {
        const list = block('eit-review');
        for (const [i, row] of this.config.images.entries()) {
            if (!row.enabled || !row.file) continue;
            const b = button('', 'Inspect ' + row.file.filename, () => { dialog.close(); this.select(row.id); this.view = 'Output'; this.render(); });
            const image = element('img');
            image.loading = 'lazy';
            image.src = this.ui.actions.thumbnail(row.file);
            image.alt = row.file.filename;
            const box = block('eit-reviewed', image);
            box.style.aspectRatio = this.width + '/' + this.height;
            this.fitImage(image, row);
            b.append(box, element('span', '', numberLabel(i) + ' · ' + row.file.filename));
            list.append(b);
        }
        const dialog = this.ui.overlay('Output · ' + list.childElementCount + ' images',
            note('The images output contains a fitted batch. The timeline pipe keeps originals and transitions.'), list);
    }

    fitImage(image, row) {
        image.style.objectFit = ({ crop: 'cover', stretch: 'fill' })[row?.fit] ?? 'contain';
        image.style.objectPosition = row?.fit === 'crop' ? position(row) : 'center';
    }

    previewSize() {
        if (this.dead) return;
        const first = this.config.images.find(row => row.enabled && row.file)?.file, key = fileKey(first);
        if (key && !this.sizes.has(key) && this.sizeKey !== key) {
            this.sizeKey = key;
            if (this.sizeProbe) this.sizeProbe.onload = this.sizeProbe.onerror = null;
            const probe = this.sizeProbe = new Image();
            probe.onload = () => { if (!this.dead) { this.sizes.set(key, [probe.naturalWidth, probe.naturalHeight]); this.previewSize(); } };
            probe.src = imageURL(first.filename, first.source);
        }
        const [sourceW, sourceH] = this.sizes.get(key) ?? [1, 1];
        const dimensions = {}, sources = [], link = this.pipeLink();
        const known = link !== null && this.inputSizes?.link === link;
        for (const key of ['width', 'height']) {
            const value = known ? this.inputSizes[key] : null;
            dimensions[key] = value ?? this.config[key];
            sources.push(`${title(key)}: ${link === null ? 'local' : !known ? 'input pending' : value == null ? 'local (empty input)' : 'input'}`);
        }
        let { width, height } = dimensions;
        if (!width && !height) [width, height] = [sourceW, sourceH];
        else if (!width) width = Math.max(1, Math.round(height * sourceW / sourceH));
        else if (!height) height = Math.max(1, Math.round(width * sourceH / sourceW));
        this.width = width;
        this.height = height;
        this.ui.resolution.textContent = `${width} × ${height} · Canvas`;
        this.canvasNote.textContent = sources.join(' · ');
        const row = this.state.active();
        const original = this.view !== 'Output';
        const [w, h] = original ? (this.sizes.get(this.previewKey) ?? [width, height]) : [width, height];
        const scale = Math.min(this.frame.clientWidth / w, this.frame.clientHeight / h);
        this.picture.style.width = w * scale + 'px';
        this.picture.style.height = h * scale + 'px';
        this.fitImage(this.image, original ? null : row);
        this.guide.hidden = this.view !== 'Crop guide' || !row;
        if (!this.guide.hidden) {
            const extent = Math.min(w / width, h / height);
            const dx = width * extent / w, dy = height * extent / h;
            const anchor = this.drag || row;
            Object.assign(this.guide.style, { width: dx * 100 + '%', height: dy * 100 + '%',
                left: (1 - dx) * 50 * anchors[0].indexOf(anchor.crop_x) + '%',
                top: (1 - dy) * 50 * anchors[1].indexOf(anchor.crop_y) + '%' });
        }
        this.sizeLabel.textContent = this.view === 'Source' ? `${w} × ${h}` : `${width} × ${height}`;
        this.ui.signal.textContent = sources.some(value => value.includes('pending')) ? 'Input pending' :
            row?.fit === 'inherit' && !original ? 'Pad preview' : '';
        const run = this.updateActions.querySelector('button');
        run.textContent = this.hasDimensionInputs() ? 'Resolve inputs' : 'Update previews';
        run.setAttribute('aria-label', this.hasDimensionInputs() ? 'Resolve inputs' : 'Update image previews');
        run.title = this.hasDimensionInputs()
            ? 'Run the loader and its upstream inputs to resolve canvas dimensions.' : 'Refresh previews locally without queueing.';
    }

    syncMetadata() {
        const file = this.state.active()?.file, key = this.ui.tab === 3 ? fileKey(file) : '';
        if (key !== this.metadataKey) {
            this.metadataKey = key; this.metadataValues = null; this.metadataError = ''; this.metadataAbort?.abort();
            if (key) { this.metadataAbort = new AbortController(); void this.readMetadata(file, key, this.metadataAbort.signal); }
        }
        this.renderMetadata();
    }
    async readMetadata(file, key, signal) {
        try {
            const response = await api.fetchApi('/rvtools/load_image/metadata?' + new URLSearchParams(imageParams(file.filename, file.source)), { cache: 'no-store', signal });
            const data = await response.json(); if (!response.ok) throw Error(data.error ?? 'Unable to read metadata.');
            if (this.dead || signal.aborted || key !== this.metadataKey) return;
            this.metadataValues = data.values ?? {};
        } catch (error) {
            if (this.dead || signal.aborted || key !== this.metadataKey) return;
            this.metadataError = error.message;
        }
        this.renderMetadata();
    }
    renderMetadata() {
        const row = this.state.active();
        if (this.ui.tab !== 3 || !row?.file) return;
        this.meta.replaceChildren();
        const body = element('div', 'eit-metadata-body'); this.meta.append(body);
        const use = button('Use metadata', 'Use selected image metadata', () => this.update(row.id, { use_metadata: !row.use_metadata }));
        use.setAttribute('aria-pressed', String(row.use_metadata)); use.disabled = !row.enabled; body.append(use);
        body.append(element('div', 'rv-panel-note', 'One image supplies the selected metadata groups to the output PIPE.'));
        if (!this.metadataValues) { body.append(element('div', 'rv-panel-note', this.metadataError || 'Reading generation settings…')); return; }
        const values = this.metadataValues;
        if (!Object.keys(values).length) body.append(element('div', 'rv-panel-note', 'No generation settings found.'));
        for (const [key, fields] of Object.entries(GROUPS)) {
            const field = element('div', 'rv-panel-field'), label = element('label'), check = element('input'); check.type = 'checkbox';
            const available = fields.some(name => Object.hasOwn(values, name));
            check.checked = available && row.metadata_fields[key]; check.disabled = !available;
            check.setAttribute('aria-label', `Include ${LABELS[key].toLowerCase()}`);
            check.onchange = () => this.update(row.id, { metadata_fields: { ...row.metadata_fields, [key]: check.checked } });
            label.append(check, element('span', '', LABELS[key])); field.append(label);
            const value = fields.filter(name => Object.hasOwn(values, name)).map(name => `${fields.length > 1 ? `${name}: ` : ''}${values[name]}`).join(' · ');
            if (available && ['positive', 'negative'].includes(key)) {
                const text = element('textarea'); text.rows = 2; text.readOnly = true; text.value = value; text.setAttribute('aria-label', LABELS[key]); field.append(text);
            } else field.append(element('div', 'eit-value', available ? value : 'Not available'));
            body.append(field);
        }
    }
    executed(output) {
        const result = output?.rvtools_image_timeline?.[0]; if (!result) return;
        this.inputSizes = { ...result.input_dimensions, link: this.pipeLink() };
        this.status.textContent = result.report; this.previewSize();
    }
    dispose() { this.epoch = (this.epoch ?? 0) + 1; this.request++; this.ui.reset(); this.drag = null; this.metadataAbort?.abort(); this.metadataKey = null; this.inputSizes = null; }
    destroy() {
        this.dead = true; this.dispose(); this.events.abort(); this.resize.disconnect(); this.ui.destroy(); this.browser.destroy();
        this.image.onload = this.image.onerror = null; this.image.removeAttribute('src');
        if (this.sizeProbe) { this.sizeProbe.onload = this.sizeProbe.onerror = null; this.sizeProbe.src = ''; }
    }
}
