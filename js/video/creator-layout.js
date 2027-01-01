/** View state is local to this editor. Only edits go through the configuration widget. */
import { element as el } from '../panels/panel-controls.js';
import { runActions } from '../panels/panel-run.js';
import { button, describe, modeTips, overlay, row } from './creator-help.js';
import { generation, renderSummary } from './creator-planning.js';
import { preprocessing } from './creator-preprocessing.js';
import { assignmentControls, buildButton, sources } from './creator-sources.js';
import { canvasLabel, frameReferences } from './creator-sizing.js';
import { previewPanel } from './creator-preview.js';
import { timeline } from './creator-tracks.js';

const modes = {manual:'Manual', video:'From video', audio:'From audio', story:'Story'};
export const pages = {
    Project: {
        Direction: 'Manual · From video · From audio · Story · Global direction · Global sound · Story brief · Ordered prompts',
        Build: 'Default duration · Target shots · Build timeline · Detect scenes',
        Runs: 'New project · Open run · Load saved run · Resume',
    },
    Sources: {
        Media: 'Images · Footage · Video · Audio · Recordings · Upload · Add · Preview · Reorder · Replace · Remove · Restore slots · In / Out · Apply trim · Reset trim',
        Assignment: 'Image assignment · Assign images · Cycle · In order · Equal time · Manual cuts · Per source clip · New reference',
        Foreground: 'Video preprocessing · Remove background · BiRefNet · Use for analysis · Max resolution · Mask threshold · Mask batch · Device · Precision',
        Guide: 'Prepare motion guide · Processor · Canny · Motion source · Low threshold · High threshold · Guide batch',
    },
    Timing: {
        Cuts: 'Seconds · Shot duration · Cut frame · Move cut · Snap to frames',
        Detection: 'Video uses · Duration · Cuts · Describe · Audio · Detect scenes · Threshold · Gradual transitions · Min frames · Cuts/s · Samples · Sample fps · Manual cuts',
        Audio: 'Master · Timing · Conditioning · Isolate vocals · Soundtrack · Activity · Mismatch · Distribute shots · Search · Fit duration',
        Transitions: 'Default transition · Visual · Blend · Motion · Prior prompt',
    },
    Shots: {
        Editor: 'Shot prompt · Reference · Seconds · Lock · Next draft · Apply · Apply all · Discard',
        'Smart LM': 'Setup · Loader · Keep model loaded · Model · Quantization · Draft task · Video task · Context size · Max tokens · Draft · Rewrite · Restore · Analyze shot · Analyze sources · Analyze changed · Generate prompts · Generate missing',
        Transition: 'Transition override · Visual · Blend · Motion · Prior prompt',
        Saved: 'Saved render prompts',
    },
    Render: {
        Settings: 'Render family · Size · Aspect · Resolution · Width · Height · Reference fit · Image guidance · H3 shots',
        Advanced: 'Advanced planning · H3 capacity · Opening warmup · Guide opening early · Remove opening flash · Max group · Later warmup · WAN context · WAN overlap',
        Motion: 'Source motion · Guide · Reference footage · Prepared control video · Pose · Depth · Outlines · Strength · Max part · Audio mode · Control patch · H3 prompt template · LTX Control LoRA',
        Parts: 'Calculate parts · Render summary · Report · Restart',
    },
};

export function card(title, ...children) {
    const section = el('section', 'ct-card');
    section.append(el('strong', 'ct-title', title), ...children);
    return section;
}

export function toggle(name, active, change, tip) {
    const b = button(name, tip, change);
    b.setAttribute('aria-pressed', String(!!active));
    return b;
}

export function action(form, label, name, tip) {
    return button(label, tip, () => form.run(name));
}

function available(form, page) {
    const model = form.config.planning.model;
    if (page === 'Motion' || page === 'Guide') return !!form.controller.spec.planning.guides[model];
    if (page === 'Advanced') return model.includes('H3') || model.startsWith('WAN');
    if (page === 'Saved') return !!form.config.run;
    return true;
}

function find(form) {
    const dialog = overlay(form, 'Find control');
    const input = el('input'), list = el('div', 'ct-find');
    input.type = 'search';
    input.placeholder = 'Search settings, tracks or actions…';
    input.setAttribute('aria-label', 'Find a control');
    dialog.append(input, list);
    function search() {
        const query = input.value.toLowerCase().trim();
        list.replaceChildren();
        const match = text => query.split(/\s+/).every(word => text.toLowerCase().includes(word));
        const add = (title, items, jump) => {
            if (!match(title + ' ' + items)) return;
            const b = button(title, items, () => { dialog.close(); jump(); });
            b.append(el('span', '', items));
            list.append(b);
        };
        for (const [tab, group] of Object.entries(pages)) {
            for (const [page, fields] of Object.entries(group)) {
                let items = fields;
                if (page === 'Settings') items += ' · ' + Object.keys(form.controller.spec.planning.fps).join(' · ');
                if (page === 'Guide') items += ' · ' + Object.keys(form.controller.spec.preprocessing?.processors ?? {}).join(' · ');
                add(tab + ' → ' + page, items, () => {
                    if (!available(form, page)) {
                        if (page === 'Saved') return form.open('Project', 'Runs');
                        form.open('Render', 'Settings');
                        form.status.textContent = page === 'Advanced' ? 'Select an H3 or WAN family for advanced planning.'
                            : 'Select a guided family such as H3 video to video for motion controls.';
                        return;
                    }
                    form.open(tab, page);
                    if (page === 'Smart LM' && /loader|quantization|model|task|context|max tokens|setup/.test(query)) return form.setupWriter();
                    const field = [...form.body.querySelectorAll('[aria-label]')].find(n => query && match(n.getAttribute('aria-label')));
                    if (field) {
                        const details = field.closest('details');
                        if (details) details.open = true;
                        field.scrollIntoView({block:'nearest'});
                        field.focus({preventScroll:true});
                    } else if (page === 'Guide') form.status.textContent = 'Enable Prepare motion guide and choose a compatible guide and processor.';
                    else if (page === 'Foreground') form.status.textContent = 'Enable Remove background to adjust the foreground mask.';
                    else if (page === 'Advanced') form.status.textContent = 'H3 controls capacity and shot grouping. WAN InfiniteTalk offers overlap.';
                    else if (page === 'Settings' && /width|height/.test(query)) form.status.textContent = 'Choose a custom aspect or resolution to set width and height.';
                    else if (page === 'Media') form.status.textContent = 'Select a source to see its preview and trim controls.';
                    else if (page === 'Direction' && form.config.mode !== 'story') form.status.textContent = 'Choose Story to reveal the story brief and ordered prompts.';
                });
            }
        }
        for (const [title, fields, selector] of [
            ['Timeline', 'Edit shot · Add shot · Duplicate · Move earlier · Move later · Delete · Split · Merge', '.ct-edit'],
            ['Zoom', 'Timeline zoom · Fit', '.ct-zoom'],
            ['Tracks', 'Footage · References · Prompts · Audio · Transitions · Render parts', '.ct-tracks-button'],
            ['Player', 'Preview source · Timeline edit · Original footage · Foreground · Motion guide · Saved guide · Assigned reference', '.ct-monitor select'],
            ['Transport', 'Play · Pause · Pin edit · Previous shot · Next shot · Scrub by frame', '.ct-transport .ct-primary'],
            ['Queue', 'Build preview · Rebuild preview · Stop · Pause for review · Continue to workflow', '.ct-stop'],
            ['Help', 'Quick guide', '.ct-help-button'],
        ]) add(title, fields, () => {
            const target = form.shell.querySelector(selector);
            if (title === 'Tracks' || title === 'Help') target.click();
            else target.focus();
        });
        if (!list.childElementCount) list.append(el('span', 'ct-hint', 'Try a shorter search.'));
    }
    input.oninput = search;
    input.onkeydown = e => {
        if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); list.querySelector('button')?.click(); }
    };
    search();
    dialog.showModal();
    input.focus();
}

function help(form) {
    const dialog = overlay(form, 'Video Timeline Creator');
    for (const [title, text] of [
        ['Start', 'Drop media in Sources or connect Creator Inputs. Choose a mode under Project, then Build timeline. When you change the image list, build again to apply the new order. For a saved run, choose Resume in Storage and use Project → Runs → Open run.'],
        ['Review', 'Drag the ruler to seek and shot edges to move cuts. Pin edit keeps the selected prompt and reference in place as you browse. Play uses local media. Build preview queues Creator and its inputs to prepare the movie with sound.'],
        ['Draft', 'Set up Smart LM under Shots. Review suggestions in Editor before applying them. Locked prompts are skipped.'],
        ['Render', 'Choose the matching preset on Smart Model Loader. Calculate parts shows the plan. Pause for review stops a changed queue at Creator once. Queue again unchanged or use Continue to send the workflow through.'],
    ]) dialog.append(card(title, el('span', '', text)));
    dialog.showModal();
}

// Keep the same widget, video, scroll containers and event handlers in both views.
function move(parent, shell) {
    if (parent.moveBefore && parent.isConnected && shell.isConnected) parent.moveBefore(shell, null);
    else parent.append(shell);
}

export function collapse(form) {
    const dialog = form.dialog;
    if (!dialog) return;
    form.dialog = null;
    form.sizes.close();
    move(form.root, form.shell);
    dialog.close();
    dialog.remove();
    syncExpand(form);
}

export function expand(form) {
    if (form.dialog) return collapse(form);
    form.sizes.close();
    const dialog = form.dialog = el('dialog', 'ct-expanded');
    dialog.setAttribute('aria-label', form.config.studio ? 'Expanded Video Timeline Studio' : 'Expanded Video Timeline Creator');
    dialog.onclose = () => { if (form.dialog === dialog) collapse(form); };
    dialog.onwheel = event => event.stopPropagation();
    dialog.onclick = event => { if (event.target === dialog) collapse(form); };
    form.root.append(dialog);
    move(dialog, form.shell);
    syncExpand(form);
    dialog.showModal();
    form.shell.focus({preventScroll:true});
}

function syncExpand(form) {
    form.expandButton.textContent = form.dialog ? '×  Close' : '⤢  Expand';
    form.expandButton.setAttribute('aria-label', form.dialog ? 'Close editor' : 'Expand editor');
}

function header(form) {
    const c = form.config;
    const top = el('header', 'ct-bar ct-line');
    const meta = [c.planning.model, canvasLabel(form), form.fps + ' fps', c.run && 'Saved run'].filter(Boolean).join(' · ');
    const title = el('span', 'ct-meta', meta);
    title.title = meta;
    const guide = button('?', 'How to use the editor.', () => help(form), 'Help');
    guide.className = 'ct-help-button';
    top.append(el('span', 'ct-mark', 'VT'), el('strong', 'ct-brand', 'Video Timeline Creator'),
        el('span', 'ct-tag', modes[c.mode]), title, el('span', 'ct-grow'),
        button('Find control', 'Find a setting or command.', () => find(form)), guide);
    for (const [label, back] of [['Undo',true], ['Redo',false]]) {
        const b = button(label, back ? 'Reverse the last timeline edit.' : 'Reapply the edit you undid.',
            () => form.edit(state => state.travel(back), true, false));
        b.disabled = !form.controller.state[back ? 'undo' : 'redo'].length;
        top.append(b);
    }
    form.expandButton = button('', 'Switch between the node and the expanded editor.', () => expand(form));
    syncExpand(form);
    top.append(form.expandButton);
    return top;
}

function footer(form) {
    const bar = el('footer', 'ct-line');
    const actions = runActions(form.controller, {stop:true, playText:'Build preview', playLabel:'Build preview',
        playTooltip:'Queue Creator and its inputs to build the preview. Downstream generation stays idle.'});
    const [preview, stop] = actions.children;
    describe(preview, preview.title);
    preview.className = 'ct-primary';
    stop.className = 'ct-stop';
    stop.textContent = 'Pause for review';
    stop.setAttribute('aria-label', stop.textContent);
    describe(stop, 'Pause once after a change. Queue again unchanged to continue downstream.');
    const go = button('Continue ↗', 'Submit the full workflow once with this edit. Pause for review keeps its setting.',
        () => form.run('continue'), 'Queue this edit for rendering once');
    go.className = 'ct-continue';
    go.disabled = !form.config.shots.length || !!form.config.pending_images;
    const parts = action(form, 'Calculate parts', 'parts', 'Plan the timeline without loading models or sampling.');
    parts.disabled = !!form.config.pending_images;
    if (form.config.pending_images && !form.config.shots.length) preview.disabled = true;
    form.status = el('div', 'ct-status');
    form.status.setAttribute('role','status');
    bar.append(preview, parts, form.status, stop, go);
    form.showStatus();
    return bar;
}

export function timelineSource(form) {
    const c = form.config;
    const tips = c.studio ? { ...modeTips,
        story: 'Set the shot length and target below. Write the brief and optional list in Prompts → Global direction.' } : modeTips;
    const modesBar = row(...Object.entries(modes).map(([id, name]) =>
        toggle(name, c.mode === id, () => form.edit(() => { c.mode = id; c.explicit_mode = true; }), tips[id])));
    modesBar.classList.add('ct-modes');
    return card('Timeline source', modesBar, el('span','ct-hint',tips[c.mode]));
}

export function sharedDirections(form) {
    const c = form.config;
    return card('Shared prompts', form.text(c,'direction','Global direction','Shared camera, style or subject…'),
        form.text(c,'sound','Global sound','Ambience, dialogue or effects…'));
}

export function project(form, page) {
    const c = form.config;
    if (page === 'Direction') {
        const items = [timelineSource(form), sharedDirections(form)];
        if (c.mode === 'story') items.push(card('Story', form.text(c,'brief','Story brief'),
            form.text(c,'storyboard','Ordered prompts','One shot per line'),
            el('span','ct-hint','Click Build timeline before using Smart LM. Each line becomes a shot prompt.'),
            buildButton(form)));
        return [...items, form.link('Project','Build','Build options →')];
    }
    if (page === 'Build') return [
        card('Build · ' + modes[c.mode], form.number(c,'duration','Default (s)', .01, .001),
            form.number(c,'count','Target shots', c.studio || c.count === -1 ? -1 : 1, 1, 4096),
            row(buildButton(form), form.detectButton())),
        card('Other settings', form.link('Timing','Detection','Scene detection'), form.link('Timing','Audio','Timing and audio'),
            form.link('Shots','Smart LM','Smart LM setup and batch actions')),
    ];
    const run = c.run;
    return [card(run ? 'Saved run' : 'Current project',
        el('span','ct-hint', run ? run.family + ' · ' + run.completed + ' completed parts. Recorded settings are locked.'
            : 'Connect Load Video Run to Creator Inputs and choose Resume in Storage to open a saved timeline.'),
        row(button('New project','Clear this edit and keep generation settings. Undo restores the previous edit.', () => form.newProject()),
            action(form,'Open run','open','Replace this edit with the timeline from the selected saved run.'))),
        form.link('Render','Parts','Inspect render parts →')];
}

export function fields(form, tab, page) {
    if (tab === 'Project') return project(form, page);
    if (tab === 'Timing') return form.timing(page);
    if (tab === 'Shots') return form.inspector(page);
    if (tab === 'Sources') {
        if (page === 'Media') return [sources(form)];
        if (page === 'Assignment') return [card('Reference assignment',assignmentControls(form)),
            form.row ? card('Shot ' + (form.index+1), form.reference()) : form.link('Shots','Editor','Add a shot →')];
        return [preprocessing(form, page), page === 'Guide' ? form.link('Render','Motion','Change source motion →')
            : available(form,'Guide') ? form.link('Sources','Guide','Prepare motion guide →') : form.link('Render','Settings','Choose a guided render family →')];
    }
    if (page === 'Parts') return [form.ui.report ? renderSummary(form) :
        card('Render summary',el('span','ct-hint','Use Calculate parts for the current plan and frame counts.'))];
    return [generation(form, page)];
}

export function showPage(form) {
    form.textSizes.disconnect();
    const {body, tab, active} = form;
    const pagesHere = Object.keys(pages[tab]).filter(page => available(form, page));
    if (!pagesHere.includes(active[tab])) active[tab] = pagesHere[0];
    const page = active[tab];
    function tabs(parent, names, current, select) {
        parent.replaceChildren(...names.map(name => toggle(name, name === current, () => select(name), 'Show ' + name + ' controls.')));
    }
    tabs(form.tabs, Object.keys(pages), tab, name => form.open(name));
    tabs(form.subs, pagesHere, page, name => form.open(tab, name));
    const key = tab + '.' + page;
    body.dataset.page = key;
    body.replaceChildren(...fields(form, tab, page));
    form.controller.numbers.sync();
    body.scrollTop = form.scrolls.get(key) ?? 0;
    for (const strip of body.querySelectorAll('.ct-slots')) strip.scrollLeft = form.scrolls.get(strip.dataset.kind) ?? 0;
}

export function renderLayout(form) {
    if (!form.shell) {
        form.shell = el('div','ct-shell');
        form.shell.tabIndex = -1;
        form.shell.onkeydown = e => {
            if (e.defaultPrevented || e.isComposing || e.ctrlKey || e.metaKey || e.altKey ||
                e.target.closest('input,textarea,select,button,video,summary,[contenteditable]')) return;
            if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
                e.preventDefault(); form.stepShot(e.key === 'ArrowLeft' ? -1 : 1);
            } else if (e.code === 'Space') { e.preventDefault(); form.play(); }
        };
    }
    if (!form.dialog && form.shell.parentElement !== form.root) form.root.replaceChildren(form.shell);
    frameReferences(form);
    const rail = el('aside','ct-rail'), work = el('div','ct-work');
    form.tabs = el('nav','ct-tabs');
    form.subs = el('nav','ct-subs');
    form.body = el('div','ct-body');
    rail.append(form.tabs, form.subs, form.body);
    work.append(rail, previewPanel(form));
    form.shell.replaceChildren(header(form), work, timeline(form), footer(form));
    showPage(form);
}
