/** One DOM configuration widget per prompt-file node, in both ComfyUI renderers. */
import { app } from '../comfy/index.js';
import { ConfigurationPanel } from '../panels/configuration-panel.js';
import { ensurePanelStyle } from '../panels/panel-controls.js';
import { stopAutomaticQueue } from '../shared/queue-control-utils.js';
import { READ_ID, SAVE_ID, READ_WIDGET, SAVE_WIDGET, EDITOR_KEY, PromptFilesState } from './prompt-files-state.js';
import { PromptFilesForm } from './prompt-files-form.js';

const controllers = new WeakMap();
app.registerExtension({
    name: 'RvTools.PromptFilesPanels',
    setup() { ensurePanelStyle(); },
    getCustomWidgets() {
        return Object.fromEntries([[READ_WIDGET, 'rv-read-prompt-files', 'Read Prompt Files editor'], [SAVE_WIDGET, 'rv-save-prompt', 'Save Prompt editor']].map(([widgetType, className, label]) =>
            [widgetType, (node, name, inputData) => {
                const controller = new ConfigurationPanel(node, name, inputData[1], {
                    State: PromptFilesState, Form: PromptFilesForm, widgetType, editorKey: EDITOR_KEY, className, label,
                    onDispose: node => controllers.delete(node),
                });
                controller.widget.options.socketless = true; controllers.set(node, controller);
                return { widget: controller.widget, minWidth: 380 };
            }]));
    },
    beforeRegisterNodeDef(nodeType, data) {
        if (![READ_ID, SAVE_ID].includes(data.name)) return;
        for (const method of ['onConfigure', 'onAdded', 'onGraphConfigured']) {
            const original = nodeType.prototype[method];
            nodeType.prototype[method] = function (...args) {
                const result = original?.apply(this, args), controller = controllers.get(this);
                if (controller) {
                    if (method === 'onConfigure') {
                        controller.restore(controller.value());
                        if (!controller.invalid && data.name === READ_ID) this._rvtoolsReadPromptSelection = controller.state.editor.lastSelection ?? null;
                    }
                    controller.bindHost();
                }
                return result;
            };
        }
        const executed = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (message) {
            const result = executed?.apply(this, arguments), controller = controllers.get(this);
            if (message?.rvtools_prompt_files?.[0]) this._rvtoolsReadPromptSelection = message.rvtools_prompt_files[0];
            if (message?.rvtools_prompt_files?.some(info => info.stopped)) stopAutomaticQueue();
            if (controller && !controller.invalid && !controller.disposed) controller.form.executed(message);
            return result;
        };
    },
});
