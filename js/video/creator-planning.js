/** Render-family controls share the editor's undo history and versioned document. */
import { element as el } from '../panels/panel-controls.js';
import { openH3TemplateEditor } from './h3-guidance-template.js';
import { button, describe } from './creator-help.js';
import { videoSize } from './creator-sizing.js';

function chooseModel(form, spec) {
    const select = el('select');
    for (const model of Object.keys(spec.fps)) select.add(new Option(model, model));
    select.value = form.config.planning.model;
    select.setAttribute('aria-label', 'Render family');
    describe(select, 'Select the planning rules and frame rate here. Choose a matching preset on Smart Model Loader.');
    select.onchange = () => form.edit(state => {
        const c = state.config;
        c.planning.model = select.value;
        c.video.motion = !!spec.guides[select.value];
        delete c.fps;
        delete c.parts;
    });
    return select;
}

function motionControls(form, spec, model) {
    const motion = form.config.planning.motion[model], row = el('div', 'ct-line');
    const h3 = model === 'H3 video to video';
    const reference = h3 && ['Automatic', 'Reference footage', 'Motion outlines'].includes(motion.guide);
    row.append(form.choice(motion, 'guide', 'Guide', spec.guides[model]),
        form.number(motion, 'part_seconds', 'Max part (s)', .05, .05, 60));
    if (!reference) row.append(form.number(motion, 'strength', 'Strength', .01, .01, 10));
    if (spec.audioModels.includes(model)) row.append(form.choice(motion, 'audio_mode', 'Audio mode', spec.audioModes));
    if (h3) {
        if (!reference) row.append(form.choice(motion, 'h3_patch', 'Control patch', spec.patches));
        row.append(button('Edit H3 prompt template', 'Review the shared Ref2VA instructions for new video-to-video runs.', () => {
            if (!form.template?.open) form.template = openH3TemplateEditor(form.controller.node, motion);
        }));
    }
    if (model === 'LTX Union Control') row.append(form.choice(motion, 'ltx_lora', 'Control LoRA', spec.loras));
    return form.section('Source motion', row, 'Use the trimmed footage for motion. Optional processed footage connects to Video Loop Start.');
}

export function generation(form, page) {
    const { planning: spec } = form.controller.spec;
    const { planning, run } = form.config;
    const box = el('div', 'ct-stack ct-generation'), row = el('div', 'ct-line');
    const model = planning.model, h3 = model.includes('H3'), guided = !!spec.guides[model];
    if (page === 'Settings') {
        row.className = 'ct-card';
        row.append(el('strong', 'ct-title', 'Render family'), chooseModel(form, spec));
        const size = videoSize(form);
        size.className = 'ct-card ct-size';
        box.append(row, size);
        row.append(el('span', 'ct-rate', spec.fps[model] + ' fps'));
        if (h3 && !guided) row.append(form.choice(planning, 'guidance', 'Image guidance', spec.guidance));
        if (h3) row.append(form.choice(planning, 'shot_mode', 'H3 shots', spec.shotModes));
        if (run) row.append(el('span', 'ct-hint', 'Using saved render settings'));
        else row.append(el('span', 'ct-hint', 'Choose the matching preset on Smart Model Loader.'));
    } else if (page === 'Motion') {
        box.append(motionControls(form, spec, model));
    } else {
        const extra = el('div', 'ct-line');
        if (h3) {
            extra.append(form.number(planning, 'h3_capacity', 'H3 capacity', 124, 17, 362),
                form.number(planning, 'opening_warmup', 'Opening warmup (s)', 0, .1, 10));
            if (!guided && planning.guidance !== 'Active reference' && planning.opening_warmup > 0) {
                if (model === 'H3 lip-sync' && planning.opening_warmup * spec.fps[model] >= 3) {
                    const guide = form.check(form.config, 'guide_opening', 'Guide opening early',
                        'Ask H3 to establish the pose one third into warmup, up to 1 s. The first part gets one timing cue unless it already has timestamps or a part prompt override. Changing this restarts a saved run at part 1.');
                    guide.classList.add('ct-opening-option');
                    extra.append(guide);
                }
                const flash = form.check(form.config, 'remove_opening_flash', 'Remove opening flash',
                    'If the first 1–3 frames still match the input after warmup and then jump, hold the first settled frame over them. Audio and shot times stay fixed. Changing this restarts a saved run at part 1.', true);
                flash.classList.add('ct-opening-option');
                extra.append(flash);
            }
            if (planning.shot_mode === 'Group timed shots') {
                extra.append(form.number(planning, 'max_group_seconds', 'Max group (s)', .05, .01, 15));
            }
        }
        if (model.startsWith('WAN')) extra.append(form.number(planning, 'wan_context', 'WAN context', 5, 4, 4097));
        if (model === 'WAN InfiniteTalk') extra.append(form.number(planning, 'wan_overlap', 'WAN overlap', 1, 1, 33));
        if (h3 || model === 'WAN InfiniteTalk') extra.append(form.number(planning, 'warmup', 'Later warmup (s)', 0, .1, 10));
        box.append(form.section('Advanced planning', extra,
            'Control render capacity, grouping and hidden warmup. These settings preserve the edited duration.'));
    }
    if (run) {
        for (const input of box.querySelectorAll('input,select,button')) {
            if (input.closest('.ct-reference-fit, .ct-opening-option')) continue;
            input.disabled = true;
            describe(input, 'This setting comes from the saved run. Select New run and New project to change it.');
        }
    }
    if (page === 'Motion') box.append(form.link('Sources','Guide','Prepare motion guide →'));
    if (page === 'Settings' && guided) row.append(form.link('Render','Motion','Source motion →'));
    return box;
}

export function renderSummary(form) {
    const { frames, report, fps } = form.ui;
    const parts = form.config.parts ?? [];
    const text = el('div', 'ct-saved', report);
    const summary = form.section('Render summary', text, 'Open the planning report. Calculate parts again after editing.');
    summary.classList.add('ct-summary');
    const labels = [form.config.planning.model, Number((frames / fps).toFixed(3)) + ' s',
        frames + ' frames', fps + ' fps', parts.length === 1 ? '1 part' : parts.length + ' parts'];
    const restart = form.config.run?.restart;
    if (restart) labels.push('Regenerate from part ' + restart);
    summary.firstElementChild.append(el('span', 'ct-summary-info', labels.join('  ·  ')));
    return summary;
}
