/** Jade/Director layout inspired by DaSiWa; DOM controls own their visibility. */
import { uuid } from '../shared/uuid.js';
import { app, api } from '../comfy/index.js';
import { LoRAEditor } from './lora.js';
import { GenerationStopControl } from './generation-stop.js';
import { element, button, SearchMenu, groupedModelOptions } from '../panels/panel-controls.js';
import { TextFieldSizes } from '../panels/panel-text-layout.js';
import { seedControls } from '../panels/panel-seed-controls.js';
import { fetchModelEntry, fetchModelList, fetchDetectionModelList, expireMetadataCache } from './metadata.js';
import { TaskLibrary, taskRequest } from './task-library.js';
import { onLanguageRegistryChanged } from './registry-events.js';

const LABELS = { lora_enabled: 'LoRA', magic_ratio: 'Text-only aspect ratio', image_stride: 'Every Nth frame', image_handling: 'Image handling', max_image_side: 'Longest side', memory_cleanup: 'Cleanup', cleanup: 'Cleanup', keep_model_loaded: 'Keep loaded', multi_task_mode: 'Multi-task', enable_thinking: 'Thinking', result_format: 'Result format', use_advanced: 'Sampling', enable_preview_boxes: 'Preview boxes', get_mask_from_image: 'From image', combine_masks: 'Combine', invert: 'Invert', user_prompt: 'Prompt', user_input: 'Prompt / classes', model_name: 'Model', song_json: 'Song JSON', nms_iou_threshold: 'NMS IoU', detection_filter: 'Max area ratio', replace_underscore: 'Remove underscores', char_threshold: 'Character threshold' };
Object.assign(LABELS, { sam2_enabled: 'SAM', sam_family: 'SAM version', sam2_model: 'SAM2 checkpoint',
    sam3_model: 'SAM3 checkpoint', sam2_guidance: 'Mask guidance',
    selection: 'Keep', take_start: 'First region', take_count: 'Region count', refine_edges: 'Edges', detail_method: 'Edge method',
    max_megapixels: 'Matting megapixels', mask_grow: 'Grow / shrink', combined: 'Combined region', bbox_fill: 'Fill bounding box', contour_fill: 'Fill contours' });
const clean = values => (values ?? []).map(value => typeof value === 'string' ? value : value.display_name).filter(value => value && !value.startsWith('__SEP__') && !value.startsWith('─'));
Object.assign(LABELS, { media_mode: 'Media mode', grid_frames: 'Frames per grid', grid_side: 'Grid longest side', grid_tile_side: 'Tile longest side', video_sample_fps: 'Sample FPS', video_cut_threshold: 'Cut threshold (0 = off)' });
const modeLabel = (key, value) => key === 'media_mode' ? value : LABELS[key];

export class PanelForm {
    constructor(controller) {
        this.controller = controller; this.menu = new SearchMenu(); this.textSizes = new TextFieldSizes(controller);
        this.sequence = 0; this.taskLibrary = new TaskLibrary(this);
        if (this.spec.kind === 'loader') this.stopControl = new GenerationStopControl(controller);
        if (this.spec.fields.lora_enabled) this.lora = new LoRAEditor(this);
        this.unsubscribe = onLanguageRegistryChanged(() => this.refresh(false));
        // One coalesced metadata request per selected model, no graph polling.
        queueMicrotask(() => this.refresh(false));
    }
    get state() { return this.controller.state; }
    get params() { return this.state.config.parameters; }
    get spec() { return this.state.spec; }
    get modelKey() { return this.spec.kind === 'loader' ? 'model' : this.spec.kind === 'detection' ? 'model_name' : null; }
    connected(key) {
        if (key === 'seed_input' && this.spec.kind === 'loader') key = 'pipe_opt';
        if (key === 'seed_input' && this.spec.pipe_only) key = 'pipe';
        return this.controller.node.inputs?.some(input => input.name === key && input.link != null);
    }
    edit(fn, render = true) { this.controller.edit(fn, render); }
    async refresh(userDriven = false) {
        if (!this.modelKey || this.controller.disposed || this.controller.invalid) return;
        const model = this.params[this.modelKey], sequence = ++this.sequence;
        // Local encoders travel by filename in shared workflows. Only request
        // metadata and tasks for files that this installation can resolve.
        const missing = /^(ComfyUI|GGUF): /.test(model) && !clean(await fetchModelList()).includes(model);
        if (sequence !== this.sequence || this.controller.disposed) return;
        const entry = missing ? null : await fetchModelEntry(model);
        let catalog;
        if (!missing) {
            try { catalog = await taskRequest(`?kind=${this.spec.kind}&model=${encodeURIComponent(model)}`); }
            catch (error) { if (sequence === this.sequence) this.status = error.message; }
        }
        const tasks = catalog?.tasks.filter(task => !task.issue).map(task => task.name) ?? [];
        if (sequence !== this.sequence || this.controller.disposed || this.controller.invalid || this.params[this.modelKey] !== model) return;
        this.missingEncoder = missing;
        this.entry = entry; this.model = model; this.tasks = clean(tasks); this.catalog = catalog;
        // Only a deliberate model change chooses defaults; opening a workflow
        // never changes a saved selection, including unavailable registry entries.
        if (userDriven) this.edit(state => {
            const p = state.config.parameters;
            if (entry?.quantizations?.length && !entry.quantizations.includes(p.quantization)) p.quantization = entry.quantizations[0];
        });
        else this.render();
    }
    render() {
        const { root } = this.controller;
        const focused = root.contains(document.activeElement) ? document.activeElement.dataset.field : null;
        this.menu.close(); this.textSizes.disconnect();
        const content = element('div', 'rv-panel-content'), kind = this.spec.kind;
        if (this.spec.pipe_only && !this.connected('pipe')) content.append(element('div', 'rv-panel-note',
            'Connect Smart Detection Prompt Pipe with an image. Use IO Smart Detection to access the results.'));
        if (kind === 'detection' && this.connected('pipe_opt')) content.append(element('div', 'rv-panel-note',
            'Connected settings and query text override matching values below. Missing settings use these local values. Use Smart Detection Prompt Pipe to connect external query text.'));
        const entry = this.model === this.params[this.modelKey] ? this.entry : null;
        const backend = entry?.backend, family = entry?.family, wd = backend === 'wd14', yolo = backend === 'yolo', florence = family === 'Florence';
        const sourceTask = kind === 'loader' && this.taskLibrary.find(this.taskLibrary.selected[0]);
        const magic = sourceTask?.handler === 'magic_prompt' && !sourceTask.raw_output;
        const showMedia = wd || (!magic && entry?.has_vision !== false && sourceTask?.input?.images !== 'none');
        const canPatch = this.lora && !florence && ['comfyui', 'transformers'].includes(backend);
        if (canPatch && this.params.lora_enabled) this.lora.bind();
        else this.lora?.dispose();
        const supportsThinkingControl = !florence && (['comfyui', 'ollama', 'transformers', 'vllm', 'vllm_native', 'sglang', 'llamacpp'].includes(backend)
            || (backend === 'gguf' && entry.supports_thinking === true));
        if (kind === 'loader') this.bar(content, ['memory_cleanup', 'keep_model_loaded', ...(canPatch ? ['lora_enabled'] : []), ...(!wd ? ['use_advanced', ...(supportsThinkingControl && this.spec.fields.enable_thinking ? ['enable_thinking'] : [])] : []), ...(this.spec.fields.media_mode && showMedia && !wd && !florence ? ['media_mode'] : [])], true);
        else if (kind === 'detection') this.bar(content, ['cleanup', 'keep_model_loaded', 'enable_preview_boxes', 'sam2_enabled', 'refine_edges'], true);
        if (this.modelKey) {
            this.section(content, 'model', 'Model', [], body => {
                this.field(body, this.modelKey);
                if (['gguf', 'llamacpp'].includes(backend) && entry.origin !== 'text_encoders') this.field(body, 'quantization', entry.quantizations);
                this.modelActions(body);
            });
            if (this.missingEncoder && this.model === this.params[this.modelKey]) {
                content.append(element('div', 'rv-panel-note',
                    'Saved encoder unavailable. Choose a model or add the file to models/text_encoders and refresh.'));
            }
        }
        if (canPatch && this.params.lora_enabled) this.section(content, 'lora', 'LoRA', [], body => this.lora.render(body));
        else if (this.lora && this.params.lora_enabled && entry && !canPatch)
            content.append(element('div', 'rv-panel-note', 'LoRA is unavailable on this backend. Saved rows are inactive.'));
        if (this.modelKey && !wd && !yolo) this.taskLibrary.render(content);
        if (magic) {
            const tools = element('div', 'rv-panel-tools');
            tools.append(button('Use Magic Prompt settings', 'Apply recommended sampling and token settings', () =>
                this.edit(state => Object.assign(state.config.parameters, {
                    use_advanced: true, do_sample: true, temperature: 0.7, top_k: 20, top_p: 0.8, min_p: 0,
                    repetition_penalty: 1, num_beams: 1, max_tokens: 8192, enable_thinking: false, stop_sequences: '',
                    context_size: Math.max(this.params.context_size, 12288),
                }))));
            content.append(tools, element('div', 'rv-panel-note',
                'Use Image for the scene and Face Image for identity. Each scene gets its own caption. Text alone runs two passes.'));
            this.field(content, 'magic_ratio');
        }
        if (kind === 'loader') {
            if (showMedia) {
                const grid = this.params.media_mode === 'Grid' && !wd && !florence;
                const native = this.params.media_mode === 'Native Video';
                if (native && entry && !this.catalog?.native_video) content.append(element('div', 'rv-panel-error',
                    'Native Video requires Qwen3-VL on ComfyUI or Transformers. Choose a supported model or mode.'));
                this.section(content, 'images', 'Image handling', native ? ['max_image_side', 'frame_count'] : grid
                    ? ['grid_frames', ['grid_side', 'grid_tile_side'], 'image_stride']
                    : ['image_handling', 'max_image_side', 'image_stride'], body => {
                    if (grid) body.append(element('div', 'rv-panel-note', 'Grid analyzes frames together. Supply one scene as images or disk frames; long scenes use overlapping windows. Switching back to Frames restores your Together setting.'));
                });
                if (sourceTask?.input.images !== 'none' && sourceTask?.input.sequence === false
                        && (grid || native || this.params.image_handling === 'frame_sequence')) {
                    content.append(element('div', 'rv-panel-error',
                        `${sourceTask.name} processes individual images. Select Frames and turn Together off.`));
                }
                if (this.taskLibrary.selected[0] === 'builtin.appearance-description' && !sourceTask?.raw_output && !grid && !native)
                    this.field(content, 'transfer_appearance');
                if (!wd && !florence && this.spec.fields.video_sample_fps) this.section(content, 'video', 'Video input', ['video_sample_fps', 'video_cut_threshold'], body => {
                    body.append(element('div', 'rv-panel-note', 'Video supplies movement. Image can supply a separate appearance. Native Video uses timed pairs at 512 px and 4 FPS by default. Frame Source keeps the planner’s samples. Audio is ignored.'));
                });
            }
            if (wd) this.section(content, 'tagging', 'Tagging', ['threshold', 'char_threshold', 'replace_underscore']);
            else {
                this.section(content, 'prompt', 'Prompt', [], body => { this.taskLibrary.prompt(body); this.field(body, 'user_prompt'); });
                this.section(content, 'generation', 'Generation', [['context_size', 'max_tokens']]);
                if (this.params.use_advanced) this.sampling(content, florence, backend, entry?.has_vision === false);
            }
            this.section(content, 'hardware', 'Hardware', ['device', ...(backend === 'transformers' ? ['attention_mode', ...(entry?.has_vision === false ? [] : ['use_torch_compile'])] : [])]);
        } else if (kind === 'detection') {
            const p = this.params, ordered = p.selection === 'Ordered';
            this.section(content, 'detection', 'Detection', ['user_input', ['confidence', 'nms_iou_threshold'],
                p.selection === 'Index' ? ['detection_filter', 'select_index'] : 'detection_filter'], body => { if (!yolo) this.taskLibrary.prompt(body); });
            this.section(content, 'selection', 'Region selection', ['selection',
                ...(ordered ? [['sort_by', 'descending'], ['take_start', 'take_count']] : [])], body => {
                if (p.selection === 'Index') body.append(element('div', 'rv-panel-note', 'Uses Select index in Detection. Set it to -1 to keep every region.'));
            });
            if (p.sam2_enabled) {
                const sam3 = p.sam_family === 'SAM3', checkpoint = sam3 ? 'sam3_model' : 'sam2_model';
                this.section(content, 'segmentation', 'SAM segmentation', ['sam_family', checkpoint, 'sam2_guidance'], body => {
                    const missing = !this.spec.fields[checkpoint].options.includes(p[checkpoint]);
                    const location = sam3 ? 'models/sam3 or models/checkpoints' : 'models/sam2';
                    body.append(element('div', 'rv-panel-note', missing
                        ? `Checkpoint unavailable. Choose a local ${p.sam_family} file from ${location}.`
                        : `${p.sam_family} uses each detected box automatically. Box + center adds a foreground point at its center.`));
                });
            }
            if (p.refine_edges) {
                this.section(content, 'refinement', 'Edge refinement', ['detail_method', ['detail_erode', 'detail_dilate'],
                    ['black_point', 'white_point'], ...(p.detail_method === 'Guided filter' ? [] : ['max_megapixels'])], body => {
                    if (p.detail_method === 'ViTMatte') body.append(element('div', 'rv-panel-note', 'Uses local models/vitmatte. The current mask supplies the trimap.'));
                });
            }
            this.section(content, 'regions', 'Mask processing', [['mask_grow', 'mask_blur'], ['invert_mask', 'combined'],
                'bbox_fill', ...(p.combined || p.bbox_fill ? [] : ['contour_fill'])]);
            this.section(content, 'adjustments', 'Adjustments', [['drop_size', 'crop_factor'], 'dilation', ...(florence ? ['convert_to_bboxes'] : [])]);
            if (!yolo) this.sampling(content, florence, backend, false);
            this.section(content, 'hardware', 'Hardware', ['device', ...(!yolo && backend !== 'comfyui' ? ['use_torch_compile'] : [])]);
        } else if (kind === 'bboxes') {
            this.bar(content, ['get_mask_from_image', 'invert', 'combine_masks']);
            if (this.params.get_mask_from_image) this.section(content, 'detection', 'Image detection', ['detect_color', ['threshold', 'min_area']]);
            this.section(content, 'mask', 'Mask', [['grow', 'blur'], ...(!this.params.combine_masks ? ['indices'] : [])]);
        } else {
            this.field(content, 'song_json');
            content.append(element('div', 'rv-panel-note', 'Connect song_json to override the text. Outputs keep the native song format.'));
        }
        if (this.spec.seed) this.section(content, 'seed', 'Seed', [], body => {
            if (this.state.config.seed.source === 'local' || !this.connected('seed_input')) seedControls(body, this.controller);
            else body.append(element('div', 'rv-panel-note', kind === 'loader' || this.spec.pipe_only ? 'Use the pipe seed when supplied. Otherwise use the local seed.' : 'Using the connected seed.'));
            if (this.state.editor.lastSeed != null) body.append(element('div', 'rv-panel-note', `Last run: ${this.state.editor.lastSeed}`));
        });
        if (this.status) content.append(element('div', 'rv-panel-note', this.status));
        root.replaceChildren(content);
        this.taskLibrary.refreshPicker();
        if (focused) [...root.querySelectorAll('[data-field]')].find(el => el.dataset.field === focused)?.focus({ preventScroll: true });
        this.controller.measure();
    }
    modelActions(parent) {
        const actions = element('div', 'rv-panel-tools');
        const refresh = button('↻', 'Refresh registry lists', () => { expireMetadataCache(); this.refresh(false); });
        const registry = button('Registry…', 'Open model and task registries', () => app.extensionManager.command.execute('RvTools.LM.LMRegistry.Open'));
        const remove = button('Delete…', 'Delete the selected model files', async () => {
            const name = this.params[this.modelKey];
            const localFile = this.entry?.local_only && this.entry.local_path;
            const quantization = ['gguf', 'llamacpp'].includes(this.entry?.backend) && !/\.gguf$/i.test(localFile || '')
                ? this.params.quantization : null;
            const target = quantization ? `variant ${quantization}` : localFile;
            if (!confirm(`Delete local files for ${name}${target ? ' (' + target + ')' : ''}? This cannot be undone.`)) return;
            try {
                const response = await api.fetchApi('/rvtools/llm/model/delete', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ display_name: name, quantization }), timeoutMs: null });
                const data = await response.json(); if (!response.ok || data.error) throw Error(data.error ?? 'Delete failed');
                this.status = data.message ?? 'Model files deleted.'; expireMetadataCache(); await this.refresh(false);
            } catch (error) { this.status = error.message; this.render(); }
        });
        actions.append(registry);
        if (this.model === this.params[this.modelKey] && this.entry && this.entry.can_delete !== false) actions.append(remove);
        actions.append(refresh); parent.append(actions);
        if (this.entry?.origin === 'text_encoders' || this.entry?.backend === 'comfyui') {
            const note = this.entry.backend === 'gguf'
                ? 'Local GGUF from models/text_encoders. llama-cpp-python uses the quantization stored in the file.'
                : 'Local ComfyUI text encoder. File precision and memory management follow ComfyUI. Add files to models/text_encoders, then refresh the model list.';
            parent.append(element('div', 'rv-panel-note', note));
            if (this.entry.projector_note) parent.append(element('div', 'rv-panel-note', this.entry.projector_note));
        }
    }
    sampling(parent, florence, backend, textOnly) {
        const rows = [ ...(!florence ? [['temperature', 'top_p', 'top_k'], 'repetition_penalty'] : []), ...(backend === 'comfyui' ? ['do_sample'] : !textOnly ? [['num_beams', 'do_sample']] : []) ];
        if (this.spec.kind === 'loader' && !florence) {
            if (['comfyui', 'gguf', 'llamacpp', 'ollama', 'vllm', 'sglang'].includes(backend)) rows.push('min_p');
            rows.push('stop_sequences');
            if (['gguf', 'llamacpp', 'ollama'].includes(backend)) rows.push('mirostat', ['mirostat_eta', 'mirostat_tau'], 'repeat_last_n');
        }
        this.section(parent, 'sampling', 'Sampling', rows);
    }
    bar(parent, keys, seed = false) {
        const collapsed = this.state.editor.barCollapsed === true, bar = element('div', 'rv-panel-bar');
        bar.dataset.collapsed = String(collapsed); bar.setAttribute('aria-label', 'Mode');
        const toggle = button('', 'Mode', () => this.edit(state => { state.editor.barCollapsed = !collapsed; }));
        toggle.className = 'rv-panel-disclosure'; toggle.setAttribute('aria-expanded', String(!collapsed));
        toggle.append(element('span', '', `${collapsed ? '▸' : '▾'} Mode:`));
        if (collapsed) {
            const summary = keys.filter(key => key === 'media_mode' || this.params[key])
                .map(key => modeLabel(key, this.params[key]));
            toggle.append(element('span', 'rv-panel-summary', summary.join(' · ') || 'Off'));
        }
        bar.append(toggle);
        if (!collapsed) {
            for (const key of keys) {
                const label = modeLabel(key, this.params[key]);
                const control = button(label, this.spec.fields[key].tip || label, () => this.edit(state => {
                    const p = state.config.parameters;
                    if (key !== 'media_mode') {
                        p[key] = !p[key];
                        if (key === 'lora_enabled' && p[key]) (state.editor.sections ??= {}).lora = true;
                        if (key === 'sam2_enabled' && p[key]) (state.editor.sections ??= {}).segmentation = true;
                        if (key === 'refine_edges' && p[key]) (state.editor.sections ??= {}).refinement = true;
                        return;
                    }
                    const modes = this.catalog?.native_video ? ['Frames', 'Grid', 'Native Video'] : ['Frames', 'Grid'];
                    if (p[key] === 'Native Video' && this.initialVideoFps && p.video_sample_fps === 4) {
                        p.video_sample_fps = this.initialVideoFps;
                        this.initialVideoFps = null;
                    }
                    p[key] = modes[(modes.indexOf(p[key]) + 1) % modes.length];
                    if (p[key] === 'Native Video' && p.video_sample_fps === 2) {
                        this.initialVideoFps = p.video_sample_fps;
                        p.video_sample_fps = 4;
                    }
                }));
                control.dataset.field = key;
                if (key !== 'media_mode') control.setAttribute('aria-pressed', String(this.params[key]));
                else if (!this.catalog?.native_video) control.title += ' Native Video requires Qwen3-VL on ComfyUI or Transformers.';
                bar.append(control);
            }
            if (seed) {
                const local = this.state.config.seed.source === 'local' || !this.connected('seed_input');
                const control = button('Local seed', this.spec.kind === 'loader' || this.spec.pipe_only ? 'Use the local seed even when the prompt pipe supplies a seed.' : 'Use the local seed instead of seed_input', () => this.edit(state => { state.config.seed.source = local ? 'input' : 'local'; }));
                control.dataset.field = 'seed.source'; control.setAttribute('aria-pressed', String(local)); control.disabled = !this.connected('seed_input'); bar.append(control);
            }
        }
        parent.append(bar);
        this.stopControl?.render(bar, parent);
    }
    section(parent, key, label, rows, extra) {
        const open = this.state.sectionOpen(key), section = element('section', 'rv-panel-section'), header = element('div', 'rv-panel-section-header');
        section.setAttribute('aria-label', label);
        const toggle = button('', label, () => this.edit(state => state.toggleSection(key)));
        toggle.className = 'rv-panel-section-toggle'; toggle.dataset.field = `section.${key}`; toggle.setAttribute('aria-expanded', String(open));
        const summary = element('span', 'rv-panel-summary', this.summary(key)); summary.dataset.summary = key;
        toggle.append(element('strong', '', `${open ? '▾' : '▸'} ${label}`), summary);
        const pin = button('⌖', `Keep ${label} open`, () => this.edit(state => {
            (state.editor.pins ??= {})[key] = !state.editor.pins?.[key];
            if (state.editor.pins[key]) (state.editor.sections ??= {})[key] = true;
        }));
        pin.setAttribute('aria-pressed', String(!!this.state.editor.pins?.[key])); header.append(toggle, pin); section.append(header);
        if (open) {
            const body = element('div', 'rv-panel-section-body');
            for (const row of rows) {
                if (Array.isArray(row)) { const grid = element('div', 'rv-panel-grid'); row.forEach(k => this.field(grid, k)); body.append(grid); }
                else this.field(body, row);
            }
            extra?.(body); section.append(body);
        }
        parent.append(section);
    }
    field(parent, key, choices) {
        const spec = this.spec.fields[key]; if (!spec) return;
        const label = LABELS[key] ?? spec.label, value = this.params[key];
        if (spec.type === 'COMBO') {
            let options = choices ?? spec.options;
            if (key === 'task' && this.tasks?.length) options = this.tasks;
            if (/^task_[234]$/.test(key) && this.textTasks?.length) options = ['None', ...this.textTasks];
            const change = next => { this.edit(state => { state.config.parameters[key] = next; }); if (key === this.modelKey) this.refresh(true); };
            options = key === this.modelKey ? this.modelOptions ?? groupedModelOptions(options, this.spec.kind) : clean(options);
            if (key === 'image_handling') {
                const together = value === 'frame_sequence';
                const wrap = element('div', 'rv-panel-field rv-panel-check');
                const tip = 'On: analyze the selected images together. Off: describe each image one by one. Independent of task and Direct Chat.';
                const input = button(`Together: ${together ? 'On' : 'Off'}`,
                    tip,
                    () => change(together ? 'individual_images' : 'frame_sequence'));
                input.className = 'rv-panel-toggle'; input.dataset.field = key;
                input.setAttribute('aria-label', 'Together');
                input.setAttribute('aria-pressed', String(together));
                wrap.append(element('span', '', label), input); parent.append(wrap); return;
            }
            const input = this.menu.field(parent, label, value, options, change); input.dataset.field = key;
            if (key === this.modelKey) input.onclick = async () => {
                if (this.menu.trigger === input) { this.menu.close(true); return; }
                expireMetadataCache();
                const models = await (this.spec.kind === 'loader' ? fetchModelList() : fetchDetectionModelList());
                if (!input.isConnected || this.controller.disposed) return;
                this.modelOptions = groupedModelOptions(models, this.spec.kind);
                if (!this.modelOptions.length) this.modelOptions = groupedModelOptions(spec.options, this.spec.kind);
                this.menu.open(input, label, this.params[key], this.modelOptions, change);
            };
            input.title = `${value}\n${spec.tip}${this.connected(key) ? '\nConnected input overrides this value.' : ''}`; return;
        }
        const mergePrompt = key === 'user_prompt' && this.spec.fields.merge_user_prompt;
        const wrap = element(mergePrompt ? 'div' : 'label', 'rv-panel-field');
        const input = element(spec.multiline ? 'textarea' : 'input'); input.dataset.field = key; input.title = spec.tip;
        if (mergePrompt) {
            const heading = element('div', 'rv-panel-tools rv-panel-prompt-label');
            const textLabel = element('label', '', label);
            input.id = `rv-user-prompt-${uuid()}`; textLabel.htmlFor = input.id;
            const merge = button('Merge', this.spec.fields.merge_user_prompt.tip, () => this.edit(state => {
                state.config.parameters.merge_user_prompt = !state.config.parameters.merge_user_prompt;
            }));
            merge.className = 'rv-panel-toggle'; merge.dataset.field = 'merge_user_prompt';
            merge.setAttribute('aria-label', 'Merge local prompt');
            merge.setAttribute('aria-pressed', String(!!this.params.merge_user_prompt));
            heading.append(textLabel, merge); wrap.append(heading);
        } else wrap.append(element('span', '', `${label}${this.connected(key) ? ' · input' : ''}`));
        if (spec.type === 'BOOLEAN') { input.type = 'checkbox'; input.checked = value; wrap.classList.add('rv-panel-check'); }
        else if (['INT', 'FLOAT'].includes(spec.type)) {
            input.type = 'number'; for (const name of ['min', 'max', 'step']) if (spec[name] != null) input[name] = spec[name]; input.value = value;
            // Keep every integer valid; HTML's min=1 step grid would turn 4096 into 4097.
            if (key === 'max_tokens') input.step = 1;
        } else input.value = value;
        if (spec.multiline) { input.rows = key === 'song_json' ? 8 : 4; this.textSizes.attach(input, key); }
        input.oninput = event => {
            // Native arrows/spinners emit Event; typing and pasting emit InputEvent.
            if (key === 'max_tokens' && event.isTrusted && !('inputType' in event)) {
                const previous = this.params[key], direction = Math.sign(input.valueAsNumber - previous);
                if (Number.isInteger(previous) && direction) input.value = Math.max(spec.min, Math.min(spec.max, previous + direction * spec.step));
            }
            this.edit(state => { state.config.parameters[key] = spec.type === 'BOOLEAN' ? input.checked : input.type === 'number' ? (Number.isFinite(input.valueAsNumber) ? input.valueAsNumber : null) : input.value; }, key === 'combined' || key === 'bbox_fill');
        };
        wrap.append(input); parent.append(wrap);
    }
    summary(key) {
        const p = this.params;
        if (key === 'lora') return this.lora.summary();
        return ({model: p[this.modelKey], tasks: this.taskLibrary.selected.map(id => this.taskLibrary.find(id)?.name ?? id).join(' → '),
            images: p.media_mode === 'Native Video' ? 'Native Video · ' + (p.max_image_side || 512) + 'px' : p.media_mode === 'Grid' ? `Grid · up to ${p.grid_frames} frames · ${p.grid_side}px · Every ${p.image_stride}`
                : `Together: ${p.image_handling === 'frame_sequence' ? 'On' : 'Off'} · ${p.max_image_side ? `${p.max_image_side}px` : 'Auto size'}${p.image_handling === 'frame_sequence' ? ` · Every ${p.image_stride}` : ''}`,
            video: `${p.video_sample_fps} FPS · ${p.video_cut_threshold ? `Cut threshold ${p.video_cut_threshold}` : 'Continuous shot'}`,
            prompt: p.user_prompt ? `${p.user_prompt.length} characters` : '',
            generation: `${p.max_tokens} tokens · ${p.context_size} context`,
            hardware: p.device, sampling: p.do_sample ? `Temperature ${p.temperature}` : 'Greedy',
            tagging: `${p.threshold} · ${p.char_threshold}`, detection: p.task,
            selection: p.selection === 'Ordered' ? `${p.sort_by} · Start ${p.take_start} · Count ${p.take_count}` :
                p.selection === 'All' || p.select_index < 0 ? 'All' : `Index ${p.select_index}`,
            segmentation: p.sam_family === 'SAM3' ? p.sam3_model : p.sam2_model, refinement: p.detail_method,
            regions: [p.invert_mask && 'Invert', p.combined && 'Combined', p.bbox_fill && 'Box',
                p.contour_fill && !p.combined && !p.bbox_fill && 'Contours', p.mask_grow && `Grow ${p.mask_grow}`,
                p.mask_blur && `Blur ${p.mask_blur}`].filter(Boolean).join(' · ') || 'Off',
            adjustments: `Crop ${p.crop_factor} · Dilation ${p.dilation}`, mask: `Grow ${p.grow} · Blur ${p.blur}`,
            seed: this.spec.seed ? (this.state.config.seed.source === 'input' ? 'Input' : this.state.config.seed.policy === 'fixed' ? this.state.config.seed.value : this.state.config.seed.policy) : '',
        })[key] ?? '';
    }
    syncSummaries() {
        for (const el of this.controller.root.querySelectorAll('[data-summary]')) el.textContent = this.summary(el.dataset.summary);
    }
    restore() { this.sequence++; this.model = null; this.refresh(false); }
    dispose() { this.sequence++; this.lora?.dispose(); this.menu.close(); this.textSizes.disconnect(); this.taskLibrary.dispose(); }
    destroy() { this.dispose(); this.unsubscribe?.(); this.stopControl?.destroy(); }
}
