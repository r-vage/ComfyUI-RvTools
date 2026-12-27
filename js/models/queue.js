import { liveNode, queueEntries, saveQueuedConfiguration } from '../shared/execution-scope.js';
import { intercept } from '../shared/submission.js';
import { NODE_ID, SAMPLER_NODE_ID, EDITOR_KEY, clone, canonical, queuedConfiguration, seedAfterAcceptance } from './state.js';
import { parseSamplerConfiguration } from './sampler-state.js';
import { NATIVE_NODE_ID } from './native-bindings.js';

export function hasNativeSeedOverride(output, node) {
    const link = node.inputs.pipe_opt;
    const producer = Array.isArray(link) ? output[link[0]] : null;
    return producer?.class_type === NATIVE_NODE_ID && producer.inputs.seed != null;
}

// One scoped submission hook. It changes only this node's already-built snapshot,
// and advances editor state only after the server accepts the prompt.
export function installQueueHook(api, app, controllers) {
    return intercept(api, 'queuePrompt', original => async function queuePrompt(number, prompt, ...rest) {
        const output = prompt.output;
        const entries = queueEntries(prompt, rest[0], node => [NODE_ID, SAMPLER_NODE_ID].includes(node.class_type) && node.inputs.configuration);
        if (!entries.length) return original.call(this, number, prompt, ...rest);
        const snapshot = clone(prompt);
        const updates = [];
        for (const [id, node] of entries) {
            const sampler = node.class_type === SAMPLER_NODE_ID;
            if (!sampler && hasNativeSeedOverride(output, node)) continue;
            // Pipe values are only known during execution. Leave the local seed
            // policy untouched when the pipe owns settings; the backend resolves
            // and records a local seed only if the pipe has none.
            if (sampler && parseSamplerConfiguration(node.inputs.configuration).usePipe) continue;
            const config = queuedConfiguration(node.inputs.configuration, undefined, sampler ? parseSamplerConfiguration : undefined);
            if (!config.seed) continue;
            const concrete = { ...config, seed: { ...config.seed, policy: 'fixed' } };
            const serialized = canonical(concrete);
            snapshot.output[id].inputs.configuration = serialized;
            const saved = saveQueuedConfiguration(snapshot.workflow, id, serialized);
            if (saved) {
                saved.properties[EDITOR_KEY] ??= {};
                saved.properties[EDITOR_KEY].lastSeed = config.seed.value;
            }
            const controller = controllers.get(liveNode(app.rootGraph ?? app.graph, id));
            updates.push({ controller, before: node.inputs.configuration, seed: config.seed });
        }
        const result = await original.call(this, number, snapshot, ...rest);
        if (result?.prompt_id) {
            for (const { controller, before, seed } of updates) {
                if (controller && !controller.disposed && !controller.invalid) {
                    const unchanged = !controller.state.config.usePipe
                        && canonical(controller.state.config.seed) === canonical(JSON.parse(before).seed);
                    controller.edit(state => {
                        if (unchanged) state.config.seed = seedAfterAcceptance(seed);
                        state.editor.lastSeed = seed.value;
                    });
                }
            }
        }
        return result;
    });
}
