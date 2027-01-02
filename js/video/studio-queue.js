/** ComfyUI validates even lazy model links before Studio can choose its inputs. */
import { queueEntries } from '../shared/execution-scope.js';

export const STUDIO = 'Video Timeline Studio (Pipe) [RvTools]';
const inputsId = 'Video Timeline Studio Inputs [RvTools]';
const modelKeys = ['model_pipe', 'patched_model', 'model_2_pipe', 'patched_model_2', 'audio_vae', 'infinitetalk_patch', 'audio_encoder'];
const savedActions = new Set(['list', 'load_project', 'open', 'watch', 'restore', 'pick', 'remove_take', 'clear_takes', 'refresh', 'output']);

// Mirror _images_archived before validation and seed hooks visit the generator.
function imagesArchived(config, action) {
    if (['build', 'capture', 'assign_images', 'detect'].includes(action)) return false;
    const connected = [config.media, config.pending_images].filter(Array.isArray).flat()
        .filter(row => row?.kind === 'image' && row.binding);
    return connected.length > 0 && connected.every(row => row.file && row.storage === 'output');
}

// Mirrors second_stage_schedule. A nonempty range always samples at full denoise.
function samplesSecondStage(sampler) {
    if (!sampler?.two_stage) return false;
    const { second_start: start = 4, second_end: end = 8, second_denoise: denoise = 1 } = sampler;
    return start !== end || (start > 0 && denoise > 0);
}

export function studioSubmission(prompt, options, renderInputs) {
    const studios = queueEntries(prompt, options, node => node.class_type === STUDIO && Array.isArray(node.inputs?.pipe));
    if (!studios.length) return prompt;
    const output = { ...prompt.output };
    const needed = new Map();
    for (const [id, node] of studios) {
        const [source] = node.inputs.pipe;
        let config;
        try { config = JSON.parse(node.inputs.configuration); }
        catch { return prompt; } // Leave validation of malformed widgets to the backend.
        const action = config?.action ?? 'output';
        const render = action === 'resume' || action === 'retake';
        const saved = !!config?.studio?.path;
        const unlock = action === 'clear_takes' ||
            (action === 'remove_take' && config.operation?.part === 1 && !config.operation.replacement);
        const reconnect = unlock && config?.run?.source_guidance &&
            config.original_media?.some(m => m.binding === 'video:0' && !m.file);
        if (!render && !reconnect && (saved || savedActions.has(action))) {
            const inputs = { ...node.inputs };
            delete inputs.pipe;
            output[id] = { ...node, inputs };
            continue;
        }
        if (output[source]?.class_type !== inputsId) continue;
        // Union all active consumers of one Inputs node. Keep unknown render paths intact.
        const keep = needed.get(source) ?? new Set();
        const family = config?.run?.family ?? config?.planning?.model;
        const sampler = config?.studio?.sampler;
        const stage = samplesSecondStage(sampler) ? 'two_stage' : 'single';
        const path = render && renderInputs?.(id)?.[family];
        const models = new Set(render ? path?.[stage] ?? modelKeys : []);
        for (const [selector, sockets] of Object.entries(path?.selectors ?? {})) {
            if ((sampler?.[selector] ?? path.connected) !== path.connected)
                for (const socket of sockets) models.delete(socket);
        }
        if (reconnect) keep.add('reference_video');
        for (const key of Object.keys(output[source].inputs)) {
            if (action === 'project_folder' && key !== 'folder_pipe') continue;
            if (key === 'images' && imagesArchived(config, action)) continue;
            if (modelKeys.includes(key) ? models.has(key) : !saved) keep.add(key);
        }
        needed.set(source, keep);
    }
    for (const [id, keep] of needed) {
        const inputs = Object.fromEntries(Object.entries(output[id].inputs).filter(([key]) => keep.has(key)));
        output[id] = { ...output[id], inputs };
    }
    return { ...prompt, output };
}
