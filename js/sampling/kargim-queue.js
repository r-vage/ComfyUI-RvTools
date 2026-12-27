/** Native Kargim queue controls, adapted to the RvTools submission dispatcher. */
import { liveNode, queueEntries } from '../shared/execution-scope.js';
import { intercept } from '../shared/submission.js';
import { MAX_SEED, randomSeed, validSeed } from '../panels/panel-seed.js';
import { NODE_ID as SEED_ID } from '../widgets/seed-state.js';
import { cloneWorkflowJson, findWorkflowNode } from '../widgets/seed-utils.js';

export const KARGIM_ID = 'KSampler (Kargim) [RvTools]';
const SEED_WIDGET_INDEX = 9;
const MAX_WIDGET_SEED = BigInt(Number.MAX_SAFE_INTEGER);
export const randomKargimSeed = () => Number(BigInt(randomSeed()) & MAX_WIDGET_SEED);

function resolveShortcut(value, last) {
    if (['-1', '-2', '-3'].includes(value)) value = Number(value);
    if (value === -1) return randomKargimSeed();
    if (value !== -2 && value !== -3) return value;
    if (last == null) return randomKargimSeed();
    const max = BigInt(last) > MAX_WIDGET_SEED ? MAX_SEED : MAX_WIDGET_SEED;
    return widgetSeed(String((BigInt(last) + (value === -2 ? 1n : -1n)) & max));
}

// Keep a large wired INT exact in JSON and when recalled into the numeric widget.
function widgetSeed(value) {
    if (Number.isSafeInteger(value) && value >= 0) return value;
    if (!validSeed(value)) return null;
    return BigInt(value) <= MAX_WIDGET_SEED ? Number(value) : value;
}

// ComfyUI already flattened reroutes, virtual links and subgraph boundaries in
// the API prompt. Read fixed producer snapshots without drawing a second
// random value. The backend reports outputs that only exist at execution time.
function linkedSeed(output, link) {
    const seen = new Set();
    while (Array.isArray(link)) {
        const [id, slot] = link, source = output[id];
        if (seen.has(id) || !source) return null;
        seen.add(id);
        if (slot !== 0) return null;
        if (source.class_type === SEED_ID) {
            let seed;
            try { seed = JSON.parse(source.inputs.configuration).seed; } catch { return null; }
            return seed?.policy === 'fixed' ? widgetSeed(seed.value) : null;
        }
        if (source.class_type === 'Seed (rgthree)') return widgetSeed(source.inputs.seed);
        if (source.class_type !== 'PrimitiveInt') return null;
        link = source.inputs.value;
    }
    return widgetSeed(link);
}

function saveSeed(workflow, item) {
    const saved = findWorkflowNode(workflow, item.id);
    if (!saved || item.seed == null) return;
    if (saved.widgets_values?.length > SEED_WIDGET_INDEX) saved.widgets_values[SEED_WIDGET_INDEX] = item.seed;
    if (saved.widgets_values_named) saved.widgets_values_named.seed = item.seed;
}

export function installKargimQueue(api, app, controls) {
    let submitting = Promise.resolve();
    const root = () => app.rootGraph ?? app.graph;
    const executed = ({ detail }) => {
        const seed = widgetSeed(detail?.output?.rvtools_seed?.at(-1));
        if (seed == null) return;
        const state = controls.get(liveNode(root(), String(detail.display_node ?? detail.node)));
        if (!state) return;
        // A fast or cached execution can finish before POST /prompt returns.
        state.executed = { id: detail.prompt_id, seed };
        if (state.queuedId === detail.prompt_id) state.remember(seed);
    };
    api.addEventListener('executed', executed);

    const remove = intercept(api, 'queuePrompt', original => function queue(number, prompt, ...args) {
        const entries = queueEntries(prompt, args[0], entry => entry.class_type === KARGIM_ID);
        if (!entries.length) return original.call(this, number, prompt, ...args);
        // Workflow metadata can contain reactive proxies. Copy its wire format
        // so inspecting, saving or resubmitting the editor still sees the shortcut.
        const snapshot = cloneWorkflowJson(prompt);
        const currentGraph = root();
        const graph = snapshot.workflow?.id && currentGraph?.id !== snapshot.workflow.id ? null : currentGraph;
        const submit = async () => {
            const updates = [], unresolved = [];
            for (const [id] of entries) {
                const node = liveNode(graph, id), state = controls.get(node);
                const inputs = snapshot.output[id].inputs;
                let seed;
                if (Array.isArray(inputs.seed)) {
                    seed = linkedSeed(snapshot.output, inputs.seed);
                } else {
                    seed = resolveShortcut(inputs.seed, state?.last);
                    inputs.seed = seed;
                }
                const item = { id, seed, state };
                saveSeed(snapshot.workflow, item);
                // A pipe can replace any local shortcut. Only the server knows
                // which seed was used when the override is enabled or linked.
                const deferred = inputs.pipe != null && !!inputs.allow_overwrite && !Array.isArray(inputs.seed);
                if (state) updates.push(deferred ? { state, seed: null } : item);
                if (Array.isArray(inputs.seed) && seed == null) unresolved.push(item);
            }
            // An installed rgthree Seed resolves its random value in this event.
            // Subscribe after its live nodes, for this submission only, and use
            // the value its handler actually chose. Never advance the producer.
            const events = unresolved.length ? globalThis.rgthree : null;
            const afterProducers = ({ detail }) => {
                if (detail.workflow !== snapshot.workflow) return;
                for (const item of unresolved) {
                    const input = detail.output?.[item.id]?.inputs.seed;
                    if (!Array.isArray(input)) continue;
                    item.seed = linkedSeed(detail.output, input);
                    saveSeed(detail.workflow, item);
                }
            };
            let result;
            events?.addEventListener?.('comfy-api-queue-prompt-before', afterProducers);
            try { result = await original.call(this, number, snapshot, ...args); }
            finally { events?.removeEventListener?.('comfy-api-queue-prompt-before', afterProducers); }
            if (result?.prompt_id) for (const { state, seed } of updates) {
                state.queuedId = result.prompt_id;
                const effective = state.executed?.id === result.prompt_id ? state.executed.seed : seed;
                if (effective != null) state.remember(effective);
            }
            return result;
        };
        // Two concurrent submissions must advance from the last accepted seed.
        const result = submitting.then(submit);
        submitting = result.catch(() => {});
        return result;
    });
    return () => {
        remove();
        api.removeEventListener('executed', executed);
    };
}
