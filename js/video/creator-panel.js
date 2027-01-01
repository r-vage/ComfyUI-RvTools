/** Review a changed edit in isolation before allowing a regular queue to render it. */
import { captureEditorWheel } from '../panels/editor-wheel.js';
import { app, api } from '../comfy/index.js';
import { ConfigurationPanel } from '../panels/configuration-panel.js';
import { ensurePanelStyle } from '../panels/panel-controls.js';
import { executionTarget, queueEntries, liveNode, saveQueuedConfiguration } from '../shared/execution-scope.js';
import { intercept } from '../shared/submission.js';
import { isConfiguringGraph } from '../widgets/widget-utils.js';
import { CreatorState, ID, WIDGET, uid } from './creator-state.js';
import { CreatorForm } from './creator-form.js';
import { StudioForm, StudioState } from './studio-form.js';
import { STUDIO, studioSubmission } from './studio-queue.js';

const STUDIO_WIDGET = 'RVTOOLS_VIDEO_STUDIO';
const controllers = new WeakMap();
const writing = new Set(['generate', 'missing', 'draft', 'rewrite', 'analyze', 'changed', 'inspect']);
const root = () => app.rootGraph ?? app.graph;

function consumer(output, id, type, input, index) {
    const matches = Object.entries(output).filter(([, n]) => {
        const value = n.inputs?.[input];
        return n.class_type === type + ' [RvTools]' && Array.isArray(value) && value[0] === id && value[1] === index;
    });
    if (matches.length !== 1) throw Error('Connect one active ' + type + ' to ' + input + ' on the preparation branch.');
    return matches[0][0];
}

function writerLoader(graph, id) {
    const out = consumer(graph, id, 'Video Timeline Creator Outputs', 'pipe', 0);
    return consumer(graph, out, 'Smart LM Loader', 'pipe_opt', 15);
}

async function submit(form, action) {
    const controller = form.controller, id = executionTarget(root(), controller.node);
    if (action === 'continue') {
        form.continuing = true;
        try {
            if (await app.queuePrompt(0, 1) === false) throw Error('Render submission rejected.');
        } finally {
            form.continuing = false;
        }
        return;
    }
    const prompt = await app.graphToPrompt(), graph = prompt.output;
    if (!graph[id]) throw Error('Enable the Creator in this workflow.');
    const token = uid(), request = { ...form.config, action, request: token, selected: form.row?.id };
    let target = id;
    if (writing.has(action)) {
        let loader;
        if (request.writer_mode !== 'creator') {
            try { loader = writerLoader(graph, id); }
            catch (error) {
                if (request.writer_mode === 'loader') throw error;
            }
        }
        if (loader) {
            const result = consumer(graph, loader, 'Smart LM Output', 'pipe', 0);
            target = consumer(graph, result, 'Prompt Review', 'prompts', 4);
        } else {
            if (!controller.spec.writerDefaults) throw Error('Restart ComfyUI and reload this page to run Smart LM inside Creator.');
            const analysis = ['analyze', 'changed', 'inspect'].includes(action);
            if (!request[analysis ? 'analysis_lm' : 'draft_lm']?.model) {
                form.setupWriter();
                throw Error('Choose a model for ' + (analysis ? 'Analyze sources' : 'Generate prompts') + ' in Setup.');
            }
            request.writer_mode = 'creator';
        }
    }
    graph[id].inputs.configuration = JSON.stringify(request);
    saveQueuedConfiguration(prompt.workflow, id, controller.value());
    form.pending = { token, action, before: controller.value(), target };
    const accepted = await api.queuePrompt(0, prompt, { partialExecutionTargets: [target] });
    if (!accepted?.prompt_id) throw Error('Preparation submission rejected.');
    if (form.pending?.token === token) form.pending.promptId = accepted.prompt_id;
}

function installQueue() {
    intercept(api, 'queuePrompt', original => async function (number, prompt, options, ...rest) {
        prompt = studioSubmission(prompt, options, id => controllers.get(liveNode(root(), id))?.spec.renderInputs);
        const entries = queueEntries(prompt, options, n => n.class_type === ID);
        if (!entries.length) return original.call(this, number, prompt, options, ...rest);
        const stops = [], jobs = [];
        const targets = new Set(options?.partialExecutionTargets?.map(String));
        for (const [id, node] of entries) {
            const form = controllers.get(liveNode(root(), id))?.form;
            if (!form) continue;
            const config = JSON.parse(node.inputs.configuration);
            const inputs = prompt.output[node.inputs.pipe?.[0]]?.inputs;
            const storage = prompt.output[inputs?.storage?.[0]]?.inputs?.run_mode;
            if (['Load saved run', 'Update selected run'].includes(storage) && !config.action) continue;
            if (!config.request) {
                // An explicit run to Creator always ends here, even after a successful review.
                const reviewed = config.stop && !form.continuing && !targets.has(id) ? form.reviewedKey(config) : undefined;
                const review = !form.continuing && (targets.has(id) || (config.stop && !reviewed));
                const action = review ? form.previewAction : form.continuing || reviewed ? 'continue' : '';
                const before = form.controller.value();
                const job = form.pending = { before, action, target: id };
                jobs.push([form, job]);
                if (action) {
                    job.token = uid();
                    if (review) {
                        stops.push(id);
                        form.pausePreview();
                        form.status.textContent = 'Building preview…';
                    }
                    node.inputs.configuration = JSON.stringify({ ...config, action, request: job.token, reviewed });
                    saveQueuedConfiguration(prompt.workflow, id, before);
                }
            }
        }
        if (stops.length) options = { ...options, partialExecutionTargets: stops };
        try {
            const result = await original.call(this, number, prompt, options, ...rest);
            for (const [, job] of jobs) job.promptId = result?.prompt_id;
            return result;
        } catch (error) {
            for (const [form, job] of jobs) if (form.pending === job) {
                form.pending = null;
                form.status.textContent = error.message;
            }
            throw error;
        }
    }, { beforeScope: true });
}

app.registerExtension({
    name: 'RvTools.VideoTimelineCreator',
    beforeConfigureGraph() {
        // Graph replacement can skip the old DOM widget's removal callback.
        document.querySelectorAll('dialog.ct-lm-dialog[open], .rv-creator dialog[open]').forEach(dialog => dialog.close());
    },
    setup() {
        ensurePanelStyle(); installQueue();
        for (const file of ['creator.css', 'studio.css']) {
            const link = document.createElement('link');
            link.rel = 'stylesheet'; link.href = new URL('./' + file, import.meta.url).href; document.head.append(link);
        }
    },
    getCustomWidgets() {
        return { [STUDIO_WIDGET]: (node, name, input) => {
            const c = new ConfigurationPanel(node, name, input[1], {
                State: StudioState, Form: StudioForm, widgetType: STUDIO_WIDGET, editorKey: 'rvtoolsVideoStudio',
                className: 'rv-video-studio', label: 'Video Timeline Studio', fillHeight: true, minHeight: 560,
                captureWheel: captureEditorWheel, onDispose: node => controllers.delete(node),
            });
            c.widget.options.socketless = true;
            controllers.set(node, c);
            return { widget: c.widget, minWidth: 800, minHeight: 650 };
        }, [WIDGET]: (node, name, input) => {
            const c = new ConfigurationPanel(node, name, input[1], {
                State: CreatorState, Form: CreatorForm, widgetType: WIDGET, editorKey: 'rvtoolsTimelineCreator',
                className: 'rv-creator', label: 'Video Timeline Creator', fillHeight: true, minHeight: 470,
                captureWheel: captureEditorWheel,
                onDispose: node => controllers.delete(node),
            });
            c.widget.options.socketless = true;
            c.form.submit = action => submit(c.form, action);
            c.form.loaderSettings = async () => {
                const { output } = await app.graphToPrompt();
                const loader = writerLoader(output, executionTarget(root(), node));
                return JSON.parse(output[loader].inputs.configuration).parameters;
            };
            controllers.set(node, c);
            return { widget: c.widget, minWidth: 720, minHeight: 560 };
        } };
    },
    beforeRegisterNodeDef(type, data) {
        if (data.name !== ID && data.name !== STUDIO) return;
        const removed = type.prototype.onRemoved;
        type.prototype.onRemoved = function (...args) {
            controllers.get(this)?.dispose();
            return removed?.apply(this, args);
        };
        for (const name of ['onNodeCreated', 'onAdded', 'onConfigure', 'onGraphConfigured']) {
            const previous = type.prototype[name];
            type.prototype[name] = function (...args) {
                const result = previous?.apply(this, args), c = controllers.get(this);
                if (name === 'onNodeCreated' && !isConfiguringGraph()) this.setSize([1400, 1050]);
                if (c && name === 'onConfigure') c.restore(c.value());
                c?.bindHost();
                return result;
            };
        }
    },
});
