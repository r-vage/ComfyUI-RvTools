/** Per-workflow Smart LM choices. Only Save writes to Creator, never to the loader. */
import { element as el, groupedModelOptions, SearchMenu } from '../panels/panel-controls.js';
import { fetchModelEntry, fetchModelList, fetchModelTasks } from '../llm/metadata.js';
import { onLanguageRegistryChanged } from '../llm/registry-events.js';
import { selectedTasks } from '../llm/task-library.js';
import { button, describe } from './creator-help.js';

const description = 'builtin.scene-description-t2v';

export function writerSettings(config) {
    return {
        writer_mode: config.writer_mode, writer_keep_loaded: config.writer_keep_loaded,
        draft_task: config.draft_task ?? 'auto', analysis_task: config.analysis_task ?? description,
        draft_lm: { ...config.draft_lm }, analysis_lm: { ...config.analysis_lm },
    };
}

function copyLoaderSettings(state, loader) {
    // Copy only the controls Creator owns. Keep per-action overrides and leave the loader untouched.
    for (const settings of [state.draft_lm, state.analysis_lm]) {
        if (!settings.model && loader.model) {
            settings.model = loader.model;
            if (loader.quantization) settings.quantization = loader.quantization;
        }
        for (const key of ['context_size', 'max_tokens']) {
            if (loader[key] != null) settings[key] ??= loader[key];
        }
    }
    if (state.draft_task === 'loader') state.draft_task = loader.task || 'auto';
    state.writer_keep_loaded ??= loader.keep_model_loaded ?? true;
}

function field(name, control, tip) {
    const label = el('label', 'rv-panel-field');
    control.setAttribute('aria-label', name);
    label.append(el('span', '', name), describe(control, tip));
    return label;
}

function choices(items, current, onChange) {
    const select = el('select', 'rv-panel-select');
    for (const [value, name] of items) select.add(new Option(name, value));
    if (!items.some(([id]) => id === current)) select.add(new Option(current + ' (unavailable)', current));
    select.value = current;
    select.onchange = () => onChange(select.value);
    return select;
}

function taskOptions(analysis, tasks, loader, match) {
    const options = [];
    if (!analysis) {
        const name = id => tasks.find(t => t.id === id)?.name ?? id;
        options.push(['auto', 'Match model' + (match ? ' · ' + name(match) : '')]);
        if (loader) {
            const names = selectedTasks(loader, { tasks }).map(name).join(' → ');
            options.push(['loader', 'Smart LM task' + (names ? ' · ' + names : '')]);
        }
    }
    for (const t of tasks) {
        // Scene tasks use sampled video. Drafts require one prompt per shot.
        const scene = ['scene_description', 'scene_motion', 'scene_transfer'].includes(t.handler);
        const draft = (!scene && t.output === 'text' && t.handler !== 'lyric_storyboard' && t.input.text !== 'none')
            || ['h3_scene', 'h3_t2va', 'h3_i2va'].includes(t.handler);
        if (analysis ? scene : draft) options.push([t.id, t.name]);
    }
    return options;
}

function section(role, state, { loader, defaults, models, limits, match, menu, update }) {
    const analysis = role === 'analysis', settings = state[role + '_lm'], taskKey = role + '_task';
    const box = el('section', 'rv-panel-section ct-lm-section');
    box.append(el('strong', '', analysis ? 'Analyze sources' : 'Generate prompts'),
        el('div', 'rv-panel-note', analysis
            ? 'Choose motion for lip-sync, motion with the assigned picture’s appearance, or a full scene description.'
            : 'Uses shot text and assigned pictures. Also used for Generate missing and Draft. Rewrite uses Refine prompt.'));
    const fields = el('div', 'ct-lm-fields'), controls = el('div', 'ct-lm-controls'), budget = el('div', 'ct-lm-budget');
    const note = el('div', 'rv-panel-note');
    fields.append(controls, budget);
    box.append(fields, note);
    for (const [key, name, tip] of [
        ['context_size', 'Context size', 'Token budget for input and response. Some backends manage their own context.'],
        ['max_tokens', 'Max tokens', 'Maximum generated tokens per request. A low limit may cut off a structured response.'],
    ]) {
        const input = el('input');
        Object.assign(input, { type: 'number', step: 1, ...limits[key], value: settings[key] ?? '',
            placeholder: loader ? 'Loader · ' + (loader[key] ?? 'default') : String(defaults[key]) });
        input.oninput = () => {
            if (input.value) settings[key] = input.valueAsNumber;
            else delete settings[key];
        };
        budget.append(field(name, input, tip + (loader ? ' Clear to inherit from Smart LM Loader.' : ' Clear to use the displayed default.')));
    }

    const inherit = loader ? 'Use Smart LM Loader' + (loader.model ? ' · ' + loader.model : '') : 'Choose model…';
    const groups = groupedModelOptions(models.filter(m => !['wd14', 'yolo'].includes(m.backend)
        && m.family !== 'Florence' && (!analysis || m.has_vision)), 'loader');
    let version = 0;
    async function refresh() {
        const current = ++version;
        controls.replaceChildren();
        const model = settings.model || loader?.model;
        const trigger = menu.field(controls, 'Model', settings.model || inherit, [inherit, ...groups], value => {
            if (value === inherit) delete settings.model;
            else settings.model = value;
            delete settings.quantization;
            refresh();
        });
        describe(trigger, 'Choose a model for this operation.' + (loader ? ' Use Smart LM Loader follows the connected model.' : ''));
        box.setAttribute('aria-busy', 'true');
        note.textContent = 'Loading tasks…'; update();
        const entry = model && models.some(m => m.display_name === model) ? await fetchModelEntry(model) : null;
        const tasks = await fetchModelTasks('loader', entry, true);
        if (current !== version || !box.isConnected) return;
        const quants = entry?.quantizations;
        if (settings.model && quants?.length) {
            settings.quantization ??= quants.includes(loader?.quantization) ? loader.quantization : quants[0];
            const select = choices(quants.map(q => [q, q]), settings.quantization, q => { settings.quantization = q; });
            controls.append(field('Quantization', select, 'Choose the weight format for this model.'));
        }
        const options = taskOptions(analysis, tasks, loader, match);
        const task = choices(options, state[taskKey], value => { state[taskKey] = value; explain(); });
        controls.append(field(analysis ? 'Video task' : 'Draft task', task, analysis
            ? 'Use Scene Motion with Target Appearance for movement from video and appearance from each shot’s assigned picture.'
            : 'Match model follows the timeline family.' + (loader ? ' Smart LM task follows the loader’s task selection.' : '')));
        function explain() {
            const id = state[taskKey];
            if (!model) note.textContent = 'Choose a model before using this action.';
            else if (!entry) note.textContent = 'Model unavailable. Check the registry or choose another model.';
            else if (!options.some(([key]) => key === id)) note.textContent = 'Task unavailable for this model. Choose a compatible task.';
            else if (id === 'auto') note.textContent = 'The draft task follows the selected render family.';
            else if (id === 'loader') note.textContent = 'Choose a task on the loader that returns one prompt per shot.';
            else {
                const task = tasks.find(t => t.id === id);
                note.textContent = task?.raw_output && analysis && task.handler === 'scene_transfer'
                    ? 'Raw output uses the assigned picture first, then video frames. Set their roles in the task instructions. The answer becomes the draft.'
                    : task?.raw_output ? 'Raw output uses the model’s answer directly as the draft.'
                    : task?.handler === 'scene_transfer'
                    ? 'Enable Describe on the video. Each shot uses its assigned picture for identity, hair and clothing. No reference gives motion only.'
                    : task?.description ?? '';
            }
        }
        explain();
        box.removeAttribute('aria-busy'); update();
    }
    refresh();
    return box;
}

export function openWriterSetup(form) {
    const dialog = el('dialog', 'rv-panel rv-prompt-dialog ct-lm-dialog');
    dialog.setAttribute('aria-label', 'Smart LM setup');
    const menu = new SearchMenu();
    let state = writerSettings(form.config);
    const content = el('div', 'rv-panel-content'), sections = el('div', 'ct-lm-sections');
    const execution = el('div', 'ct-lm-execution');
    const status = el('div', 'rv-panel-note', 'Reading Smart LM settings…');
    status.setAttribute('role', 'status');
    const actions = el('div', 'ct-lm-actions');
    const save = button('Save', 'Save these choices in this Creator without starting a queue.', () => {
        for (const input of dialog.querySelectorAll('input[type=number]')) if (!input.reportValidity()) return;
        dialog.close();
        form.controller.edit(editor => {
            editor.remember();
            Object.assign(editor.config, state);
        });
    });
    save.disabled = true;
    actions.append(button('Cancel', 'Discard setup changes.', () => dialog.close()), save);
    content.append(el('strong', '', 'Smart LM setup'), execution, status, sections, actions);
    dialog.append(content);
    let generation = 0;
    async function load() {
        const current = ++generation;
        save.disabled = true;
        menu.close();
        const [loader, models] = await Promise.all([form.loaderSettings().catch(() => ({})), fetchModelList()]);
        if (!dialog.open || generation !== current) return;
        const update = () => { save.disabled = !!sections.querySelector('[aria-busy=true]'); };
        const family = form.config.run?.family ?? form.config.planning?.model;
        const { lmLimits: limits, draftTasks, writerDefaults: defaults } = form.controller.spec;
        state.writer_mode ??= loader.model || !defaults ? 'loader' : 'creator';
        const modes = [];
        if (defaults) modes.push(['creator', form.config.studio ? 'Timeline Studio' : 'Timeline Creator']);
        if (loader.model) modes.push(['loader', 'Connected Smart LM Loader']);
        const edits = new Map([[state.writer_mode, state]]);
        function render(mode) {
            menu.close();
            if (!edits.has(mode)) {
                const next = { ...writerSettings(state), writer_mode: mode };
                if (mode === 'creator') copyLoaderSettings(next, loader);
                edits.set(mode, next);
            }
            state = edits.get(mode);
            const local = mode === 'creator';
            const select = choices(modes, mode, render);
            execution.replaceChildren(field('Run Smart LM in', select,
                form.config.studio ? 'Run the selected models inside Studio and return the drafts to the shot editor.' :
                    'Timeline Creator copies the connected model and limits, then returns drafts directly to the shot editor.'));
            if (local && defaults) {
                const keep = el('input');
                keep.type = 'checkbox';
                keep.checked = state.writer_keep_loaded ?? true;
                keep.onchange = () => { state.writer_keep_loaded = keep.checked; };
                execution.append(field('Keep model loaded', keep, 'Reuse the model across shots. Turn off to release memory after each request.'));
            }
            if (local && !defaults || !local && !loader.model) {
                sections.replaceChildren();
                status.textContent = local || !defaults ? 'Restart ComfyUI and reload this page to enable the built-in writer.'
                    : 'Reconnect the Smart LM branch or select Timeline Creator.';
                save.disabled = true;
                return;
            }
            status.textContent = local ? 'Review and apply drafts in Preview and shot editor.'
                : 'Drafts pass through Prompt Review. Blank limits use the connected loader’s values.';
            const context = { loader:local ? null : loader, defaults, models, limits, match:draftTasks[family], menu, update };
            sections.replaceChildren(section('draft', state, context), section('analysis', state, context));
            update();
        }
        render(state.writer_mode);
    }
    const unsubscribe = onLanguageRegistryChanged(load);
    dialog.onclose = () => {
        unsubscribe(); menu.close(); dialog.remove();
        if (form.writerDialog === dialog) form.writerDialog = null;
    };
    dialog.onpointerdown = dialog.onkeydown = event => event.stopPropagation();
    document.body.append(dialog);
    dialog.showModal();
    load();
    return dialog;
}
