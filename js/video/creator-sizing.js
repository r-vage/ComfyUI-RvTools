/** Video presets use the same size menu and pixel budgets as both PIPE panels. */
import { element as el } from '../panels/panel-controls.js';
import { aspectChoices, resolutionChoices } from '../panels/panel-size-menu.js';
import { presetDimensions } from '../panels/panel-sizing.js';
import { describe, fieldTips } from './creator-help.js';

// Keep version-one workflows editable while the backend still has the old schema.
const legacy = {
    aspects: { '1:1': [1, 1], '16:9': [16, 9], '4:3': [4, 3], '9:16': [9, 16], '3:4': [3, 4] },
    resolutions: {},
};

const source = c => c.media.find(m => m.width && m.height && !m.missing);

export function canvasKey(c) {
    const first = source(c);
    return JSON.stringify([c.run?.revision, c.resolution, c.aspect, c.width, c.height, first?.width, first?.height]);
}

export function canvasLabel(form) {
    const { config: c, ui, controller } = form;
    if (ui.width && ui.canvasKey === canvasKey(c)) return ui.width + ' × ' + ui.height;
    if (c.run) return c.run.width + ' × ' + c.run.height;
    if (c.resolution === 'custom' && c.aspect === 'inherit') return c.width + ' × ' + c.height;
    const spec = controller.spec.sizing, preset = spec?.resolutions[c.resolution];
    if (!preset) return '';
    let ratio = spec.aspects[c.aspect];
    if (c.aspect === 'custom') ratio = [c.width, c.height];
    if (c.aspect === 'inherit' || c.aspect === 'auto') {
        const visual = source(c);
        if (c.aspect === 'inherit' && !ui.input_size && controller.node.inputs?.some(i => i.name === 'pipe' && i.link != null)) return '';
        ratio = visual ? [visual.width, visual.height] : [4, 3];
        if (c.aspect === 'inherit' && ui.input_size?.every(Boolean)) ratio = ui.input_size;
    }
    if (!ratio) return '';
    const { width, height } = presetDimensions(preset, ratio, 32);
    return Math.max(width, height) > 8192 ? 'Exceeds 8192 px per edge' : width + ' × ' + height;
}

export function videoSize(form) {
    const c = form.config, spec = form.controller.spec.sizing ?? legacy;
    const row = el('div', 'ct-line ct-size');
    row.append(el('strong', '', 'Video size'));
    const choose = (key, name, auto, choices) => {
        const { trigger } = form.sizes.field(row, {
            key, name, value: c[key],
            choices: [{ value: 'inherit', label: 'Inherit', group: 'General' },
                { value: 'auto', label: auto, group: 'General' }, ...choices],
            change: value => {
                if (value === c[key]) return;
                form.edit(() => { c[key] = value; });
                form.root.querySelector('.ct-size [data-field="' + key + '"]')?.focus({ preventScroll: true });
            },
        });
        describe(trigger, fieldTips[key]);
    };
    choose('aspect', 'Aspect', 'Auto', aspectChoices(spec));
    choose('resolution', 'Resolution', 'Auto · 480 px', resolutionChoices(spec));
    if (c.resolution === 'custom' || c.aspect === 'custom') {
        row.append(form.number(c, 'width', 'Width', 16, 1, 8192), form.number(c, 'height', 'Height', 16, 1, 8192));
    }
    const model = c.planning?.model;
    const variableSize = model === 'H3 video to video' || (model?.includes('H3') && c.planning.guidance === 'Active reference');
    if (form.controller.spec.referenceFit && !variableSize) {
        const fit = form.choice(c, 'image_fit', 'Reference fit', form.controller.spec.referenceFit, fieldTips.image_fit, 'legacy');
        fit.classList.add('ct-reference-fit');
        row.append(fit);
    }
    row.append(el('span', 'ct-dimensions', canvasLabel(form) || 'Size shown after the next queue'));
    return row;
}
