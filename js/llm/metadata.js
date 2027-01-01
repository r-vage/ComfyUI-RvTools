import { api } from '../comfy/index.js';
import { onLanguageRegistryChanged } from './registry-events.js';
import { showRvToolsToast } from '../shared/notifications.js';

// Pack-local request sharing. Entries are shared only while pending; task and
// model lists retain their existing successful-result cache until refresh.
let generation = 0;
const pending = new Map();
const cached = new Map();

export function invalidateMetadata() {
    generation++;
    pending.clear();
    cached.clear();
}

export function expireMetadataCache() {
    // Let existing callers finish, but a manual refresh needs a fresh request.
    pending.clear();
    cached.clear();
}

async function request(path, fallback, cache = false) {
    if (cache && cached.has(path)) return cached.get(path);
    if (pending.has(path)) return pending.get(path);
    const started = generation;
    const promise = (async () => {
        try {
            const response = await api.fetchApi(path);
            if (!response.ok) throw new Error(`Metadata request failed (HTTP ${response.status}).`);
            const value = await response.json();
            if (started !== generation) return fallback;
            if (cache && pending.get(path) === promise) cached.set(path, value);
            return value;
        } catch (error) {
            if (started === generation) showRvToolsToast('Could not refresh model information', error, 'warn');
            return fallback;
        }
    })();
    pending.set(path, promise);
    try { return await promise; }
    finally { if (pending.get(path) === promise) pending.delete(path); }
}

export function fetchModelEntry(name) {
    return name ? request(`/rvtools/llm/model_entry?name=${encodeURIComponent(name)}`, null) : Promise.resolve(null);
}

export function fetchTaskList(hasVision, family = '') {
    const familyQuery = family ? `&family=${encodeURIComponent(family)}` : '';
    return request(`/rvtools/llm/task_list?has_vision=${hasVision}${familyQuery}`, [], true);
}

// Native settings helpers share the same editable task catalog as the panels.
export async function fetchModelTasks(kind, entry, details = false) {
    if (['wd14', 'yolo'].includes(entry?.backend)) return [];
    const data = await request(`/rvtools/llm/tasks?kind=${kind}&model=${encodeURIComponent(entry?.display_name ?? '')}`, { tasks: [] });
    const tasks = data.tasks.filter(task => !task.issue);
    return details ? tasks : tasks.map(task => task.name);
}

export function fetchModelList() { return request('/rvtools/llm/model_list', [], true); }
export function fetchDetectionModelList() { return request('/rvtools/llm/detection/model_list', []); }

onLanguageRegistryChanged(invalidateMetadata);
