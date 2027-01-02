/** Studio actions are one-shot partial submissions. Workflow state contains no queue commands. */
import { uuid } from '../shared/uuid.js';
import { app, api } from '../comfy/index.js';
import { executionTarget, saveQueuedConfiguration } from '../shared/execution-scope.js';
import { ConfigurationPanel } from '../panels/configuration-panel.js';
import { ensurePanelStyle } from '../panels/panel-controls.js';
import { captureEditorWheel } from '../panels/editor-wheel.js';
import { changeSize } from '../panels/panel-sizing.js';
import { isConfiguringGraph } from '../widgets/widget-utils.js';
import { expand } from './layout/sections.mjs';
import { submission } from './layout/controls.mjs';
import { StudioForm } from './studio-form.js';

const ID = 'Character Studio (Pipe) [RvTools]', WIDGET = 'RVTOOLS_CHARACTER_STUDIO';
const panels = new WeakMap();
const sampling = new Set(['portrait', 'restore', 'extract', 'front', 'rear', 'match', 'generate', 'render', 'retake']);

class StudioState {
    constructor(raw, spec, editor = {}) {
        this.config = JSON.parse(typeof raw === 'string' ? raw : JSON.stringify(raw));
        if (this.config?.version !== 1 || !Array.isArray(this.config.shots)) throw Error('Expected Studio version 1.');
        delete this.config.request;
        const c = this.config;
        if (c.inherit && c.dimensions.length === 2) {
            const [width, height] = c.dimensions;
            if (width !== c.size.width || height !== c.size.height) {
                const divisor = [16, 8, 1].find(d => !(width % d || height % d));
                c.size = {width, height, sizing:{mode:'fixed', divisor}};
            }
        }
        c.inherit = false;
        this.spec = spec;
        this.editor = JSON.parse(JSON.stringify(editor));
    }
    value(c = this.config) {
        // Only a live editor submission can depend on ComfyUI's temporary files.
        if (![c.candidates.face, c.sources.face].some(key => key?.startsWith('rvtools-studio/'))) return JSON.stringify(c);
        const sources = {...c.sources}, candidates = {...c.candidates};
        if (sources.face?.startsWith('rvtools-studio/')) delete sources.face;
        if (candidates.face?.startsWith('rvtools-studio/')) candidates.face = c.approved.face ?? sources.face;
        return JSON.stringify({...c, sources, candidates});
    }
    sizingDrafts() { return this.editor.sizing ??= {}; }
    changeSize(patch, dimensions = {}) {
        changeSize(this.config.size, patch, dimensions, this.sizingDrafts(), this.spec);
    }
}

async function submit(form, request) {
    const panel = form.controller, id = executionTarget(app.rootGraph ?? app.graph, panel.node);
    const prompt = await app.graphToPrompt(), current = prompt.output[id];
    if (!current) throw Error('Enable Character Studio before submitting.');
    const { action, target, uploads } = request;
    // Omit inactive connections even during validation. An offline loader or deleted
    // input file must not prevent opening a saved project.
    const collector = prompt.output[current.inputs.pipe?.[0]];
    if (['list', 'load'].includes(action)) delete current.inputs.pipe;
    else if (collector?.class_type === 'Character Studio Inputs [RvTools]') {
        for (const key of Object.keys(collector.inputs)) {
            const keep = ['folder_pipe', 'width', 'height'].includes(key) || (key === 'model_pipe' ? sampling.has(action)
                : action === 'new' || action === 'import' && !uploads && (!target || target === key));
            if (!keep) delete collector.inputs[key];
        }
    }
    const before = panel.value(), token = uuid();
    const {config, used} = submission(form, request);
    current.inputs.configuration = JSON.stringify({ ...config, request: { ...request, token } });
    saveQueuedConfiguration(prompt.workflow, id, panel.state.value(config));
    // Partial submissions bypass app.queuePrompt, which normally forwards the preview method.
    const options = { partialExecutionTargets: [id] };
    if (sampling.has(action)) {
        options.previewMethod = form.editor.livePreview === false ? 'none'
            : app.ui.settings.getSettingValue('Comfy.Execution.PreviewMethod') ?? 'default';
    }
    const job = { token, before, used, action, id, target, revision: request.revision, previewMethod: options.previewMethod };
    form.pending = job;
    job.submission = api.queuePrompt(0, prompt, options);
    const accepted = await job.submission;
    if (!accepted?.prompt_id) throw Error('Studio submission rejected.');
    if (form.pending === job) job.promptId = accepted.prompt_id;
}

app.registerExtension({
    name: 'RvTools.CharacterStudio',
    beforeConfigureGraph() {
        document.querySelectorAll('dialog.rv-studio-layout[open]').forEach(dialog => dialog.close());
    },
    setup() {
        ensurePanelStyle();
        const link = document.createElement('link');
        link.rel = 'stylesheet'; link.href = new URL('./studio.css', import.meta.url).href;
        document.head.append(link);
    },
    getCustomWidgets() {
        return { [WIDGET](node, name, input) {
            const panel = new ConfigurationPanel(node, name, input[1], {
                State: StudioState, Form: StudioForm, widgetType: WIDGET, editorKey: 'rvtoolsCharacterStudio',
                className: 'rv-studio', label: 'Character Studio', fillHeight: true, minHeight: 510,
                captureWheel: captureEditorWheel, onDispose: node => panels.delete(node),
            });
            panel.widget.options.socketless = true;
            panel.form.submit = request => submit(panel.form, request);
            panels.set(node, panel);
            return { widget: panel.widget, minWidth: 760, minHeight: 600 };
        } };
    },
    beforeRegisterNodeDef(type, data) {
        if (data.name !== ID) return;
        const menu = type.prototype.getExtraMenuOptions;
        type.prototype.getExtraMenuOptions = function (_canvas, options) {
            const result = menu?.apply(this, arguments), panel = panels.get(this);
            if (panel && !panel.invalid) options.unshift({
                content: 'Expand Character Studio…',
                callback: () => expand(panel.form),
            });
            return result;
        };
        for (const name of ['onNodeCreated', 'onAdded', 'onConfigure', 'onGraphConfigured', 'onRemoved']) {
            const previous = type.prototype[name];
            type.prototype[name] = function (...args) {
                const panel = panels.get(this);
                if (name === 'onRemoved') {
                    panel?.form.dispose();
                }
                const result = previous?.apply(this, args);
                if (name === 'onNodeCreated' && !isConfiguringGraph()) this.setSize([1100, 900]);
                if (name === 'onConfigure' || name === 'onAdded') panel?.restore(panel.value());
                panel?.bindHost();
                return result;
            };
        }
    },
});
