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
const pipeLink = controller => controller.node.inputs?.find(i => i.name === 'pipe')?.link;

function canvasKey(c, controller) {
    const first = source(c);
    return JSON.stringify([pipeLink(controller), c.run?.revision, c.resolution, c.aspect, c.width, c.height, first?.width, first?.height]);
}

// Save the input size in the editor only. A different connection needs a new queue.
export function rememberCanvas({ controller, ui }) {
    const link = pipeLink(controller);
    ui.canvasKey = canvasKey(ui.state, controller);
    if (link != null && ui.input_size) controller.state.editor.inputSize = { link, size: ui.input_size };
    else delete controller.state.editor.inputSize;
}

// Version-one size overrides use Python's round-to-even on the 32 px grid.
function align(value) {
    const units = value / 32;
    const rounded = units % 2 === .5 ? Math.floor(units) : Math.round(units);
    return Math.min(8192, Math.max(32, rounded * 32));
}

function canvasDimensions({ config: c, ui, controller }) {
    if (ui.width && ui.canvasKey === canvasKey(c, controller)) return ui;
    if (c.run) return c.run;
    if (c.resolution === 'custom' && c.aspect === 'inherit') return c;
    const spec = controller.spec.sizing ?? legacy, preset = spec.resolutions[c.resolution];
    const visual = source(c), link = pipeLink(controller), last = controller.state.editor.inputSize;
    const input = link != null && last?.link === link && Array.isArray(last.size) ? last.size : c.studio?.input_size;
    if (link != null && !input && (c.resolution === 'inherit' || (preset && c.aspect === 'inherit'))) return;
    let ratio = c.aspect === 'custom' ? [c.width, c.height] : spec.aspects[c.aspect];
    if (preset) {
        if (c.aspect === 'inherit' || c.aspect === 'auto') {
            ratio = visual ? [visual.width, visual.height] : [4, 3];
            if (c.aspect === 'inherit' && input?.[0] && input[1]) ratio = input;
        }
        return ratio && presetDimensions(preset, ratio, 32);
    }
    // Match creator_media.dimensions between queues, including manual aspect changes.
    const original = visual ?? c;
    let { width, height } = original;
    if (c.resolution === 'inherit') {
        if (!input && !visual) return;
        width = input?.[0] || width;
        height = input?.[1] || height;
        if (c.aspect === 'inherit') return { width, height };
    } else if (c.resolution === 'custom') {
        width = c.width; height = c.height;
    } else if (c.resolution === 'auto') {
        const scale = 480 / Math.min(width, height);
        width *= scale; height *= scale;
    }
    if (c.aspect === 'auto') ratio = [original.width, original.height];
    if (ratio) width = height * ratio[0] / ratio[1];
    return { width: align(width), height: align(height) };
}

export function canvasLabel(form) {
    const { width, height } = canvasDimensions(form) ?? {};
    if (!width || !height) return '';
    return Math.max(width, height) > 8192 ? 'Exceeds 8192 px per edge' : width + ' × ' + height;
}

function variableSize({ planning }) {
    return planning?.model === 'H3 video to video';
}

export function frameReferences(form) {
    const { width, height } = canvasDimensions(form) ?? {};
    const framed = width > 0 && height > 0 && Math.max(width, height) <= 8192;
    form.shell.classList.toggle('ct-framed', framed);
    if (!framed) return;
    const crop = form.config.image_fit === 'crop' && !variableSize(form.config);
    form.shell.style.setProperty('--ct-frame-ratio', width / height);
    form.shell.style.setProperty('--ct-reference-fit', crop ? 'cover' : 'contain');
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
    if (form.controller.spec.referenceFit && !variableSize(c)) {
        const fit = form.choice(c, 'image_fit', 'Reference fit', form.controller.spec.referenceFit, fieldTips.image_fit, 'legacy');
        fit.classList.add('ct-reference-fit');
        row.append(fit);
    }
    row.append(el('span', 'ct-dimensions', canvasLabel(form) || 'Size shown after the next queue'));
    if (c.studio) {
        const { width, height } = canvasDimensions(form) ?? {};
        const model = c.planning.model;
        if (model === 'Native Wan 2.2 5B' && width * height < 832 * 480) {
            row.append(el('span', 'ct-hint', 'Small Wan 5B renders can show streaks or broken frames. Try 832 × 480 or 480 × 832.'));
        } else if (model.includes('H3') && width * height < 512 * 288) {
            row.append(el('span', 'ct-hint', 'For a quick H3 test, try 512 × 288 or 288 × 512 to reduce color artifacts.'));
        }
    }
    return row;
}
