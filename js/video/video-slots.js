/** Current clip, output and metadata controls. Copyright (c) 2026 r-vage. Apache-2.0. */
import { button, element } from '../panels/panel-controls.js';
import { createVideoOverlayControls, isVideoOverlay as layer } from './video-overlays.js';
import { block, choices, group, note, numberLabel, numeric, selectField, title, toggle, transition } from './loader-editor.js';

function span(row, info) {
    const [n, d = 1] = String(info?.fps ?? '').split('/').map(Number), rate = n / d;
    if (!Number.isFinite(info?.duration) || !Number.isFinite(rate) || rate <= 0) return null;
    return Math.max(0, Math.min(info.duration - row.start_frame / rate, row.load_cap ? row.load_cap / rate : Infinity));
}

function output(ui, binding, update) {
    const c = binding.config, spec = binding.effects;
    function number(key, label, max, step = 1, min = 0) {
        const linked = binding.connected(key);
        return numeric(label + (linked ? ' · input' : ''), c[key], (value, input) => update({ [key]: value }, input),
            max, step, min, linked);
    }
    const fit = choices({ pad: 'Pad', crop: 'Crop', stretch: 'Stretch' }, c.fit, fit => update({ fit }));
    const styles = Object.fromEntries(spec.style_modes.map(v => [v, title(v)]));
    ui.settings(group('Timing', choices({ source: 'Source', fixed: 'Fixed FPS' }, c.timing_mode, timing_mode => update({ timing_mode })),
        c.timing_mode === 'fixed' ? number('fps', 'FPS', 240, .1, 1) : note('Retain original frame durations, including mixed frame rates.')),
    group('Output size', block('pair', number('width', 'Width', 16384), number('height', 'Height', 16384)), fit,
        note('Zero follows the first enabled sequence clip. Connected values override local settings.')),
    group('Global style', selectField('Style', styles, c.style, style => update({ style })),
        c.style !== 'off' && number('style_strength', 'Style strength', 1, .1),
        !['off', 'cool_desaturated'].includes(c.style) && number('style_period', 'Period · s', 60, .1, .2),
        note(spec.style_tooltip)),
    group('Reference range', note('Connected ranges apply at execution. The local preview uses the slot trims.')));
}

export function videoSlots(ui, binding, actions, refresh) {
    const rows = actions.rows(), row = rows.find(item => item.id === actions.active()) ?? rows[0];
    const included = rows.filter(r => r.enabled && r.file), clips = included.filter(r => !layer(r));
    const duration = r => span(r, r.file && actions.probe(r.file));
    const times = clips.map(duration);
    const layers = included.length - clips.length;
    const label = id => numberLabel(rows.findIndex(r => r.id === id));
    const summary = [`${clips.length} clip${clips.length === 1 ? '' : 's'}`,
        layers && `${layers} layer${layers === 1 ? '' : 's'}`,
        clips.length && !times.includes(null) && `≈ ${times.reduce((a, b) => a + b, 0).toFixed(2)} s`].filter(Boolean).join(' · ');
    ui.sync(rows, row, summary, r => {
        if (layer(r)) return '↳ ' + (rows.some(t => t.id === r.overlay?.target) ? label(r.overlay.target) : '?');
        const seconds = duration(r);
        return (r.mute ? 'Muted ' : '') + (seconds == null ? '' : `${+seconds.toFixed(2)} s`);
    });
    const c = binding.config;
    const dim = key => binding.connected(key) ? (binding.resolved?.[key] ?? 'Input') : c[key] || 'Auto';
    ui.resolution.textContent = `${dim('width')} × ${dim('height')} · ${c.timing_mode === 'source' ? 'Source timing' : dim('fps') + ' fps'}`;
    if (!refresh) {
        const label = ui.form.querySelector('[aria-label="Source trim"] h3 small');
        const length = row && duration(row);
        if (label) label.textContent = length == null ? '' : ' · ≈ ' + length.toFixed(2) + ' s';
        return;
    }
    const spec = binding.effects;
    const global = (values, input) => {
        ui.remember(input);
        binding.setOptions(values);
        actions.changed(!input);
    };
    if (ui.tab === 2) return output(ui, binding, global);
    if (!row?.file) {
        ui.settings(group('Clips', note('Drop videos to add them to the playlist. Empty slots are skipped.'),
            button('Choose video…', 'Choose video', () => actions.choose())));
        return;
    }
    const id = row.id, update = (patch, input) => actions.update(id, patch, input);
    if (ui.tab === 1) {
        ui.settings(layer(row) ? group('Overlay', note('An overlay follows its target without adding a cut.'),
            button('Clip settings →', 'Clip settings', () => ui.show(0))) : ui.blend(row, ['inherit', ...spec.blend_modes], update, true),
        group('Global blend', ...transition(c, spec.blend_modes, spec.blend_tooltips, global),
            note('Used by clips set to Use global blend. Short clips can shorten the fade.')));
        return;
    }
    const info = actions.probe(row.file);
    if (ui.tab === 3) {
        const used = rows.find(r => r.use_metadata), params = info?.parameters;
        ui.settings(group('Generation data', note(used ? 'Data source · ' + label(used.id) + ' · ' + used.file.filename : 'No metadata source selected.'),
            block('line', toggle(row.use_metadata ? '✓ Using this clip' : 'Use metadata', row.use_metadata,
                () => update({ use_metadata: !row.use_metadata }), row.enabled))),
        group(row.file.filename, note(params?.status || info?.error || (info?.loading ? 'Reading metadata…' : 'No generation data found.')),
            params?.data && element('pre', 'details', JSON.stringify(params.data, null, 2))));
        return;
    }
    const overlay = createVideoOverlayControls({
        id, rows: actions.rows, rowFor: () => actions.rows().find(r => r.id === id), spec, update: actions.update,
        chooseMask: () => actions.choose('mask'), clearMask: () => actions.assign(id, null, 'mask'),
    });
    overlay.render();
    const length = duration(row);
    const controls = rows.filter(r => layer(r) && r.overlay?.target === id).map(r =>
        button(`${label(r.id)} · ${r.file?.filename || 'Empty'} →`, 'Edit overlay ' + label(r.id), () => actions.select(r.id)));
    ui.settings(group(label(id) + ' · ' + row.file.filename,
        block('line', toggle(row.enabled ? '✓ Included' : 'Excluded', row.enabled, () => actions.include(id)),
            !layer(row) && toggle(row.mute ? 'Muted' : 'Mute', row.mute, () => update({ mute: !row.mute }))),
        info?.error && note(info.error)),
    group('Clip role', overlay.element),
    group('Source trim', block('pair',
        numeric('Start frame', row.start_frame, (start_frame, input) => update({ start_frame }, input), 2 ** 31 - 1),
        numeric('Load cap', row.load_cap, (load_cap, input) => update({ load_cap }, input), 2 ** 31 - 1)),
    note('Frames start at zero. A cap of 0 keeps all remaining frames.'),
    button('Use full clip', 'Use full clip', () => update({ start_frame: 0, load_cap: 0 }))),
    controls.length && group('Attached layers', ...controls));
    if (length != null) ui.form.querySelector('[aria-label="Source trim"] h3').append(element('small', '', ' · ≈ ' + length.toFixed(2) + ' s'));
}
