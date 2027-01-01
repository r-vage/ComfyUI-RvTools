/** The document contains source references and times only. History and decoded previews are session-local. */
import { uuid } from '../shared/uuid.js';

export const ID = 'Video Timeline Creator (Pipe) [RvTools]';
export const WIDGET = 'RVTOOLS_TIMELINE_CREATOR';
export const clone = value => JSON.parse(JSON.stringify(value));
export const uid = () => uuid();
export const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
export const times = shots => shots.reduce((t, s) => { t.push(t.at(-1) + s.duration); return t; }, [0]);
export const blank = (duration, image = null) => ({
    id: uid(), duration, image, manual_image: false, origin: 'manual', prompt: '', original: '', locked: false,
});

// Workflows and checkpoints may predate a family or just one of its controls.
export function planningWithDefaults(spec, saved) {
    const defaults = clone(spec.defaults);
    for (const [family, motion] of Object.entries(defaults.motion)) {
        Object.assign(motion, saved?.motion?.[family]);
    }
    return { ...defaults, ...saved, motion: defaults.motion };
}

// Only the edit sent downstream needs another stop. Pending drafts, shot locks,
// writer setup, preview navigation and calculated part metadata do not change it.
export function renderKey(c) {
    return JSON.stringify([c.run?.revision, c.planning, c.preprocess, c.resolution, c.aspect, c.image_fit, c.width, c.height,
        c.guide_opening ?? false, c.remove_opening_flash ?? true,
        c.media, c.removed, c.video.audio, c.video.motion, c.audio.master, c.audio.fit, c.audio.soundtrack,
        c.audio.conditioning_audio, c.audio.timing_audio, c.audio.activity_audio, c.direction, c.sound,
        c.transition, c.shots.map(s => [s.id, s.duration, s.origin, s.image, s.prompt, s.transition])]);
}

export class CreatorState {
    constructor(raw, spec, editor = {}) {
        this.config = typeof raw === 'string' ? JSON.parse(raw) : clone(raw);
        if (this.config?.version !== 1 || !Array.isArray(this.config.shots) || !Array.isArray(this.config.media)) {
            throw Error('Expected timeline version 1.');
        }
        // Submission commands must never replay when reopening an embedded workflow.
        for (const key of ['action', 'request', 'selected', 'reviewed']) delete this.config[key];
        if (this.config.preprocess && spec?.preprocessing) {
            this.config.preprocess = { ...clone(spec.preprocessing.defaults), ...this.config.preprocess };
        }
        if (spec?.planning) this.config.planning = planningWithDefaults(spec.planning, this.config.planning);
        this.config.draft_task ??= 'auto';
        this.config.audio.switch ??= 'Even spacing';
        this.config.audio.search ??= 1.5;
        this.editor = clone(editor);
        this.undo = []; this.redo = [];
        // History entries for one project share its latest disk identity.
        // This reference stays out of workflow serialization.
        this.historyProject = {};
    }
    value() { return JSON.stringify(this.config); }
    get imageSources() {
        return this.config.pending_images ?? this.config.media.filter(m => m.kind === 'image');
    }
    editImages(edit) {
        const c = this.config;
        // Keep the live references available to the player until a build succeeds.
        const live = c.media.filter(m => m.kind === 'image');
        const images = clone(c.pending_images ?? live);
        edit(images);
        if (JSON.stringify(images) === JSON.stringify(live)) delete c.pending_images;
        else c.pending_images = images;
    }
    remember() {
        this.undo.push({ value: this.value(), project: this.historyProject });
        if (this.undo.length > 50) this.undo.shift();
        this.redo.length = 0;
    }
    travel(back) {
        const [from, to] = back ? [this.undo, this.redo] : [this.redo, this.undo];
        if (!from.length) return;
        to.push({ value: this.value(), project: this.historyProject });
        const { value, project } = from.pop();
        this.historyProject = project;
        this.config = JSON.parse(value);
    }
    moveBoundary(i, at) {
        const shots = this.config.shots, t = times(shots);
        if (i <= 0 || i >= shots.length || at <= t[i - 1] || at >= t[i + 1]) return;
        shots[i - 1].duration = at - t[i - 1];
        shots[i].duration = t[i + 1] - at;
        shots[i].origin = 'manual';
        this.config.detection.manual = '';
        this.config.automatic = false;
    }
    change(action, i, at) {
        const c = this.config, rows = c.shots, row = rows[i], next = rows[i + 1];
        if (action === 'add') {
            const shared = c.media.filter(m => m.kind === 'image' && !m.shot_only);
            const source = shared.find(m => m.id === row?.image) ?? shared[0];
            rows.splice(i + 1, 0, blank(c.duration, source?.id));
            i++;
        } else if (action === 'split' && row) {
            const offset = at - times(rows)[i];
            if (offset <= 0 || offset >= row.duration) return i;
            rows.splice(i + 1, 0, { ...clone(row), id: uid(), origin: 'manual', duration: row.duration - offset });
            delete row.transition;
            row.duration = offset; i++;
        } else if (action === 'merge' && next && !row.locked && !next.locked) {
            row.duration += next.duration;
            if (row.prompt !== next.prompt) row.prompt = [row.prompt, next.prompt].filter(Boolean).join('\n');
            row.transition = next.transition;
            rows.splice(i + 1, 1);
        } else if (action === 'duplicate' && row) {
            rows.splice(i + 1, 0, { ...clone(row), id: uid(), origin: 'manual' }); i++;
        } else if (action === 'delete' && row) {
            rows.splice(i, 1);
            if (!rows.length) delete c.tail_trim;
        } else if (action === 'left' || action === 'right') {
            const target = i + (action === 'left' ? -1 : 1);
            if (row && rows[target]) { rows.splice(target, 0, rows.splice(i, 1)[0]); i = target; }
        }
        c.automatic = false;
        return Math.min(i, rows.length - 1);
    }
    remove(item, sources) {
        const c = this.config;
        const index = sources.findIndex(m => m.id === item.id);
        if (index < 0) return;
        sources.splice(index, 1);
        if (item.kind === 'image') {
            const child = sources.findIndex(m => m.end_for === item.id);
            if (child >= 0) sources.splice(child, 1);
            return;
        }
        if (item.binding) c.removed.push(item.binding);
        for (const [k, v] of Object.entries(c.audio)) if (v === item.id) c.audio[k] = k === 'master' ? 'auto' : 'inherit';
    }
}
