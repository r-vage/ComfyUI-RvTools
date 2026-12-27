/** Small controls shared by the embedded and expanded Studio. */
import { element, button } from '../../panels/panel-controls.js';
import { seedControls } from '../../panels/panel-seed-controls.js';
import { SeedState, nextSeed } from '../../panels/panel-seed.js';

export const num = n => String(n).padStart(2, '0');
export const text = (value, css = '') => element('span', css, value);
export function box(css, ...children) {
    const el = element('div', css);
    el.append(...children.filter(Boolean));
    return el;
}
export function action(label, click, css = '', title = label, pressed) {
    const control = button(label, title, click);
    control.className = css;
    if (pressed != null) control.setAttribute('aria-pressed', String(pressed));
    return control;
}
export function section(name, ...children) {
    return box('block', element('h3', '', name), ...children);
}
export function image(src, alt = '') {
    const img = element('img');
    img.src = src;
    img.alt = alt;
    img.draggable = false;
    return img;
}

// Keep the published decimal string in the project. Seed shortcuts and history
// belong to the workflow editor, keyed by stable shot ID rather than position.
function seedState(form, row) {
    const saved = form.editor.seeds?.[row.id ?? 'base'];
    const state = new SeedState();
    state.config = { seed: { value: row.seed, policy: saved?.policy ?? 'fixed' } };
    state.editor = { lastSeed: saved?.lastSeed ?? row.takes?.at(-1)?.seed };
    return state;
}

export function seedRow(form, row = form.config) {
    const host = box('seed'), state = seedState(form, row);
    seedControls(host, {
        state,
        edit(fn, render = true) {
            form.edit(({editor}) => {
                fn(state);
                const seed = state.config.seed;
                row.seed = seed.value;
                (editor.seeds ??= {})[row.id ?? 'base'] = { policy:seed.policy, lastSeed:state.editor.lastSeed };
            }, render);
        },
    }, row.id ? 'Shot seed' : 'Base seed');
    return host;
}

export function submission(form, request) {
    const {action, target} = request;
    const config = structuredClone(form.config), used = {};
    let rows = [];
    if (['plan','portrait','restore','extract','front','rear','match'].includes(action)) rows = [config];
    if (action === 'generate') rows = config.shots.filter(row => row.selected);
    if (action === 'retake') rows = config.shots.filter(row => row.id === target);
    // Resume reuses the already frozen seeds of the unfinished take.
    for (const row of rows) {
        const state = seedState(form,row), seed = state.config.seed;
        if (!state.validSeed(seed.value)) throw Error('Enter a valid unsigned 64-bit seed.');
        if (seed.policy === 'random') row.seed = state.randomSeed();
        else if (seed.value === state.editor.lastSeed) row.seed = nextSeed(seed).value;
        used[row.id ?? 'base'] = {policy:seed.policy, lastSeed:row.seed};
    }
    return {config, used};
}
