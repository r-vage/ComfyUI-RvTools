import { intercept } from '../shared/submission.js';
/** Freeze the selected style for a real submission; only acceptance advances it. */
import { NODE_ID, EDITOR_KEY, StylerState, clone, resolveSelection, acceptSelection } from './styler-state.js';
import { liveNode, queueEntries, saveQueuedConfiguration } from '../shared/execution-scope.js';

export function installStylerQueueHook(api, app, controllers, loadNames, random = Math.random) {
    return intercept(api, 'queuePrompt', original => async function queuePrompt(number, prompt, ...args) {
        const entries = queueEntries(prompt, args[0], node => node.class_type === NODE_ID);
        if (!entries.length) return original.call(this, number, prompt, ...args);
        const snapshot = clone(prompt), updates = [], catalogs = new Map();
        for (const [id, node] of entries) {
            const state = new StylerState(node.inputs.configuration), config = state.config;
            if (!config.apply_to_positive && !config.apply_to_negative) continue;
            const controller = controllers.get(liveNode(app.rootGraph ?? app.graph, id));
            if (!catalogs.has(config.style_mode)) catalogs.set(config.style_mode, loadNames(config.style_mode));
            const names = await catalogs.get(config.style_mode);
            const selected = resolveSelection(config, names, controller?.state.editor.lastStyle, random);
            const raw = JSON.stringify({ ...config, style: selected.style, index: selected.index, policy: 'fixed' });
            snapshot.output[id].inputs.configuration = raw;
            const saved = saveQueuedConfiguration(snapshot.workflow, id, raw);
            if (saved) {
                saved.properties[EDITOR_KEY] ??= {};
                saved.properties[EDITOR_KEY].lastStyle = clone(selected);
            }
            updates.push({ controller, config, selected, names });
        }
        const result = await original.call(this, number, snapshot, ...args);
        if (result?.prompt_id) for (const { controller, config, selected, names } of updates) {
            if (controller && !controller.disposed && !controller.invalid) controller.edit(state => acceptSelection(state, config, selected, names));
        }
        return result;
    });
}
