import { intercept } from '../shared/submission.js';
/** Themed Load/Preview Video hosts with shared media processing. */
import { app, api } from '../comfy/index.js';
import { ConfigurationPanel } from '../panels/configuration-panel.js';
import { element, ensurePanelStyle } from '../panels/panel-controls.js';
import { ReviewActions, scheduleReviewSync } from '../shared/review-actions.js';
import { numericInputValue } from '../widgets/linked-numbers.js';
import { captureEditorWheel } from '../panels/editor-wheel.js';
import { loaderStyle } from './loader-editor.js';
import { createVideoEditor, releaseVideoPreviews } from './video-playlist.js';
import { validateVideoOverlay } from './video-overlays.js';
import { attachVideoPreview, setVideoPreviewSource, stopVideoPreview } from './video-preview-common.js';
import { isConfiguringGraph, fitNodeToWidgets } from '../widgets/widget-utils.js';

const LOAD = 'Load Video (Pipe) [RvTools]';
const PREVIEW = 'Preview Video [RvTools]';
const WIDGETS = ['RVTOOLS_LOAD_VIDEO', 'RVTOOLS_PREVIEW_VIDEO'];
const controllers = new WeakMap();

export class VideoState {
    constructor(raw, spec, editor = {}) {
        this.config = typeof raw === 'string' ? JSON.parse(raw) : structuredClone(raw); this.spec = spec;
        const c = this.config, load = spec.kind === 'load';
        if (load && c && !Array.isArray(c)) for (const [key, value] of Object.entries(spec.effect_defaults ?? {})) {
            if (!Object.hasOwn(c, key)) c[key] = value;
        }
        const fields = load ? ['version', 'clips', 'width', 'height', 'fit', 'timing_mode', 'fps', ...Object.keys(spec.effect_defaults ?? {})] : ['version', 'fps', 'stop'];
        const bounded = (value, min, max) => typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max;
        if (!c || Array.isArray(c) || Object.keys(c).length !== fields.length || fields.some(key => !Object.hasOwn(c, key))
            || c.version !== 1 || !bounded(c.fps, 1, load ? 240 : 120)) throw Error('Invalid video configuration.');
        if (load) {
            if (!['pad', 'crop', 'stretch'].includes(c.fit) || !['source', 'fixed'].includes(c.timing_mode)
                || ['width', 'height'].some(key => !bounded(c[key], 0, 16384) || !Number.isInteger(c[key]))
                || !Array.isArray(c.clips) || c.clips.length > 128) throw Error('Invalid video settings or playlist.');
            if (spec.effect_defaults && (!spec.blend_modes.includes(c.blend_mode) || !bounded(c.blend_duration, 0, 60)
                || !spec.style_modes.includes(c.style) || !bounded(c.style_strength, 0, 1)
                || !bounded(c.style_period, 0.2, 60))) throw Error('Invalid video blend or global style.');
            const ids = new Set(); let metadata = 0;
            for (const row of c.clips) {
                if (!row || typeof row.id !== 'string' || !row.id || row.id.length > 128 || ids.has(row.id)
                    || (row.file !== null && (!row.file || !['input', 'output'].includes(row.file.type)
                    || typeof row.file.filename !== 'string' || !row.file.filename || /[/\\\0]/.test(row.file.filename)
                    || typeof row.file.subfolder !== 'string' || /[\\\0]/.test(row.file.subfolder)
                    || (row.file.subfolder && row.file.subfolder.split('/').some(part => ['', '.', '..'].includes(part)))))
                    || ['start_frame', 'load_cap'].some(key => !bounded(row[key], 0, 2 ** 31 - 1) || !Number.isInteger(row[key]))
                    || ['enabled', 'mute', 'use_metadata'].some(key => typeof row[key] !== 'boolean')
                    || (row.use_metadata && (!row.enabled || row.file === null))) throw Error('Invalid video clip.');
                if (spec.blend_modes && (!['inherit', ...spec.blend_modes].includes(row.blend_mode ?? 'inherit')
                    || !bounded(row.blend_duration ?? 1, 0, 60))) throw Error('Invalid clip blend.');
                validateVideoOverlay(row, spec, bounded);
                ids.add(row.id); metadata += Number(row.use_metadata);
            }
            if (metadata > 1) throw Error('Select at most one metadata source.');
        } else if (typeof c.stop !== 'boolean') throw Error('Pause must be enabled or disabled.');
        this.editor = { barCollapsed: editor.barCollapsed === true, sizeOpen: editor.sizeOpen === true,
            blendOpen: editor.blendOpen === true, styleOpen: editor.styleOpen === true };
    }
    value() { return JSON.stringify(this.config); }
}

class VideoForm {
    constructor(controller) {
        this.controller = controller; this.load = controller.spec.kind === 'load';
        this.controls = element('div', 'rv-panel-content'); this.controls.style.flex = '0 0 auto';
        if (this.load) {
            this.buildProgress = element('progress', 'rv-video-build-progress');
            this.buildProgress.max = 1; this.buildProgress.hidden = true;
            this.buildProgress.setAttribute('aria-label', 'Video build progress');
            this.effects = controller.spec;
            this.playlist = createVideoEditor(controller.node, this);
        } else {
            this.preview = attachVideoPreview(controller.node, { sourceType: 'temp' });
            this.preview.classList.add('rv-review-preview-content'); this.preview.style.height = '';
            this.preview.setAttribute('aria-label', 'Video preview'); controller.node._rvtools_videoEl.setAttribute('aria-label', 'Preview video');
            this.review = new ReviewActions(controller, packet => {
                this.showVideo(packet.rvtools_video[0]);
                this.render();
            }, { kind: 'video' });
        }
    }
    get config() { return this.controller.state.config; }
    get state() { return this.controller.state; }
    showBuildProgress(progress) {
        this.buildProgress.hidden = !progress;
        if (!progress) return;
        if (Number.isFinite(progress.max) && progress.max > 0 && Number.isFinite(progress.value)) {
            this.buildProgress.value = Math.max(0, Math.min(1, progress.value / progress.max));
        } else this.buildProgress.removeAttribute('value');
        const label = `${progress.stage || 'Building preview'}${this.buildProgress.hasAttribute('value') ? ` · ${Math.floor(this.buildProgress.value * 100)}%` : ''}`;
        this.buildProgress.setAttribute('aria-valuetext', label); this.buildProgress.title = label;
    }
    // A loader Inputs node can override a single field while other fields
    // are inherited. Opaque backend pipes must be evaluated by ComfyUI.
    provider(name) {
        const seen = new Set();
        let current = this.controller.node;
        while (current && !seen.has(current)) {
            seen.add(current);
            if (current.inputs?.some(slot => slot.name === name && slot.link != null)) return current;
            const index = current.inputs?.findIndex(slot => slot.name === 'pipe' && slot.link != null);
            if (!(index >= 0)) return null;
            current = current.getInputNode?.(index);
            if (current?.type !== 'Load Video Inputs [RvTools]') break;
        }
        return undefined;
    }
    connected(name) { return !!this.provider(name); }
    sourceTimed() {
        const node = this.controller.node, slot = node.inputs?.findIndex(input => input.name === 'images');
        const type = slot >= 0 && node.graph ? node.getInputLink?.(slot)?.type : null;
        return ['VIDEO', 'RVTOOLS_FRAME_TIMELINE'].includes(type);
    }
    setOptions(patch) {
        this.controller.edit(state => Object.assign(state.config, patch), false);
    }
    previewOptions() {
        const result = { width: this.config.width, height: this.config.height, fit: this.config.fit,
            timing_mode: this.config.timing_mode, fps: this.config.fps };
        for (const key of Object.keys(this.controller.spec.effect_defaults ?? {})) result[key] = this.config[key];
        for (const name of ['width', 'height', ...(result.timing_mode === 'fixed' ? ['fps'] : [])]) {
            const provider = this.provider(name);
            if (provider === null) continue;
            if (!provider) throw Error('Queue Load Video to resolve the connected pipe and review the joined output.');
            const value = numericInputValue(provider, name);
            if (value == null) throw Error(`Connected ${name} needs execution. Queue the node to build its video with the resolved input.`);
            result[name] = value;
        }
        return result;
    }
    change(action, render = true) {
        this.controller.edit(action, render); this.playlist?.settingsChanged();
    }
    render() {
        const { root } = this.controller;
        if (this.load) { this.playlist.render(); return; }
        this.controls.replaceChildren();
        this.controls.append(this.review.bar(this.config.stop,
            () => this.controller.edit(state => { state.config.stop = !state.config.stop; }), { play: true }));
        if (this.sourceTimed()) this.controls.append(element('div', 'rv-panel-note', 'Source timing and dimensions are retained.'));
        else {
            const grid = element('div', 'rv-panel-grid'); this.number(grid, 'fps', 'FPS', 1, 120, 0.1); this.controls.append(grid);
        }
        // Updating review buttons must leave the playing video mounted.
        if (root.contains(this.preview)) { this.controller.measure(); return; }
        const content = element('div', 'rv-panel-content');
        content.append(this.controls, this.preview);
        root.replaceChildren(content); this.controller.measure();
    }
    number(parent, key, title, min, max, step) {
        const label = element('label', 'rv-panel-field'), input = element('input'), linked = this.connected(key);
        label.append(element('span', '', title + (linked ? ' · input' : '')));
        input.type = 'number'; input.min = min; input.max = max; input.step = step; input.value = this.config[key]; input.disabled = linked;
        input.setAttribute('aria-label', title); input.title = linked ? 'Connected input overrides the local value.' : title;
        input.oninput = () => {
            if (input.checkValidity() && Number.isFinite(input.valueAsNumber)) this.change(state => { state.config[key] = input.valueAsNumber; }, false);
        };
        input.onchange = () => { input.value = this.config[key]; }; label.append(input); parent.append(label);
    }
    syncSummaries() {}
    restore() {
        this.playlist?.restore();
        if (this.review && !this.review.active) this.showVideo(this.controller.node.properties?.rvtoolsVideoPreviewResult);
    }
    executed(output) {
        if (this.playlist) { this.playlist.executed(output); return; }
        if (!this.review.active) this.showVideo(output?.rvtools_video?.[0]);
    }
    showVideo(result) {
        const node = this.controller.node, video = node._rvtools_videoEl;
        node.properties ??= {}; node.properties.rvtoolsVideoPreviewResult = result ?? null;
        const previous = this.displayed;
        this.displayed = result;
        if (result) {
            if (video.getAttribute('src') && previous?.filename === result.filename
                && previous.subfolder === result.subfolder && previous.type === result.type) return;
            setVideoPreviewSource(node, result);
        } else if (video.hasAttribute('src')) {
            video.pause(); video.removeAttribute('src'); video.load(); video.style.display = 'none';
        }
    }
    dispose() { this.playlist?.close(); }
    destroy() { this.playlist?.destroy(); this.review?.dispose(); if (!this.load) stopVideoPreview(this.controller.node); }
}

class VideoPanel extends ConfigurationPanel {
    constructor(node, name, options) {
        super(node, name, options, {
            State: VideoState, Form: VideoForm, widgetType: options.editorSpec.kind === 'load' ? WIDGETS[0] : WIDGETS[1],
            editorKey: 'rvtoolsVideoPanel', className: 'rv-video-panel', label: options.editorSpec.kind === 'load' ? 'Load Video editor' : 'Preview Video editor',
            fillHeight: true, minHeight: options.editorSpec.kind === 'load' ? 380 : 200,
            captureWheel: options.editorSpec.kind === 'load' ? captureEditorWheel : undefined,
            onDispose: node => { controllers.get(node)?.form.destroy(); controllers.delete(node); },
        });
        this.widget.options.socketless = true;
        if (this.form.load) return;
        this.observer = new ResizeObserver(() => this.measure()); this.observer.observe(this.form.controls);
    }
    measure() {
        if (this.spec.kind === 'load') return super.measure();
        this.numbers?.sync();
        if (this.disposed || this.frame) return;
        this.frame = requestAnimationFrame(() => {
            this.frame = null; if (!this.root.isConnected || !this.root.offsetWidth) return;
            const top = this.form?.controls.offsetHeight ?? 0;
            const height = Math.ceil(top + 100);
            if (height === this.height) return;
            this.height = height; this.profile.minHeight = height;
            this.root.style.setProperty('--comfy-widget-min-height', `${height}px`);
            fitNodeToWidgets(this.node, { minHeight: this.node.size[1] });
            this.node.setDirtyCanvas(true, true);
        });
    }
}

function installPreviewPlay() {
    intercept(api, 'queuePrompt', queue => function (number, prompt, ...args) {
        const targets = args[0]?.partialExecutionTargets;
        if (!Array.isArray(targets) || targets.length !== 1) return queue.apply(this, arguments);
        const [id] = targets, node = prompt?.output?.[id];
        if (node?.class_type !== PREVIEW) return queue.apply(this, arguments);
        // Play ends at the preview. Keep its saved Pause setting and the
        // approval for a full run separate from this execution-only input.
        let config;
        try { config = JSON.parse(node.inputs.configuration); } catch { return queue.apply(this, arguments); }
        if (config?.stop !== true) return queue.apply(this, arguments);
        const inputs = { ...node.inputs, configuration: JSON.stringify({ ...config, stop: false }) };
        const output = { ...prompt.output, [id]: { ...node, inputs } };
        return queue.call(this, number, { ...prompt, output }, ...args);
    });
}

app.registerExtension({
    name: 'RvTools.VideoPanels',
    setup() {
        ensurePanelStyle(); loaderStyle(); installPreviewPlay();
        window.addEventListener('pagehide', releaseVideoPreviews);
    },
    beforeConfigureGraph() {
        releaseVideoPreviews();
        document.querySelectorAll('.rv-video-panel dialog[open]').forEach(dialog => dialog.close());
    },
    getCustomWidgets() {
        return Object.fromEntries(WIDGETS.map(type => [type, (node, name, inputData) => {
            const controller = new VideoPanel(node, name, inputData[1]); controllers.set(node, controller);
            return { widget: controller.widget, minWidth: controller.form.load ? 640 : 360, minHeight: controller.form.load ? 560 : 370 };
        }]));
    },
    beforeRegisterNodeDef(nodeType, data) {
        if (data.name !== LOAD && data.name !== PREVIEW) return;
        if (data.name === LOAD) {
            const removed = nodeType.prototype.onRemoved;
            nodeType.prototype.onRemoved = function (...args) {
                controllers.get(this)?.dispose();
                return removed?.apply(this, args);
            };
            const created = nodeType.prototype.onNodeCreated;
            nodeType.prototype.onNodeCreated = function (...args) {
                const result = created?.apply(this, args);
                if (!isConfiguringGraph()) this.setSize([1120, 800]);
                return result;
            };
        }
        for (const method of ['onConfigure', 'onAdded', 'onGraphConfigured', 'onConnectionsChange']) {
            const original = nodeType.prototype[method];
            nodeType.prototype[method] = function (...args) {
                const result = original?.apply(this, args), controller = controllers.get(this);
                if (controller) {
                    if (method === 'onConfigure') controller.restore(controller.value());
                    else if (!controller.invalid) controller.form.render();
                    if (method === 'onConnectionsChange') controller.form.playlist?.settingsChanged();
                    if (method === 'onGraphConfigured' && controller.form.review) scheduleReviewSync();
                    controller.bindHost();
                }
                return result;
            };
        }
        const executed = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (output) {
            const result = executed?.apply(this, arguments); controllers.get(this)?.form.executed(output); return result;
        };
    },
});
