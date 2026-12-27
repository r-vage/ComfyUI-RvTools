/** One caption widget for standard canvas and Nodes 2.0.
 * Copyright (c) 2026 r-vage. MIT License.
 */
import { app, api } from '../comfy/index.js';
import { ConfigurationPanel } from '../panels/configuration-panel.js';
import { ensurePanelStyle } from '../panels/panel-controls.js';
import { installSeedQueueHook } from '../panels/panel-seed-queue.js';
import { validSeed } from '../panels/panel-seed.js';
import { NODE_ID, WIDGET_TYPE, EDITOR_KEY, CaptionState } from './caption-state.js';
import { CaptionForm } from './caption-form.js';

const controllers = new WeakMap();
app.registerExtension({
    name: 'RvTools.LyricCaptionsPanel',
    setup() {
        ensurePanelStyle();
        installSeedQueueHook(api, app, controllers, {
            nodeId: NODE_ID, editorKey: EDITOR_KEY, recordQueuedSeed: false,
        });
    },
    getCustomWidgets() {
        return { [WIDGET_TYPE](node, name, inputData) {
            const controller = new ConfigurationPanel(node, name, inputData[1], {
                State: CaptionState, Form: CaptionForm, widgetType: WIDGET_TYPE, editorKey: EDITOR_KEY,
                className: 'rv-captions', label: 'Lyric captions editor', onDispose: node => controllers.delete(node),
            });
            controllers.set(node, controller); return { widget: controller.widget, minWidth: 440 };
        } };
    },
    beforeRegisterNodeDef(nodeType, data) {
        if (data.name !== NODE_ID) return;
        for (const method of ['onConfigure', 'onAdded']) {
            const original = nodeType.prototype[method];
            nodeType.prototype[method] = function (...args) {
                const result = original?.apply(this, args), controller = controllers.get(this);
                if (controller && !controller.disposed) {
                    if (method === 'onConfigure') controller.restore(controller.value());
                    controller.bindHost();
                }
                return result;
            };
        }
        const executed = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (output, ...args) {
            const result = executed?.call(this, output, ...args), controller = controllers.get(this);
            if (controller && validSeed(output?.rvtools_seed?.[0])) controller.edit(state => { state.editor.lastSeed = output.rvtools_seed[0]; });
            return result;
        };
    },
});
