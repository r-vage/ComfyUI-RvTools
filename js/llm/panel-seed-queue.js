import { intercept } from '../shared/submission.js';
/** Resolve local/input seeds for structured panels only on queue submission. */
import { nextSeed, randomSeed, validSeed } from '../panels/panel-seed.js';
import { liveNode, queueEntries, saveQueuedConfiguration, registerLocalSeedInput } from '../shared/execution-scope.js';

const clone = value => JSON.parse(JSON.stringify(value));

// Resolve the queued graph, including pipes reached through promoted
// subgraph inputs. A settings-only pipe still needs a local seed.
const PIPE_DETECTION = 'Smart Detection (Pipe) [RvTools]';
function hasExternalSeed(node, output) {
    const seen = new Set();
    while (node && !seen.has(node)) {
        seen.add(node);
        if (node.inputs.seed_input != null) return true;
        const link = node.class_type === PIPE_DETECTION ? node.inputs.pipe : node.inputs.pipe_opt;
        if (!Array.isArray(link)) return false;
        node = output[link[0]];
        if (node?.class_type === 'Smart LM Settings [RvTools]' || node?.class_type === 'Smart Detection Settings [RvTools]') return false;
        // A routed pipe can select its own input at execution time.
        if (node?.class_type !== 'Smart LM Prompt Pipe [RvTools]' && node?.class_type !== 'Smart Detection Prompt Pipe [RvTools]') return true;
    }
    return false;
}

export function installSeedQueueHook(api, app, controllers, { nodeId, editorKey, usesSeed = () => true }, random = randomSeed) {
    const unregister = registerLocalSeedInput(nodeId, usesSeed);
    const remove = intercept(api, 'queuePrompt', original => async function queuePrompt(number, prompt, ...args) {
        const entries = queueEntries(prompt, args[0], node => node.class_type === nodeId);
        if (!entries.length) return original.call(this, number, prompt, ...args);
        const snapshot = clone(prompt), updates = [];
        for (const [id, node] of entries) {
            const config = JSON.parse(node.inputs.configuration), before = clone(config.seed);
            if (!usesSeed(config)) continue;
            if (config.seed.source !== 'local' && (nodeId === 'Smart LM Loader [RvTools]' || nodeId === PIPE_DETECTION
                ? hasExternalSeed(node, prompt.output) : node.inputs.seed_input != null)) continue;
            if (!validSeed(config.seed.value) || !['fixed', 'random', 'increment', 'decrement'].includes(config.seed.policy)) throw Error('Enter a valid unsigned 64-bit seed.');
            const seed = { ...config.seed, source: 'local', value: config.seed.policy === 'random' ? random() : config.seed.value };
            config.seed = { ...seed, policy: 'fixed' };
            const raw = JSON.stringify(config); snapshot.output[id].inputs.configuration = raw;
            delete snapshot.output[id].inputs.seed_input;
            const saved = saveQueuedConfiguration(snapshot.workflow, id, raw);
            if (saved) {
                saved.properties[editorKey] ??= {};
                saved.properties[editorKey].lastSeed = seed.value;
            }
            // A temporarily unseeded input pipe must still accept an external seed on the next run.
            if (nodeId === PIPE_DETECTION) seed.source = before.source;
            updates.push({ controller: controllers.get(liveNode(app.rootGraph ?? app.graph, id)), before, seed });
        }
        const result = await original.call(this, number, snapshot, ...args);
        if (result?.prompt_id) for (const { controller, before, seed } of updates) {
            if (!controller || controller.disposed || controller.invalid) continue;
            const update = state => {
                if (JSON.stringify(state.config.seed) === JSON.stringify(before)) state.config.seed = nextSeed(seed);
                state.editor.lastSeed = seed.value;
            };
            if (controller.editQueuedSeed) controller.editQueuedSeed(update);
            else controller.edit(update);
        }
        return result;
    });
    return () => { remove(); unregister(); };
}
