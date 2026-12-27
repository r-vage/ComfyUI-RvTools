import { intercept } from '../shared/submission.js';
/** Resolve seeds only on submission; accepted queues advance the editor. */
import { NODE_IDS, EDITOR_KEY, queueConfiguration, nextSeed, clone, usesPipeSeed } from './sampler-state.js';
import { liveNode, queueEntries, saveQueuedConfiguration } from '../shared/execution-scope.js';

export function installQueueHook(api, app, controllers) {
    return intercept(api, 'queuePrompt', original => async function queuePrompt(number, prompt, ...args) {
        const entries = queueEntries(prompt, args[0], node => NODE_IDS.has(node.class_type));
        if (!entries.length) return original.call(this, number, prompt, ...args);
        const snapshot = clone(prompt), updates = [];
        for (const [id, node] of entries) {
            const before = JSON.parse(node.inputs.configuration);
            // The server knows whether a pipe contains a seed. It resolves and
            // reports the effective seed when pipe priority is selected.
            if (!before.seed || usesPipeSeed(before)) continue;
            // An intermediate review can interrupt before sampling starts.
            // Advance this seed only after the server returns the final result.
            if (before.profile === 'detailer_auto' && (before.parameters.stop_detection || before.parameters.stop_segmentation)) continue;
            const config = queueConfiguration(node.inputs.configuration);
            const seed = clone(config.seed); config.seed.policy = 'fixed';
            const raw = JSON.stringify(config);
            snapshot.output[id].inputs.configuration = raw;
            const saved = saveQueuedConfiguration(snapshot.workflow, id, raw);
            if (saved) {
                saved.properties[EDITOR_KEY] ??= {}; saved.properties[EDITOR_KEY].lastSeed = seed.value;
            }
            updates.push({ controller: controllers.get(liveNode(app.rootGraph ?? app.graph, id)), before, seed });
        }
        const result = await original.call(this, number, snapshot, ...args);
        if (result?.prompt_id) for (const { controller, before, seed } of updates) {
            if (!controller || controller.disposed || controller.invalid) continue;
            controller.edit(state => {
                if (JSON.stringify(state.config.seed) === JSON.stringify(before.seed)
                    && (before.profile === 'advanced' || state.config.parameters.allow_overwrite === before.parameters.allow_overwrite)) {
                    state.config.seed = nextSeed(seed);
                }
                state.editor.lastSeed = seed.value;
            });
        }
        return result;
    });
}
