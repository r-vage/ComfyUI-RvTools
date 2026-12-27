/** Video descriptions and motion guides share the same optional subject extraction. */
import { element as el } from '../panels/panel-controls.js';
import { button, describe, row } from './creator-help.js';
import { clone } from './creator-state.js';

function processorFields(form, p, fields) {
    const controls = row();
    for (const [key, spec] of Object.entries(fields)) {
        const label = el('label'), name = key.replaceAll('_', ' ');
        const input = el(spec.options ? 'select' : 'input');
        const value = p.processors[p.processor]?.[key] ?? spec.default;
        if (spec.options) {
            for (const item of spec.options) input.add(new Option(String(item), String(item)));
            if (!spec.options.includes(value)) input.add(new Option(value + ' (missing)', String(value)));
            input.value = String(value);
        } else if (spec.type === 'BOOLEAN') {
            input.type = 'checkbox'; input.checked = !!value;
        } else if (spec.type === 'STRING') {
            input.type = 'text'; input.value = value ?? '';
        } else {
            input.type = 'number';
            input.step = spec.type === 'INT' ? 1 : 'any';
            if (spec.min != null) input.min = spec.min;
            if (spec.max != null) input.max = spec.max;
            input.value = value ?? '';
            input.required = true;
        }
        input.onchange = () => {
            if (!input.reportValidity()) { input.value = value ?? ''; return; }
            form.edit(() => {
                const values = p.processors[p.processor] ??= {};
                values[key] = spec.options ? spec.options[input.selectedIndex] : input.type === 'checkbox'
                    ? input.checked : input.type === 'number' ? input.valueAsNumber : input.value;
            });
        };
        input.setAttribute('aria-label', name);
        label.append(el('span', '', name), describe(input, spec.tooltip || 'Adjust ' + name + ' for ' + p.processor + '.'));
        controls.append(label);
    }
    return controls;
}

export function preprocessing(form, page) {
    const { preprocessing: spec } = form.controller.spec;
    const c = form.config, p = c.preprocess ?? clone(spec.defaults), family = c.planning?.model;
    const box = el('div', 'ct-stack');
    const toggle = (key, name, tip) => {
        const control = button(name, tip, () => form.edit(() => {
            c.preprocess = p;
            p[key] = !p[key];
            if (key === 'remove_background' && !p[key]) p.motion_source = 'Automatic';
        }));
        control.setAttribute('aria-pressed', p[key]);
        return control;
    };
    const foreground = page === 'Foreground';
    if (foreground) {
        const mask = row(toggle('remove_background', 'Remove background',
            'Use BiRefNet to put the subject on black. Cuts, timing and embedded audio always come from the original.'));
        box.append(mask);
        if (p.remove_background) {
            mask.append(form.choice(p, 'model', 'BiRefNet', spec.models, 'Missing weights download on the first foreground request.'),
                toggle('analyze_foreground', 'Use for analysis',
                    'Send the foreground to Smart LM. Switch off to analyze the original video instead.'));
            box.append(row(form.number(p, 'max_resolution', 'Max resolution', 0, 1, 16384),
                form.number(p, 'mask_threshold', 'Mask threshold', 0, .001, 1),
                form.number(p, 'frames_per_batch', 'Mask batch', 1, 1, 64),
                form.choice(p, 'device', 'Device', spec.devices),
                form.choice(p, 'precision', 'Precision', ['float32', 'float16'])));
            box.append(el('span', 'ct-hint', !c.video.describe ? 'Video descriptions are off. Analysis uses the assigned pictures.'
                : 'For lip-sync, choose Scene Motion Analysis in Smart LM setup to omit the setting and mouth movement.'));
        }
    } else {
        const mode = c.planning.motion[family].guide;
        const guide = row(toggle('prepare_guide', 'Prepare motion guide',
            'Build the selected guide in Creator for preview and rendering. Leave off to use the normal processing branch.'));
        box.append(guide);
        if (p.prepare_guide && mode !== 'Prepared control video') {
            guide.append(form.choice(p, 'motion_source', 'Motion source',
                p.remove_background ? ['Automatic', 'Original', 'Foreground'] : ['Automatic', 'Original']));
            if (family !== 'WAN SCAIL Preview' && mode !== 'Reference footage') {
                guide.append(form.choice(p, 'processor', 'Processor', ['Automatic', ...Object.keys(spec.processors)]));
                if (Object.hasOwn(spec.processors, p.processor)) box.append(processorFields(form, p, spec.processors[p.processor]));
            }
            if (mode !== 'Reference footage') guide.append(form.number(p, 'guide_batch', 'Guide batch', 1, 1, 64));
            box.append(el('span', 'ct-hint', 'Automatic uses the foreground when enabled. Choose the guide type in Source motion.'));
        } else if (p.prepare_guide) {
            box.append(el('span', 'ct-hint', 'Prepared control video uses the supplied control frames directly.'));
        }
    }
    if (c.run) for (const input of box.querySelectorAll('input,select,button')) {
        input.disabled = true;
        describe(input, 'A saved run keeps its recorded motion source. Start a new project to change preprocessing.');
    }
    return form.section(foreground ? 'Foreground extraction' : 'Guide preparation', box,
        'Choose a preview source above the player to review processing.');
}
