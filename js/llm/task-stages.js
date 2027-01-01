/** Per-task overrides. Keep unsaved fields when switching modes and send only edited keys. */
import { button, element } from '../panels/panel-controls.js';

export function stageEditor(parent, catalog, draft, user, markDirty) {
    const original = draft.handler, initial = draft.stages ?? {};
    const edits = new Map();
    const isSeries = () => ['image_story', 'image_narrative'].includes(draft.handler);
    const keys = () => {
        const saved = catalog.tasks.find(task => task.id === draft.id);
        const kind = draft.handler === original ? saved?.stage_set ?? original : draft.handler;
        return catalog.stage_sets?.[kind] ?? [];
    };
    let mode = draft.series_mode ?? 'planned';
    function refresh() {
        parent.replaceChildren();
        const active = keys();
        parent.hidden = !!draft.raw_output || !active.length;
        if (parent.hidden) return;
        if (isSeries()) {
            const label = element('label', 'rv-panel-field', 'Series mode');
            const select = element('select');
            select.setAttribute('aria-label', 'Series mode');
            select.add(new Option('Planned · shared subject and outline', 'planned'));
            select.add(new Option('Simple · one request per picture', 'simple'));
            select.value = mode;
            select.onchange = () => {
                mode = select.value;
                markDirty();
                refresh();
                parent.querySelector('select').focus();
            };
            label.append(select);
            parent.append(label, element('div', 'rv-panel-note', mode === 'simple'
                ? 'Skip the shared subject and outline. Use each cue directly. Portrait, outfit and scene sources remain available.'
                : 'Use a shared subject for a series and plan missing scenes. The user template wraps only the picture requests.'));
        }
        parent.append(element('strong', '', 'Prompt stages'), element('div', 'rv-panel-note',
            'Expand a stage to edit its instructions. Insert a field at the cursor with a placeholder button. Reset restores the bundled text when saved.'));
        const groups = new Map();
        for (const key of active) {
            if (isSeries() && (mode === 'simple' ? ['subject', 'outline', 'continuity', 'picture', 'single'].includes(key) : key === 'simple')) continue;
            const field = catalog.stage_fields[key];
            const base = field[draft.handler] ?? field.default;
            if (!groups.has(field.group)) {
                const details = element('details', 'rv-task-group');
                const body = element('div', 'rv-panel-content');
                details.append(element('summary', 'rv-panel-group-title', field.group), body);
                groups.set(field.group, body);
                parent.append(details);
            }
            const group = groups.get(field.group);
            const heading = element('div', 'rv-task-stage-heading');
            const input = element('textarea');
            input.setAttribute('aria-label', field.label);
            input.value = (edits.has(key) ? edits.get(key) : initial[key]) ?? base;
            input.rows = Math.max(3, Math.min(7, Math.ceil(input.value.length / 85) + 1));
            const reset = button('Reset', 'Reset ' + field.label, () => {
                input.value = base;
                input.oninput();
                input.focus();
            });
            heading.append(element('span', '', field.label), reset);
            group.append(heading, input);
            const preview = element('pre', 'rv-task-stage-preview');
            function update() {
                reset.disabled = input.value === base;
                preview.textContent = input.value.replace(/\{([a-zA-Z_][a-zA-Z_0-9]*)\}/g,
                    (slot, name) => name === 'prompt' && user ? user : slot);
            }
            input.oninput = () => {
                edits.set(key, input.value === base ? null : input.value);
                markDirty();
                update();
            };
            if (field.slots?.length) {
                const controls = element('div', 'rv-task-stage-vars');
                for (const name of field.slots) {
                    const slot = '{' + name + '}';
                    const insert = button(slot, 'Insert ' + slot + ' in ' + field.label, () => {
                        input.setRangeText(slot, input.selectionStart, input.selectionEnd, 'end');
                        input.oninput();
                        input.focus();
                    });
                    controls.append(insert);
                }
                group.append(controls);
                if (field.required?.length) group.append(element('div', 'rv-panel-note',
                    'Keep ' + field.required.map(name => '{' + name + '}').join(' and ') + ' in this message.'));
                const show = element('details', 'rv-task-group');
                show.append(element('summary', 'rv-panel-note', 'Preview with current prompt · generated values stay in braces'), preview);
                group.append(show);
            }
            update();
        }
    }
    function collect(changes) {
        const diff = {};
        for (const key of keys()) {
            if (edits.has(key) && edits.get(key) !== (initial[key] ?? null)) diff[key] = edits.get(key);
        }
        if (Object.keys(diff).length) changes.stages = diff;
        if (isSeries() && mode !== (draft.series_mode ?? 'planned')) changes.series_mode = mode;
    }
    refresh();
    return { refresh, collect };
}
