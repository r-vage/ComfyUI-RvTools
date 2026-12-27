/** RvTools's independent, user-editable node designs. */
import { app, api } from '../comfy/index.js';
import { ensurePanelStyle } from '../panels/panel-controls.js';
import { showRvToolsToast } from '../shared/notifications.js';
import { createNodeDesign } from './node-design-theme.js';
import { openThemeEditor } from './theme-editor.js';

export const DESIGN_SETTING = 'RvTools.NodeDesign';

const design = createNodeDesign({ app, api, settingId: DESIGN_SETTING,
    category: ['RvTools', 'Appearance'], route: '/rvtools', prefix: '--rv-',
    dataset: 'rvtoolsDesign', suffix: ' [RvTools]', scopeControls: true,
    notice: (message, severity) => showRvToolsToast('RvTools design', message, severity),
});
export const { applyNodeDesign, applyGraphDesign, applyDesign } = design;
app.registerExtension({
    name: DESIGN_SETTING,
    async setup() {
        design.installNodeDesignHooks(globalThis.LiteGraph?.registered_node_types);
        design.installGraphDesignHook(globalThis.LiteGraph?.LGraph, globalThis.LiteGraph?.LGraphGroup);
    },
    async init() {
        ensurePanelStyle();
        let config = {};
        try {
            const response = await api.fetchApi('/rvtools/config/all');
            if (!response.ok) throw Error('Could not load the saved node design.');
            config = await response.json();
        } catch (error) { showRvToolsToast('RvTools design', error.message); }
        await design.initialize(config);
        app.ui.settings.addSetting({
            id: `${DESIGN_SETTING}.Editor`, category: ['RvTools', 'Appearance', 'ThemeEditor'],
            name: 'Theme editor', defaultValue: '', sortOrder: 499.8,
            tooltip: 'Edit theme colors, transparency, shadows and controls. Save changes or create a new theme.',
            type() {
                const button = document.createElement('button'); button.type = 'button';
                button.className = 'rv-settings-action'; button.textContent = 'Edit themes';
                button.onclick = () => openThemeEditor({ api, selected: app.ui.settings.getSettingValue(DESIGN_SETTING),
                    async onSaved(id) {
                        if (!await design.reload()) throw Error('Reload themes in settings to apply it.');
                        await app.ui.settings.setSettingValueAsync(DESIGN_SETTING, id);
                        if (document.documentElement.dataset.rvtoolsDesign !== id) throw Error('Select the saved theme in settings to apply it.');
                    },
                });
                return button;
            },
        });
    },
    nodeCreated(node) { applyNodeDesign(node, true); },
    loadedGraphNode(node) { applyNodeDesign(node); },
    afterConfigureGraph() { applyGraphDesign(app.graph); },
});
