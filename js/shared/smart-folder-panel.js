/** Smart Folder's single DOM panel owns execution state in both ComfyUI renderers. */
import { app, api } from '../comfy/index.js';
import { NODE_ID, WIDGET_TYPE, EDITOR_KEY, FolderState } from './smart-folder-state.js';
import { FolderForm } from './smart-folder-form.js';
import { installQueueHook } from './smart-folder-queue.js';
import { ensurePanelStyle } from '../panels/panel-controls.js';
import { ConfigurationPanel } from '../panels/configuration-panel.js';
import { validSeed } from '../panels/panel-seed.js';

const controllers = new WeakMap();
export class FolderController extends ConfigurationPanel {
    constructor(node, name, options) {
        super(node, name, options, {
            State: FolderState, Form: FolderForm, widgetType: WIDGET_TYPE, editorKey: EDITOR_KEY,
            className: 'rv-folder', label: 'Smart Folder settings', onDispose: node => controllers.delete(node),
        });
    }
}

app.registerExtension({
    name: 'RvTools.SmartFolderPanel',
    setup() { ensurePanelStyle(); installQueueHook(api, app, controllers); },
    getCustomWidgets() {
        return { [WIDGET_TYPE](node, name, inputData) {
            const controller = new FolderController(node, name, inputData[1]); controllers.set(node, controller);
            return { widget: controller.widget, minWidth: 400 };
        } };
    },
    beforeRegisterNodeDef(nodeType, data) {
        if (data.name !== NODE_ID) return;
        const configure = nodeType.prototype.onConfigure, added = nodeType.prototype.onAdded, executed = nodeType.prototype.onExecuted;
        nodeType.prototype.onConfigure = function (...args) {
            const result = configure?.apply(this, args), controller = controllers.get(this);
            if (controller) { controller.restore(controller.value()); controller.bindHost(); } return result;
        };
        nodeType.prototype.onAdded = function (...args) {
            const result = added?.apply(this, args); controllers.get(this)?.bindHost(); return result;
        };
        nodeType.prototype.onExecuted = function (output, ...args) {
            const result = executed?.call(this, output, ...args), controller = controllers.get(this);
            controller?.edit(state => {
                if (typeof output?.rvtools_folder?.[0] === 'string') state.editor.lastPath = output.rvtools_folder[0];
                if (validSeed(output?.rvtools_seed?.[0])) state.editor.lastSeed = output.rvtools_seed[0];
            });
            return result;
        };
    },
});
