/** Manual image timeline host for both renderers. Copyright (c) 2026 r-vage. Apache-2.0. */
import { app, api } from '../comfy/index.js';
import { liveNode } from '../shared/execution-scope.js';
import { ConfigurationPanel } from '../panels/configuration-panel.js';
import { ensurePanelStyle } from '../panels/panel-controls.js';
import { isConfiguringGraph } from '../widgets/widget-utils.js';
import { ImageTimelineState, ID, WIDGET, EDITOR } from './image-timeline-state.js';
import { captureEditorWheel } from '../panels/editor-wheel.js';
import { loaderStyle } from './loader-editor.js';
import { ImageTimelineForm } from './image-timeline-form.js';

const controllers = new WeakMap();
app.registerExtension({
    name: 'RvTools.ImageTimelineLoader',
    beforeConfigureGraph() {
        document.querySelectorAll('.rv-image-timeline dialog[open]').forEach(dialog => dialog.close());
    },
    setup() {
        ensurePanelStyle(); loaderStyle();
        // Nodes 2.0 can skip the node's onExecuted callback after a reload.
        api.addEventListener('executed', ({ detail }) => {
            if (!detail.output?.rvtools_image_timeline) return;
            const root = app.rootGraph ?? app.graph;
            if (detail.workflow_id && root?.id && detail.workflow_id !== root.id) return;
            const node = liveNode(root, String(detail.display_node ?? detail.node));
            controllers.get(node)?.form.executed(detail.output);
        });
        if (!document.getElementById('rvtools-image-timeline-style')) {
            const link = document.createElement('link'); link.id = 'rvtools-image-timeline-style'; link.rel = 'stylesheet';
            link.href = new URL('./image-timeline.css', import.meta.url).href; document.head.append(link);
        }
    },
    getCustomWidgets() {
        return { [WIDGET]: (node, name, inputData) => {
            const controller = new ConfigurationPanel(node, name, inputData[1], {
                captureWheel: captureEditorWheel, State: ImageTimelineState, Form: ImageTimelineForm, widgetType: WIDGET, editorKey: EDITOR,
                className: 'rv-image-timeline', label: 'Load Image Timeline editor', fillHeight: true, minHeight: 320,
                onDispose: node => { controllers.get(node)?.form.destroy(); controllers.delete(node); },
            });
            controller.widget.options.socketless = true; controllers.set(node, controller);
            return { widget: controller.widget, minWidth: 640, minHeight: 400 };
        } };
    },
    beforeRegisterNodeDef(nodeType, data) {
        if (data.name !== ID) return;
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
        for (const name of ['onAdded', 'onConfigure', 'onGraphConfigured', 'onConnectionsChange']) {
            const previous = nodeType.prototype[name];
            nodeType.prototype[name] = function (...args) {
                const result = previous?.apply(this, args), controller = controllers.get(this);
                if (controller) {
                    if (name === 'onConfigure') controller.restore(controller.value());
                    else if (!controller.invalid) controller.form.render();
                    controller.bindHost();
                }
                return result;
            };
        }
    },
});
