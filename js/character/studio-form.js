/** The left pane edits the project. The right pane always shows the corresponding media. */
import { app, api } from '../comfy/index.js';
import { enableCanvasPan } from '../panels/editor-pan.js';
import { element as el } from '../panels/panel-controls.js';
import { SizeControls } from '../panels/panel-size-controls.js';
import { BrowserTextSizes } from '../panels/panel-text-layout.js';
import { panelConnected } from '../panels/panel-pipe.js';
import { button, describe } from '../video/creator-help.js';
import { fetchModelList, fetchModelEntry, fetchModelTasks } from '../llm/metadata.js';
import { onLanguageRegistryChanged } from '../llm/registry-events.js';
import { collapse, renderStudio } from './layout/sections.mjs';
import { SamplerPreview } from './studio-preview.js';
import { action, box, image, text } from './layout/controls.mjs';

const capitalize = text => text[0].toUpperCase() + text.slice(1).replaceAll('_', ' ');
const line = (...children) => {
    const row = el('div', 'row wrap'); row.append(...children); return row;
};
const countText = (n, kind) => n + ' ' + kind + (n === 1 ? '' : 's');
const note = text => el('div', 'rv-panel-note', text);

function panArea(target, event) {
    if (target.matches('.stage > img')) {
        // The centered, contained image occupies only part of its element.
        const { naturalWidth, naturalHeight } = target;
        if (!naturalWidth || !naturalHeight) return false;
        const r = target.getBoundingClientRect();
        const scale = Math.min(r.width / naturalWidth, r.height / naturalHeight);
        return Math.abs(event.clientX - r.left - r.width / 2) > naturalWidth * scale / 2 ||
            Math.abs(event.clientY - r.top - r.height / 2) > naturalHeight * scale / 2;
    }
    return target.matches(
        '.top, .bottom, .status, .row, .grow, .settings, .gallery, .takes, .stage, .film, .cs-film, .review, .contact, ' +
        '.workspace :is(.block, .pair, .stack, .heading, h3, details), .stack > strong'
    );
}

const labels = {
    description: 'Manual description',
    single: 'Single prompt', manual: 'Manual prompt list', planner: 'Automatic Shot Planner',
    series: 'Photo Series', references: 'Pose references', prompt: 'Prompt only',
    describe: 'Describe scene', masked: 'Masked placement', combined: 'Rectangle + paint + connected',
};
function field(title, control, tip) {
    control.setAttribute('aria-label', title);
    const label = el('label', control.tagName === 'TEXTAREA' ? 'stack long' : 'field');
    label.append(el('span', '', title), describe(control, tip));
    return label;
}

export class StudioForm {
    constructor(controller) {
        this.controller = controller;
        this.root = controller.root;
        this.textSizes = new BrowserTextSizes('CharacterStudio');
        this.saved = controller.value();
        this.brush = 'rectangle';
        this.strokeSize = .06;
        this.message = 'Choose a project or import references to begin.';
        this.line = line; this.note = note;
    }
    get dirty() { return this.saved !== this.controller.value(); }
    get config() { return this.controller.state.config; }
    get editor() { return this.controller.state.editor; }
    get spec() { return this.controller.spec; }
    get focus() {
        const name = this.editor.focus;
        return {Resolution:'Project', Character:'Views', Gallery:'Generation'}[name] ?? name ?? 'Project';
    }
    get shot() { return this.config.shots.find(s => s.id === this.editor.shot) ?? this.config.shots[0]; }
    reference(group, role) {
        const c = this.config;
        if (role === 'front' || role === 'rear') {
            const key = c.view_keys[group + role] ?? '';
            if (!key.startsWith('import:') && key.startsWith('description:') !== (c.mode === 'description')) return;
        }
        return c[group][role];
    }
    get viewCount() {
        return ['front', 'rear'].filter(role => this.reference('approved', role)).length;
    }
    clearViews() {
        const c = this.config;
        for (const role of ['front', 'rear']) {
            for (const group of ['candidates', 'approved']) {
                if (c.mode === 'description' && c.view_keys[group + role]?.startsWith('import:')) continue;
                if (this.reference(group, role)) delete c[group][role];
            }
            if (!c.candidates[role]) {
                delete c.prepared['raw_' + role];
                delete c.view_keys['before_' + role];
            }
        }
    }
    dimensions() {
        const c = this.config;
        return [c.size.width, c.size.height];
    }
    url(filename, thumb = false) {
        const draft = filename.startsWith('rvtools-studio/');
        const params = new URLSearchParams(draft
            ? {filename: filename.split('/').at(-1), type:'temp', subfolder: filename.slice(0, filename.lastIndexOf('/'))}
            : {filename, type: 'output', subfolder: this.config.run});
        if (thumb) params.set('preview', 'webp;75');
        return api.apiURL('/view?' + params);
    }
    edit(fn, render = true) { this.controller.edit(fn, render); }
    syncSummaries() {
        this.sizes?.sync(); this.redraw?.();
        this.title.textContent = this.config.name;
        this.sizeLabel.textContent = this.dimensions().join(' × ');
        if (this.dirty) this.status.textContent = 'Unsaved changes';
    }
    open(title) {
        if (title === 'Character') title = this.editor.characterTab ?? 'Identity';
        this.current = null;
        this.compare = this.review = false;
        this.drawing = title === 'Scene' && this.config.scene_mode === 'masked';
        this.showReference = ['Identity','Wardrobe','Proportions','Views'].includes(title)
            || title === 'Scene' && this.config.scene_mode !== 'prompt' && !!this.config.sources.scene;
        this.edit(({editor}) => {
            editor.focus = title; editor.closed = false;
            if (['Identity','Wardrobe','Proportions','Views'].includes(title)) editor.characterTab = title;
        });
    }
    inspect(file, draw = false) {
        this.current = file; this.drawing = draw;
        this.showReference = true; this.compare = false;
        this.render();
    }
    inspectButton(role, label = 'Preview ' + role) {
        const file = this.reference('candidates', role) ?? this.reference('approved', role) ?? this.config.sources[role];
        const control = button(label, 'Inspect the ' + role + ' in the preview.', () => this.inspect(file), 'Preview ' + role);
        control.disabled = !file;
        return control;
    }
    back() {
        this.review = this.compare = this.drawing = this.showReference = false;
        this.render();
    }
    clearJob(message) {
        this.pending?.live?.clear();
        this.pending = null; this.progress = null; this.busy = false;
        this.message = message;
        if (!this.controller.disposed) this.render();
    }
    listen() {
        if (this.events && !this.events.signal.aborted) return;
        this.events = new AbortController();
        const signal = this.events.signal;
        enableCanvasPan(this, signal, panArea);
        this.unregister = onLanguageRegistryChanged(() => this.render());
        const finish = (job, output, stopped = '') => {
            if (output.runs) {
                this.runs = output.runs;
                this.selectedRun = this.runs.find(r => r.run === this.config.run) ?? this.runs[0];
                this.revision = 0;
                this.open('Project');
                this.clearJob(output.runs.length ? 'Select a saved run and revision.' : 'No saved character projects found.');
                return;
            }
            if (this.controller.value() !== job.before) {
                this.clearJob('Kept your edits. The queued result is available in Load Run.');
                return;
            }
            const c = output.state;
            if (job.action === 'load' && job.target === 'face_history') {
                if (c.revision !== this.config.revision) {
                    this.clearJob('A newer revision is available. Open the latest version in Load Run.');
                    return;
                }
                const dirty = this.dirty;
                this.edit(() => { this.config.face_history = c.face_history; }, false);
                if (!dirty) this.saved = this.controller.value();
                this.clearJob(countText(c.face_history.length, 'approved face') + ' · Revision ' + c.revision);
                return;
            }
            this.runs = null; this.current = null; this.compare = this.review = false;
            if (job.action === 'load') this.brush = c.mask_mode === 'paint' ? 'paint' : 'rectangle';
            this.drawing = false;
            this.edit(state => {
                if (state.config.size.sizing.mode !== c.size.sizing.mode && c.size.sizing.mode === 'fixed') {
                    state.sizingDrafts()[state.config.size.sizing.mode] = structuredClone(state.config.size);
                }
                const previousShots = state.config.shots;
                state.config = c;
                const {editor} = state;
                const focus = {new:'Identity', plan:'Poses', attach:'Poses', guides:'Proportions', front:'Views', rear:'Views',
                    detect:'Identity', crop:'Identity', restore:'Identity', portrait:'Identity', use_face:'Identity',
                    extract:'Wardrobe', generate:'Generation', render:'Generation', retake:'Generation'};
                const role = {face:'Identity', outfit:'Wardrobe', front:'Views', rear:'Views', scene:'Scene', mask:'Scene', poses:'Poses'};
                const title = job.action === 'import' ? role[job.target] : focus[job.action];
                if (title) editor.focus = title;
                if (['Identity','Wardrobe','Proportions','Views'].includes(this.focus)) editor.characterTab = this.focus;
                this.showReference = !['Project','Generation','Poses'].includes(this.focus);
                if (['plan', 'new', 'load'].includes(job.action)) {
                    editor.shot = c.shots[0]?.id;
                    delete editor.completion;
                    editor.plan = job.action === 'plan';
                    editor.seeds = job.action === 'plan' && editor.seeds?.base ? {base:editor.seeds.base} : {};
                }
                if (Object.keys(job.used).length) Object.assign(editor.seeds ??= {}, job.used);
                if (['generate','render','retake'].includes(job.action)) {
                    editor.plan = false;
                    // A resumed take can have a lower number than the latest regeneration.
                    const first = c.shots.find((row, i) => row.takes.length > previousShots[i].takes.length);
                    if (first) { editor.shot = first.id; editor.completion = first.takes.at(-1).revision; }
                }
            }, false);
            if (job.action === 'size') {
                this.clearJob('Input size · ' + this.dimensions().join(' × ') + (this.dirty ? ' · Unsaved changes' : ''));
                return;
            }
            if (['rear', 'front'].includes(job.action)) this.current = c.candidates[job.action];
            else if (['approve', 'original', 'import', 'fit', 'unfit', 'match', 'unmatch'].includes(job.action)) {
                this.current = c.candidates[job.target] ?? c.prepared['base_' + job.target];
            }
            else if (job.action === 'attach') {
                this.current = this.shot?.reference; this.showReference = true;
            }
            if (['detect', 'crop', 'restore', 'portrait'].includes(job.action) || job.action === 'original' && job.target === 'face') {
                const file = c.candidates.face;
                const status = file.startsWith('rvtools-studio/head/') ? 'Head isolated'
                    : !file.startsWith('rvtools-studio/') ? 'Original face'
                    : c.remove_background ? 'No head mask · Check the crop for clothing' : 'Background removal off';
                this.clearJob(status + ' · Approve face to keep it · Revision ' + c.revision);
                return;
            }
            this.saved = this.controller.value();
            if (stopped) {
                this.clearJob(stopped + ' · Revision ' + c.revision + (Object.keys(c.pending_take ?? {}).length
                    ? ' · Resume unfinished to continue' : ''));
                return;
            }
            const opened = job.revision ? 'Opened revision ' + job.revision + ' · Latest ' + c.revision : 'Opened · Revision ' + c.revision;
            this.clearJob(job.action === 'load' ? opened : 'Saved · Revision ' + c.revision);
        };
        api.addEventListener('executed', ({detail}) => {
            const output = detail.output?.rvtools_studio?.[0], job = this.pending;
            if (!job || output?.token !== job.token || (job.promptId && job.promptId !== detail.prompt_id)) return;
            if (String(detail.display_node ?? detail.node) === job.id) finish(job, output);
        }, { signal });
        api.addEventListener('rvtools.studio.checkpoint', ({detail}) => {
            const job = this.pending;
            if (!job || detail.token !== job.token || (job.promptId && job.promptId !== detail.prompt_id)) return;
            if (detail.state?.run !== this.config.run || detail.state.revision <= this.config.revision) return;
            job.promptId = detail.prompt_id;
            job.checkpoint = detail.state;
        }, { signal });
        const report = message => { this.status.textContent = this.message = message; };
        const saved = ({index, total}) => index + ' / ' + total + ' shots saved';
        const onSample = (type, handle) => api.addEventListener(type, async ({detail}) => {
            const job = this.pending;
            if (!job?.previewMethod) return;
            if (!job.promptId) await job.submission.catch(() => {});
            if (job !== this.pending || !job.promptId || job.promptId !== (detail.prompt_id ?? detail.jobId)) return;
            // Studio expands a worker to resolve the model link. Frames carry its display
            // ID, while progress and loop events carry the worker's execution ID.
            if (type === 'b_preview_with_metadata') {
                if (String(detail.displayNodeId ?? detail.nodeId) !== job.id) return;
            } else {
                const node = String(detail.node ?? detail.node_id);
                if (node !== job.id && !node.startsWith(job.id + '.')) return;
            }
            handle(job, detail);
        }, {signal});
        onSample('b_preview_with_metadata', (job, detail) => {
            if (job.previewMethod === 'none' || !detail.blob) return;
            if (!job.live) {
                job.live = new SamplerPreview();
                job.live.mount(this.shell);
            }
            if (!job.live.url && this.progress?.status !== 'stopping') {
                report(this.progress ? saved(this.progress) : 'Sampling…');
            }
            job.live.frame(detail.blob, this.progress);
        });
        onSample('progress', (job, detail) => {
            if (!(detail.max > 0)) return;
            // ComfyUI sends the frame before the matching step. VAE progress uses
            // the same worker both before sampling and during the final decode.
            if (job.live?.url) job.live.step(detail);
            else if (!this.progress || this.progress.status === 'running') {
                report('Progress ' + detail.value + ' / ' + detail.max +
                    (job.previewMethod === 'none' ? ' · Previews off' : ''));
            }
        });
        onSample('rvtools.loop', (job, detail) => {
            if (detail.status === 'running') job.live?.clear();
            this.progress = detail.status === 'stopping' ? {...this.progress, ...detail} : detail;
            report(detail.status === 'stopping' ? 'Stopping after this shot…' : saved(detail));
            this.stop.disabled = detail.status !== 'running';
        });
        for (const type of ['execution_error', 'execution_interrupted']) api.addEventListener(type, async ({detail}) => {
            const job = this.pending;
            if (!job || !detail.prompt_id) return;
            // A fast interruption can reach the socket before queuePrompt returns its ID.
            if (!job.promptId) await job.submission.catch(() => {});
            if (job !== this.pending || job.promptId !== detail.prompt_id) return;
            const message = detail.exception_message || 'Render stopped';
            if (job.checkpoint) finish(job, {state:job.checkpoint}, message);
            else this.clearJob(message + (this.progress ? ' · Open the latest revision in Load Run to recover saved shots.' : ''));
        }, { signal });
    }
    async run(action, options = {}) {
        if (this.busy) return;
        if (['front', 'rear', 'generate', 'render', 'retake'].includes(action) && this.config.mode === 'description' && !this.config.body_description?.trim()) {
            this.open('Proportions');
            this.status.textContent = 'Enter a body description or choose Simple.';
            this.root.querySelector('[aria-label="Body description"]')?.focus();
            return;
        }
        if ((action === 'load' && options.target !== 'face_history' && this.dirty || action === 'new' && this.config.run)
            && !confirm('Replace the current edit? Existing revisions remain available in Load Run.')) return;
        if (action === 'plan' && this.config.shots.length && !confirm('Rebuild directions and clear gallery picks? Previous takes stay available by shot position.')) return;
        this.busy = true; this.message = 'Queuing ' + action + '…'; this.render();
        try { await this.submit({action, ...options}); }
        catch (error) { this.clearJob(error.message); }
    }
    action(label, action, tip, target = '') {
        return button(label, tip, () => this.run(action, {target}));
    }
    async upload(files, target) {
        if (this.busy || !files.length) return;
        if (files.length > (target === 'poses' ? 100 - (this.config.sources.poses?.length ?? 0) : 1)) {
            this.status.textContent = 'Choose one source or up to 100 pose pictures.'; return;
        }
        try {
            const uploads = [], signal = this.events.signal;
            const role = target === 'shot' ? this.shot.id : target;
            this.busy = true;
            this.render();
            for (const file of files) {
                this.status.textContent = 'Importing ' + file.name;
                const body = new FormData(); body.append('images', file, file.name);
                const response = await api.fetchApi('/rvtools/load_image/upload', { method:'POST', body, signal });
                const data = await response.json();
                if (!response.ok || !data.files?.[0]) throw Error(data.error ?? data.errors?.[0] ?? 'Upload failed.');
                uploads.push(data.files[0]);
            }
            if (!signal.aborted) {
                this.busy = false;
                await this.run(target === 'shot' ? 'attach' : 'import', {target:role, uploads});
            }
        } catch (error) { if (error.name !== 'AbortError') this.clearJob(error.message); }
    }
    drop(node, role) {
        node.ondragover = event => { event.stopPropagation(); event.preventDefault(); };
        node.ondrop = event => {
            event.stopPropagation(); event.preventDefault(); this.upload([...event.dataTransfer.files], role);
        };
    }
    source(role) {
        const c = this.config, area = box('cs-source');

        const input = el('input'); input.type = 'file'; input.accept = 'image/*'; input.hidden = true;
        input.multiple = role === 'poses'; input.onchange = () => this.upload([...input.files], role);
        const file = role === 'poses' ? null : ['front','rear'].includes(role)
            ? this.reference('candidates',role) ?? this.reference('approved',role) ?? c.sources[role]
            : c.sources[role] ?? c.candidates[role];
        const title = (file ? 'Replace ' : 'Add ') + role;
        input.setAttribute('aria-label',title + ' file');
        const choose = button('', 'Drop files here or choose images to import.', () => input.click(),title);
        choose.className = 'upload';
        choose.append(file ? image(this.url(file,true)) : text('+'), text(file ? 'Replace' : title));
        area.append(box('drop',choose,input));
        const node = this.controller.node;
        const source = node.graph && node.getInputNode(0);
        if (source && (source.type !== 'Character Studio Inputs [RvTools]' || panelConnected(node, role))) {
            area.append(this.action('Use input', 'import', 'Replace this source with the connected ' + role + ' input.', role));
        }
        if (c.sources[role] && ['face','outfit','front','rear'].includes(role) && c.sources[role] !== this.reference('candidates', role)) {
            const tip = role === 'face' ? 'Reset the crop and review the original face. The previous approval stays in effect.'
                : 'Return to the source file for review. The previous approval stays in effect.';
            area.append(this.action('Original', 'original', tip, role));
        }
        this.drop(area, role);
        return area;
    }
    text(obj, key, title, tip, rows = 0, onChange) {
        const control = el(rows ? 'textarea' : 'input'); control.value = obj[key] ?? '';
        if (rows) {
            control.rows = rows;
            this.textSizes.attach(control, key);
        }
        if (key === 'name') control.maxLength = 200;
        control.oninput = () => this.edit(() => {
            if (onChange && obj[key]?.trim() !== control.value.trim()) onChange();
            obj[key] = control.value;
        }, false);
        return field(title, control, tip);
    }
    number(obj, key, title, min, max, step = 1, tip = '') {
        const input = el('input');
        Object.assign(input, {type:'number', min, max, step, value: obj[key]});
        input.oninput = () => {
            if (input.value && input.validity.valid) this.edit(() => { obj[key] = input.valueAsNumber; }, false);
        };
        input.onchange = () => { input.value = obj[key]; };
        return field(title, input, tip || 'Set ' + title.toLowerCase() + ' between ' + min + ' and ' + max + '.');
    }
    choice(obj, key, title, options, tip, after) {
        const select = el('select');
        for (const entry of options) {
            const [value, label] = Array.isArray(entry) ? entry : [entry, labels[entry] ?? capitalize(entry)];
            select.add(new Option(label, value));
        }
        // Optional filters display the first choice until the user sets a value.
        const current = String(obj[key] ?? select.value);
        if (![...select.options].some(o => o.value === current)) select.add(new Option(current + ' (unavailable)', current));
        select.value = current;
        select.onchange = () => this.edit(() => {
            obj[key] = select.value; after?.(select.value);
        });
        return field(title, select, tip);
    }
    toggle(obj, key, title, tip, fallback = false) {
        const active = obj[key] ?? fallback;
        const b = button(title, tip, () => this.edit(() => { obj[key] = !active; }));
        b.setAttribute('aria-pressed', !!active); return b;
    }
    resolution(body) {
        const node = this.controller.node, source = node.graph && node.getInputNode(0);
        const connected = ['width', 'height'].filter(key => panelConnected(node, key));
        if (source && (connected.length || panelConnected(node, 'folder_pipe') || source.type !== 'Character Studio Inputs [RvTools]')) {
            body.append(line(this.action('Use input', 'size', 'Read connected dimensions without creating or saving a project. Direct width and height take priority over Smart Folder.'),
                note(connected.length ? 'Connected ' + connected.join(' and ') + ' override local settings when Studio runs.'
                    : 'Copy the current Smart Folder dimensions once.')));
        }
        this.sizes = new SizeControls(this.controller, body);
        body.append(note('Connect width and height on Studio Inputs to share a size without Smart Folder. Changing size requires new full-body views and takes.'));
    }
    approval(role) {
        const ready = this.reference('candidates', role), approved = ready && ready === this.reference('approved', role);
        const b = this.action(approved ? '✓ Approved ' + role : 'Approve ' + role, 'approve', 'Use this candidate for subsequent generation.', role);
        b.disabled = !ready || !!approved;
        b.setAttribute('aria-pressed', !!approved);
        return b;
    }
    coordinates(key) {
        return box('coords', ...['Left', 'Top', 'Right', 'Bottom'].map((name, i) => this.number(this.config[key], i, name, 0, 1, 'any')));
    }
    proportions(body) {
        const c = this.config;
        body.append(this.choice(c, 'mode', 'Preparation', this.spec.choices.mode,
            'Simple uses face and outfit. Manual description can also generate both views from text. Proportions uses silhouette guides.', () => {
                this.current = null; this.compare = false;
            }));
        if (c.mode === 'simple') {
            body.append(note('Proceed to Scene and Poses with the approved face and outfit.'));
            return;
        }
        if (c.mode === 'description') {
            const field = this.text(c, 'body_description', 'Body description',
                'Describe the adult character’s build for the front, rear and every pose. Editing the description clears dependent views.', 4,
                () => this.clearViews());
            field.querySelector('textarea').placeholder = 'Slender build, large bust, narrow waist, wide hips';
            body.append(field, note('Open Views to generate front and rear views from this text. Until both are approved, shots use the face and outfit directly.'));
            return;
        }
        const guides = box('row');
        for (const role of ['front','rear']) {
            const file = c.prepared[role];
            if (!file) continue;
            const label = capitalize(role) + ' guide';
            const view = action('', () => this.inspect(file), 'guide', label);
            view.append(image(this.url(file,true)), text(label));
            guides.append(view);
        }
        if (guides.childElementCount) body.append(guides);
        const grid = box('rv-panel-grid block traits');
        for (const [key, choices] of Object.entries(this.spec.traits)) {
            const tip = key === 'body_height'
                ? 'Choose Short for shorter legs, Medium for balanced proportions or Tall for longer legs. Unspecified keeps the original guide. Changing height clears front and rear approvals.'
                : 'Adjust the shared body settings. Changes clear dependent front and rear approvals.';
            grid.append(this.choice(c.traits, key, capitalize(key), choices, tip, () => {
                this.clearViews();
                this.current = null; this.compare = false;
                delete c.prepared.front; delete c.prepared.rear;
                delete c.prepared.guide_key;
            }));
        }
        body.append(grid, this.action('Preview guides', 'guides', 'Draw both views at the effective output size without loading the model.'),
            this.toggle(c, 'edit_silhouette', 'Edit silhouette',
                'Start the front from the guide outline. The rear uses its guide as a reference with the outfit and approved front.', true),
            note(c.edit_silhouette === false ? 'Both guides are references. Sampling starts on an empty canvas.'
                : 'The front starts from the guide outline with denoise capped at 0.95. If gray surfaces remain, turn this off.'));
        if (c.edit_silhouette !== false && ['huge', 'very huge'].includes(c.traits.breast_size)) {
            body.append(note('For this setting, the rear uses the head and shoulders of the approved front to avoid copying the chest onto the back. Poses still use the full front.'));
        }
    }
    language(role) {
        const setup = this.config.language[role];
        const group = box('stack language'), controls = box('stack');
        const title = 'Smart LM · ' + ({poses:'Direct Chat', series:'Photo Series', scene:'Scene description'})[role];
        group.append(el(role === 'poses' ? 'h3' : 'strong', '', title), controls,
            line(this.number(setup, 'context_size', 'Context size', 512, 1048576), this.number(setup, 'max_tokens', 'Max tokens', 1, 131072)));
        const refresh = async () => {
            const models = (await fetchModelList()).filter(m => m.has_vision && m.family !== 'Florence' && !['wd14','yolo'].includes(m.backend));
            if (!group.isConnected) return;
            controls.append(this.choice(setup, 'model', 'Vision model', [['', 'Choose model…'], ...models.map(m => [m.display_name, m.display_name])],
                'Use a vision-capable Smart LM model for this operation.', () => { delete setup.quantization; }));
            const entry = setup.model && models.some(m => m.display_name === setup.model) ? await fetchModelEntry(setup.model) : null;
            if (!group.isConnected) return;
            if (entry?.quantizations?.length) {
                const values = entry.quantizations;
                controls.append(this.choice(setup, 'quantization', 'Quantization', [['', 'Model default'], ...values],
                    'Select the model file variant.', q => { if (!q) delete setup.quantization; }));
            }
            if (role === 'scene') {
                const tasks = await fetchModelTasks('loader', entry, true);
                if (!group.isConnected) return;
                controls.append(this.choice(setup, 'task', 'Task', tasks.filter(t => t.output === 'text' && t.input.images !== 'none')
                    .map(t => [t.id, t.name]), 'Use Direct Chat for environment-only instructions or choose a compatible image task.'));
            }
        };
        refresh().catch(error => { controls.append(note(error.message)); });
        return group;
    }
    placement(body) {
        const c = this.config;
        body.append(line(this.number(c.framing, 0, 'Frame X', 0, 1, .01), this.number(c.framing, 1, 'Frame Y', 0, 1, .01),
            this.number(c.framing, 2, 'Zoom', 1, 8, .01)),
        this.choice(c, 'mask_mode', 'Placement mask', this.spec.choices.mask_mode,
            'White means replace. Connected masks use the same framing as the original scene.', mode => {
                this.brush = mode === 'paint' ? 'paint' : 'rectangle'; this.drawing = true;
            }));
        if (['combined','connected'].includes(c.mask_mode)) body.append(this.source('mask'));
        if (['rectangle','combined'].includes(c.mask_mode)) body.append(this.coordinates('rect'));
        if (['combined','paint'].includes(c.mask_mode)) {
            const tools = c.mask_mode === 'combined' ? ['rectangle','paint','erase'] : ['paint','erase'];
            body.append(line(this.choice(this, 'brush', 'Tool', tools, 'Drag on the scene to draw.', () => { this.drawing = true; }),
                this.number(this, 'strokeSize', 'Brush size', .001, 1, .001),
                button('Undo stroke', 'Remove the last stroke.', () => this.edit(() => { c.strokes.pop(); this.drawing = true; })),
                button('Clear', 'Remove all painted strokes.', () => this.edit(() => { c.strokes = []; this.drawing = true; }))));
        }
        if (c.mask_mode !== 'connected') body.append(this.number(c, 'feather', 'Feather (px)', 0, 512));
        body.append(this.action('Preview placement', 'placement', 'Prepare the exact scene crop and final mask. Select their thumbnails to inspect.'));
    }
    actions(selected, picks) {
        const footer = box('bottom row cs-actions');
        footer.setAttribute('role','group');
        footer.setAttribute('aria-label','Studio actions');
        const start = this.action('Generate selected', 'generate', 'Start a new numbered take for every checked shot. Change shot seeds for variation.');
        const resume = this.action('Resume unfinished', 'render', 'Continue an interrupted take or render missing and changed shots.');
        start.className = 'primary';
        start.disabled = resume.disabled = this.busy || !selected;
        this.stop = button('Stop after shot', 'Commit the current shot and leave the rest for Resume.', async () => {
            if (!this.progress) return;
            const {token, prompt_id} = this.progress;
            try {
                const response = await api.fetchApi('/rvtools/loop/stop', {method:'POST', headers:{'Content-Type':'application/json'},
                    body:JSON.stringify({token, prompt_id})});
                if (this.progress?.token === token) this.status.textContent = response.ok ? 'Stopping after this shot…' : 'The render is no longer active.';
            } catch (error) { this.status.textContent = error.message; }
        });
        this.stop.disabled = this.progress?.status !== 'running';
        const send = button('Queue picks', 'Send the selected gallery takes through the active downstream workflow.', async () => {
            try { await app.queuePrompt(0, 1); } catch (error) { this.status.textContent = error.message; }
        });
        send.disabled = this.busy || !picks;
        send.className = 'primary green';
        if (this.review) footer.append(action('← Back to gallery', () => this.back()), this.status,
            text(countText(picks,'pick'), 'muted'),send);
        else {
            const review = action('Review output · ' + picks, () => {
                this.review = true; this.render();
            });
            review.disabled = send.disabled;
            footer.append(start, resume, this.stop, text(selected + ' selected','muted selection'), this.status, review, send);
        }
        return footer;
    }
    render() {
        this.textSizes.disconnect();
        this.sizes?.dispose(); this.sizes = null; this.redraw = null;
        renderStudio(this);
        this.pending?.live?.mount(this.shell);
        this.listen();
    }
    restore() {
        this.saved = this.controller.value();
        this.brush = this.config.mask_mode === 'paint' ? 'paint' : 'rectangle';
        this.message = this.config.run ? 'Revision ' + this.config.revision : 'Choose a project or import references to begin.';
        this.status.textContent = this.message;
    }
    dispose() {
        this.pending?.live?.clear();
        this.textSizes.disconnect();
        collapse(this, true);
        this.current = this.runs = null;
        this.review = this.compare = this.showReference = this.drawing = false;
        this.events?.abort(); this.unregister?.(); this.sizes?.dispose(); this.pending = null;
        this.progress = null; this.busy = false; this.redraw = null;
    }
}
