import { app, api } from '../comfy/index.js';
import { ConfigurationPanel } from '../panels/configuration-panel.js';
import { ensurePanelStyle } from '../panels/panel-controls.js';
import { PanelState } from './panel-state.js';
import { PanelForm } from './panel-form.js';
import { installSeedQueueHook } from './panel-seed-queue.js';
import { promptLinksChanged } from './lora.js';
const WIDGET = 'RVTOOLS_LM_PANEL', EDITOR = 'RvTools.LM.panel', controllers = new WeakMap();
app.registerExtension({
    name: 'RvTools.LM.Panels',
    setup() {
        ensurePanelStyle();
        for (const name of ['Smart LM Loader', 'Smart Detection (Pipe)']) installSeedQueueHook(api, app, controllers, {
            nodeId: `${name} [RvTools]`, editorKey: EDITOR,
        });
    },
    getCustomWidgets() {
        return { [WIDGET](node, name, data) {
            const controller = new ConfigurationPanel(node, name, data[1], {
                State: PanelState, Form: PanelForm, widgetType: WIDGET, editorKey: EDITOR,
                className: 'rv-editor', label: `${data[1].editorSpec.title} editor`,
                onDispose: node => { controllers.get(node)?.form.destroy(); controllers.delete(node); },
            });
            controllers.set(node, controller);
            return { widget: controller.widget, minWidth: 400 };
        } };
    },
    beforeRegisterNodeDef(type, data) {
        if (data.name === 'Smart LM Prompt Pipe [RvTools]') {
            const previous = type.prototype.onConnectionsChange;
            type.prototype.onConnectionsChange = function (...args) {
                const result = previous?.apply(this, args);
                if (args[0] === 1) promptLinksChanged(this);
                return result;
            };
        }
        if (data.input?.required?.configuration?.[1]?.widgetType !== WIDGET) return;
        const configure = type.prototype.onConfigure, added = type.prototype.onAdded,
            connections = type.prototype.onConnectionsChange, executed = type.prototype.onExecuted;
        type.prototype.onConfigure = function (...args) {
            const result = configure?.apply(this, args), controller = controllers.get(this);
            if (controller) { controller.restore(controller.value()); controller.bindHost(); }
            return result;
        };
        type.prototype.onAdded = function (...args) {
            const result = added?.apply(this, args);
            controllers.get(this)?.bindHost(); return result;
        };
        type.prototype.onConnectionsChange = function (...args) {
            const result = connections?.apply(this, args), controller = controllers.get(this);
            if (args[0] === 1 && controller && !controller.invalid) {
                const seedSocket = controller.spec.pipe_only ? 'pipe' : controller.spec.kind === 'loader' ? 'pipe_opt' : 'seed_input';
                if (!args[2] && this.inputs?.[args[1]]?.name === seedSocket) controller.edit(state => { state.config.seed.source = 'local'; });
                else controller.form.render();
            }
            return result;
        };
        type.prototype.onExecuted = function (output) {
            const result = executed?.apply(this, arguments), controller = controllers.get(this);
            if (controller && output.rvtools_seed?.length) controller.edit(state => { state.editor.lastSeed = String(output.rvtools_seed[0]); });
            return result;
        };
    },
});
