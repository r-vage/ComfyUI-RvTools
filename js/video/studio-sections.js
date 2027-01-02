/** Five task groups sit on top of the same editing controls as Timeline Creator. */
import { element as el } from '../panels/panel-controls.js';
import { seedControls } from '../panels/panel-seed-controls.js';
import { SeedState } from '../panels/panel-seed.js';
import { button, describe, overlay, row } from './creator-help.js';
import { card, fields, pages, project, sharedDirections, timelineSource } from './creator-layout.js';
import { h3TemplateButton, motionAudioMode } from './creator-planning.js';
import { preprocessing } from './creator-preprocessing.js';
import { canvasLabel } from './creator-sizing.js';
import { buildButton } from './creator-sources.js';
import { preparedSlot, showMotionRate } from './studio-media.js';

const lipSync = 'The Subject sings to the provided source audio. Lip movement follows the supplied audio at its current position; during instrumental passages or silence let the lips rest naturally.';
const h3Performance = 'Preserve the identity, hairstyle, clothing, setting and lighting of the assigned picture. Take the framing, pose and movement from the shot description. Follow the audio across camera cuts without restarting the phrase. The audio takes priority over described mouth positions.';
const noSound = 'overall_soundscape: N/A\n\nnon_diegetic_music: N/A';
const tips = {
    'Refresh takes':
        'Reload the saved take list, thumbnails and source tracks after reopening a workflow. Keep your draft edits.',
    'Reset part edits':
        'Clear the draft seed and grouped prompt overrides for all parts. Saved takes and shot prompts stay in place. Undo restores the draft.',
    'New project': 'Clear the draft and keep your planning and sampler settings. Existing runs stay on disk.',
    'Branch project':
        'Start a separate draft with the saved sources. You can reset its timeline or change the model and size. The original takes stay on disk.',
    'Restore cut': 'Undo a take removal or a change to the picked cut. Studio backs up the current cut first.',
    'Restore previous cut':
        'Restore the previous selection of takes. This also keeps a backup of the current selection.',
    'Save project':
        'Save the current edit, sources and settings in the project folder. Works before the first render. Saving a renamed draft creates a separate copy.',
    'Lip sync': 'Add singing and natural lip rest instructions once. H3 lip-sync also keeps the picture’s subject and setting while following the shot’s framing and movement. Edit the text to suit the recording.',
    'N/A': 'Set both H3 sound fields to N/A. Keep the routed soundtrack or silence. Undo restores the previous Global sound text.',
    'Show output cut':
        'Watch the selected takes together with the delivery soundtrack. This does not start finishing.',
    'Edit grouped prompt':
        'Inspect the exact text sent to the model for this part. Replace it or rebuild from shot prompts.',
    'Smart LM': 'Review the model, tasks and batch actions for generating shot drafts.',
};
export const hint = text => el('span', 'ct-hint', text);
export const label = (name, control) => {
    const field = el('label');
    field.append(el('span', '', name), control);
    control.setAttribute('aria-label', name);
    return field;
};
const btn = (name, action, cls = '') => {
    const b = button(name, tips[name] || 'Open ' + name + ' in this editor.', action);
    if (cls) b.className = cls;
    return b;
};

function storyCounts(form, section) {
    const c = form.config;
    const target = section.querySelector('[aria-label="Target shots"]');
    const status = hint('');
    const field = target ?? section.querySelector('[data-field="storyboard"]') ?? section.querySelector('textarea');
    field.closest('label').after(status);
    status.classList.add('vs-story-count');
    status.setAttribute('role', 'status');
    const originalTip = target?.title;
    const pictures = new Set(form.referenceMode === 'Text to video' ? [] :
        c.media.filter(m => m.kind === 'image' && !m.missing).map(m => m.id));
    function refresh() {
        const lines = c.mode === 'story' ? c.storyboard || '' : '';
        const prompts = lines.split(/\r\n?|\n/).filter(line => line.trim()).length;
        const cuts = c.detection.manual.split(',').filter(time => time.trim()).length;
        status.hidden = !cuts && c.mode !== 'story';
        if (target) {
            // Keep the manual target in the configuration for a return to cuts-first planning.
            target.readOnly = prompts > 0;
            if (prompts) target.value = prompts;
            const tip = prompts ? 'Inherited from Ordered prompts. Clear the list to use the manual target again.' : originalTip;
            describe(target, tip);
            target.closest('label').title = tip;
        }
        const messages = [];
        if (prompts) messages.push('Target set by ' + prompts + ' ordered prompt' + (prompts === 1 ? '' : 's'));
        if (cuts) messages.push(cuts + ' manual cut' + (cuts === 1 ? '' : 's') + ' → ' + (cuts + 1) + ' shots');
        const extra = cuts >= prompts && (c.shots.length !== cuts + 1 ||
            c.shots.slice(prompts).some(s => !s.prompt.trim() && !pictures.has(s.image)));
        const tooFew = cuts > 0 && cuts + 1 < prompts;
        if (!prompts) messages.push(c.mode === 'story'
            ? 'Build without a list to write each shot yourself or use Smart LM → Generate prompts.'
            : 'Build the timeline first, then use Smart LM → Analyze sources and review the drafts.');
        else {
            if (c.count > prompts) messages.push('Using the list instead of the saved target of ' + c.count + '.');
            if (extra) messages.push('Check extra shots for a prompt or reference image before rendering.');
            else if (tooFew) messages.push('Enter ' + (prompts - 1) + ' cuts or clear them for even spacing.');
        }
        status.classList.toggle('ct-redo', prompts > 0 && (c.count > prompts || extra || tooFew));
        status.textContent = messages.join(' · ');
    }
    if (!target) section.addEventListener('input', refresh);
    refresh();
}

function sharedPrompts(form) {
    const c = form.config;
    const prompts = sharedDirections(form);
    function setText(key, text) {
        const edited = 'edited_' + key;
        if (c[key] === text && c[edited]) return;
        form.edit(() => {
            c[key] = text;
            c[edited] = true;
        });
    }
    const clear = key => button('Clear', 'Clear Global ' + key + '. Undo restores the previous text.',
        () => setText(key, ''), 'Clear global ' + key);
    const sync = btn('Lip sync', () => {
        const lines = c.planning.model === 'H3 lip-sync' ? [lipSync, h3Performance] : [lipSync];
        const missing = lines.filter(line => !c.direction.includes(line));
        if (missing.length) setText('direction', [c.direction.trimEnd(), ...missing].filter(Boolean).join('\n'));
    });
    prompts.lastElementChild.before(row(sync, clear('direction')));
    const sound = clear('sound');
    prompts.append(c.planning.model.includes('H3')
        ? row(btn('N/A', () => setText('sound', noSound)), sound, hint('Use the routed soundtrack or silence.'))
        : row(sound));
    return prompts;
}

function storyPrompts(form) {
    const c = form.config;
    const story = card('Story', form.text(c, 'brief', 'Story brief', 'Give Smart LM a premise to develop across shots…'));
    if (c.mode === 'story') {
        story.append(form.text(c, 'storyboard', 'Ordered prompts', 'Optional · one shot per line'),
            hint('Build timeline applies the list. Generate prompts uses the brief and the text on each shot.'),
            row(buildButton(form), form.link('Timeline', 'Build', 'Story settings →')));
        storyCounts(form, story);
    } else {
        story.append(button('Use Story mode', 'Switch the timeline source to Story to enter one prompt per line. Your shots stay in place until you build.',
            () => form.edit(() => { c.mode = 'story'; c.explicit_mode = true; })));
    }
    if (form.stacked) story.append(row(form.link('Prompts', 'Editor', 'Shot prompt →'), form.link('Prompts', 'Smart LM', 'Smart LM →')));
    return story;
}

const two = n => String(n).padStart(2, '0');
const fmt = n => Number(n.toFixed(3)) + ' s';
const lineText = (name, desc) => card(name, hint(desc));

function shotLimitTip(g, spec) {
    if (g.model.includes('H3')) return 'Studio divides long scenes into equal shots up to Default (s).';
    const guided = spec.guides[g.model];
    const length = guided ? g.motion[g.model].part_seconds
        : spec.wanFamilies?.[g.model] ? g.wan_seconds : g.ltx_seconds;
    const context = guided && g.model.startsWith('WAN')
        ? ' WAN context also limits each shot to ' + g.wan_context + ' frames (' + fmt(g.wan_context / spec.fps[g.model]) + ').'
        : '';
    return 'Studio uses the shorter of Default (s) and Timeline → Part planning → Max part (s) (' + fmt(length) + ').' + context;
}

function baseSeedRow(form) {
    const host = el('div', 'vs-base-seed');
    const { studio } = form.config;
    const state = new SeedState();
    const current = () => ({ value: studio.sampler.seed, policy: studio.seed_policy ?? 'fixed' });
    state.config = { seed: current() };
    let fresh = true;
    state.editor = form.controller.state.editor;
    seedControls(host, {
        state,
        edit(update, redraw = true) {
            if (!state.validSeed(state.config.seed.value)) state.config.seed = current();
            update(state);
            const { value, policy } = state.config.seed;
            // Partial entries such as the leading minus of -1 stay in the field.
            if (!state.validSeed(value) || (value === studio.sampler.seed && policy === current().policy)) return;
            form.edit(() => {
                studio.sampler.seed = value;
                if (policy === 'fixed') delete studio.seed_policy;
                else studio.seed_policy = policy;
            }, redraw, redraw || fresh);
            fresh = false;
        },
    }, 'Base seed');
    const input = host.querySelector('input');
    input.onfocus = () => { fresh = true; };
    describe(input, 'Enter a fixed 64-bit seed, -1 for random, -2 to increment or -3 to decrement per render. Increment by part applies separately.');
    input.onchange = () => {
        if (input.validity.valid) return;
        state.config.seed = current();
        input.value = state.seedInput();
        input.reportValidity();
        input.setCustomValidity('');
    };
    return host;
}

const ltxSteps = g => g.ltx_mode !== 'First and last' && g.ltx_upscale ? '8 + 3 steps' : '8 steps';

function wanSchedule(planning, sampler, wan) {
    const key = wan.dual ? 'wan_dual_preset' : 'wan_single_preset';
    const presets = wan.schedules[planning[wan.mode]];
    const name = sampler[key] ?? 'Template';
    const custom = name === 'Custom';
    const values = custom ? sampler : presets[name];
    const method = custom ? sampler.sampler_name : wan.dual ? 'euler' : 'uni_pc';
    const split = custom ? sampler.end_step : values.steps / 2;
    const steps = wan.dual ? split + ' + ' + (values.steps - split) : values.steps;
    return { key, presets, name, custom, values, split, summary: steps + ' steps · ' + method };
}

function wanSampler(form, wan) {
    const { planning, studio: { sampler: s } } = form.config;
    const spec = form.controller.spec.sampler;
    const { key, presets, name, custom, values, split, summary } = wanSchedule(planning, s, wan);
    const fields = [form.choice(s, key, 'Wan schedule', [...Object.keys(presets), 'Custom'],
        'Template follows the ComfyUI example for this guidance mode. Custom uses the fields below.', 'Template')];
    const number = (key, title, min, step, max, tip) => {
        const field = form.number(s, key, title, min, step, max);
        describe(field.querySelector('input'), tip);
        return field;
    };
    if (custom) {
        fields.push(
            form.choice(s, 'sampler_name', 'Sampler', spec.sampler_name.options, 'Sampling method for the whole clip.'),
            form.choice(s, 'scheduler', 'Scheduler', spec.scheduler.options, 'Use one schedule across the full step range.'),
            number('steps', 'Total steps', wan.dual ? 2 : 1, 1, 10000, 'Total steps across all models.'),
            number('cfg', 'CFG', 0, .1, 100, 'Prompt guidance for the whole clip.'),
            number('wan_shift', 'Shift', .01, .01, 100, 'ModelSamplingSD3 shift applied to each Wan model.')
        );
        if (wan.dual) fields.push(number('end_step', 'Split step', 1, 1, Math.max(1, s.steps - 1),
            'The high-noise model stops here and the low-noise model continues at the same step.'));
        else fields.push(number('denoise', 'Denoise', 0, .01, 1, 'Use 1 for the complete schedule.'));
    } else {
        fields.push(hint(summary + ' · simple · CFG ' + values.cfg + ' · Shift ' + values.wan_shift));
    }
    if (name === '4 steps') fields.push(hint('Use accelerated weights or choose connected inputs with a matching speed LoRA on each model. Internal files skip upstream LoRAs.'));
    if (wan.dual) fields.push(hint('High noise 0–' + split + ' → low noise ' + split + '–' + values.steps +
        '. One latent, with no extra noise or upscaling between stages.'));
    const negative = form.text(s, 'wan_negative', 'Negative prompt', 'Optional details to avoid across all parts');
    describe(negative.querySelector('textarea'), 'Applied to each Wan part. At CFG 1 a negative prompt has no effect.');
    return card('Wan sampling', ...fields, negative);
}

function samplerPage(form) {
    const s = form.config.studio.sampler,
        spec = form.controller.spec.sampler;
    const h3 = ['Native H3', 'Native H3 with source audio', 'H3 lip-sync', 'H3 video to video'].includes(
        form.config.planning.model
    );
    function stage(second) {
        const prefix = second ? 'second_' : '';
        const number = (key, caption, min, step, max, tip) => {
            const control = form.number(s, key, caption, min, step, max);
            describe(control, tip);
            describe(control.querySelector('input'), tip);
            return control;
        };
        const cfg = number(
            prefix + 'cfg',
            'CFG',
            0,
            0.1,
            100,
            h3 ? 'This H3 path uses CFG 1.' : 'Strength of prompt guidance in this stage.'
        );
        if (h3) Object.assign(cfg.querySelector('input'), { value: 1, disabled: true });
        const fields = [
            form.choice(
                s,
                prefix + 'sampler_name',
                'Sampler',
                spec.sampler_name.options,
                'Numerical sampling method for new takes.'
            ),
            form.choice(
                s,
                prefix + 'scheduler',
                'Scheduler',
                spec.scheduler.options,
                'Schedule of noise levels for this stage.'
            ),
            number(prefix + 'steps', 'Steps', 1, 1, 10000, 'Total steps in this stage’s schedule.'),
            cfg,
        ];
        if (!s.two_stage || (second && s.second_start === s.second_end))
            fields.push(number(prefix + 'denoise', 'Denoise', 0, 0.01, 1, 'Fraction of the noise schedule to apply.'));
        if (s.two_stage)
            fields.push(
                number(
                    second ? 'second_start' : 'start_step',
                    'Start',
                    0,
                    1,
                    10000,
                    'First step in the schedule. The opening stage normally starts at zero.'
                ),
                number(
                    second ? 'second_end' : 'end_step',
                    'Stop',
                    0,
                    1,
                    10000,
                    'Stop before this step. Equal start and stop in stage two select its own denoise schedule.'
                ),
                second
                    ? form.check(s, 'second_add_noise', 'Add noise', 'Add fresh noise at the start of stage two.')
                    : form.check(
                          s,
                          'leftover_noise',
                          'Keep leftover noise',
                          'Pass the unfinished noisy latent to the second stage.'
                      )
            );
        if (second)
            fields.push(
                number(
                    'seed_offset',
                    'Seed offset',
                    -2147483648,
                    1,
                    2147483647,
                    'Add this offset to the resolved part seed in stage two.'
                )
            );
        return card(s.two_stage ? (second ? 'Stage 2' : 'Stage 1') : 'Sampler', ...fields);
    }
    const planning = form.config.planning, ltx = planning.model === 'Native LTX 2.5';
    const wan = form.controller.spec.planning.wanFamilies?.[planning.model];
    const options = row(form.check(
        s, 'preview', 'Live preview',
        'Request sampler stills and playable previews of completed parts during a render. Turn off to skip preview encoding between parts.'
    ));
    const policy = row(form.check(
        s, 'increment', 'Increment by part',
        'Part 1 uses the base seed, part 2 adds 1 and so on. Resuming keeps the original part numbers.'
    ));
    const header = card('Seed & sampling', options, baseSeedRow(form), policy);
    if (wan) header.append(hint('Wan uses the schedule below. Load the matching weights upstream.'));
    else if (ltx) header.append(hint('Native LTX 2.5 uses its own sigma schedule and CFG 1 for both video and audio.'));
    else {
        options.prepend(form.check(
            s, 'pipe', 'Use loader settings',
            'Inherit steps, CFG, sampler, scheduler and denoise where supplied. Disable to use every local field.'
        ));
        policy.append(form.check(
            s, 'two_stage', 'Two-stage sampling',
            'Use a second sampling range and optional second model before decoding.'
        ));
    }
    if (wan) return [header, wanSampler(form, wan)];
    if (ltx) return [header, card(ltxSteps(planning) + ' · Euler ancestral',
        hint(planning.ltx_mode === 'First and last'
            ? 'First and last guides use strength 0.7 with zero ancestral noise. Each shot keeps both endpoints.'
            : planning.ltx_upscale
                ? 'Pass one uses the part seed. The 2× refinement uses seed 42, as in the ComfyUI template.'
                : 'Single pass at the project size. No spatial upscaler is loaded.'),
        form.link('Project', 'Settings', 'LTX guidance & size →'))];
    const preset = {
        'WAN VACE': ['VACE', 20, 4, 'uni_pc', 8],
        'WAN SCAIL Preview': ['SCAIL · LightX2V', 6, 1, 'dpmpp_sde', 7],
        'Wan 2.2 5B Depth': ['5B Depth', 20, 5, 'uni_pc', 8],
    }[planning.model];
    if (preset) {
        const [name, steps, cfg, sampler_name, guided_shift] = preset;
        const summary = steps + ' steps · ' + sampler_name + ' · simple · CFG ' + cfg + ' · Shift ' + guided_shift;
        header.append(row(button('Apply ' + name, 'Set ' + summary + '. Switch to local single-stage sampling and keep the seed.',
            () => form.edit(() => Object.assign(s, { pipe: false, two_stage: false, steps, cfg, sampler_name,
                scheduler: 'simple', denoise: 1, guided_shift }))), hint(summary)),
            form.number(s, 'guided_shift', 'Sampling shift', 0, .01, 100,
                'Zero keeps the connected model’s shift. A positive value overrides the shift on each sampling stage.'),
            form.text(s, 'wan_negative', 'Negative prompt', 'Optional details to avoid across all parts'));
        if (planning.model === 'WAN SCAIL Preview') header.append(hint('The 6-step preset expects a LightX2V I2V LoRA on the patched model. Load it upstream before sampling.'));
    }
    return [header, stage(false), ...(s.two_stage ? [stage(true)] : [])];
}

function connection(model) {
    const detail = {
        'Wan 2.2 5B Depth': 'Connect Wan 2.2 TI2V 5B, UMT5 XXL and the Wan 2.2 VAE. Add footage, then choose the depth ControlNet under Motion control.',
        'WAN SCAIL Preview': 'Connect the SCAIL model, UMT5 XXL and the Wan 2.1 VAE. Add a character picture and a driving video or rendered NLF poses.',
        'WAN VACE': 'Connect VACE, UMT5 XXL and the Wan 2.1 VAE. Add footage and choose how to use your stills in Motion control.',
        'Native H3': 'Joint picture and sound generation with optional continuation from the preceding clip.',
        'Native LTX 2.5': 'Use the 2.5 transformer, projected Gemma 4 12B (ltxv) and the matching video and audio VAEs. No motion adapter required.',
        'Native Wan 2.1': 'Use UMT5 XXL, the Wan 2.1 VAE and the T2V, I2V or FLF2V model matching the shot. For pictures, select CLIP Vision H in Model & size.',
        'Native Wan 2.2 14B': 'Use UMT5 XXL and the Wan 2.1 VAE. Choose connected inputs or an internal file for each stage in Model & size. Both first-frame modes use the I2V pair.',
        'Native Wan 2.2 5B': 'Use a single TI2V 5B model, UMT5 XXL and the Wan 2.2 VAE. Supply a first picture or generate from text.',
        'Native H3 with source audio': 'Guide H3 with an excerpt of the conditioning recording for every part.',
        'H3 lip-sync':
            'Use timed speech, image guides and retained motion. The audio latent stays fixed during sampling.',
        'H3 video to video':
            'Use Ref2VA weights for Reference footage or Motion outlines. Other guides need an H3 Control Union patch. Choose the guide in Sources → Motion control.',
        'WAN InfiniteTalk':
            'InfiniteTalk uses 25 fps for speech and video. Connect the single-speaker model patch and audio encoder. Choose Continue motion to carry the previous pose across a cut.',
    };
    return [
        model,
        model,
        detail[model] || 'Provide reference footage and configure the control adapter in Sources → Motion control.',
        'Connect the matching Smart Model Loader pipe including CLIP and video VAE.' +
            (/H3|LTX/.test(model) ? ' Enable the audio VAE too.' : ''),
    ];
}

export function sections(form) {
    const spec = form.controller.spec,
        q = sel => form.shell.querySelector(sel);
    const current = () => form.current,
        frameCount = () => form.parts.at(-1)?.end ?? Math.ceil(form.total * form.fps - 1e-8);
    const saved = () => form.config.run?.completed || 0,
        inCut = p => p?.takes[p.pick];
    const goPart = i => form.goPart(i),
        time = frame => fmt(frame / form.fps);
    const note = text => (form.status.textContent = text);
    const { parts } = form;
    const groups = {
        Project: [
            ['Home', 'Project & runs', 'open resume saved run new project history restore previous cut save load project refresh projects refresh runs'],
            [
                'Settings',
                'Model & video size',
                pages.Render.Settings.replace(' · H3 shots', '') +
                    ' width height preset path crop pad fit framing LTX guidance spatial upscale first frame last frame text to video ' +
                    Object.keys(spec.planning.fps).join(' '),
            ],
            [
                'Connections',
                'Model connections',
                'inputs pipe shared loader VAE LoRA patches speech encoder conditioning paths',
            ],
        ],
        Sources: [
            ['Media', 'Media library', pages.Sources.Media + ' foreground motion guide outlines pose DWPose'],
            ['Assignment', 'Assign reference images', pages.Sources.Assignment],
            ['Audio', 'Audio routing', pages.Timing.Audio + ' vocals soundtrack sync' +
                (spec.planning.audioModels.includes(form.config.planning.model) ? ' audio mode ' + spec.planning.audioModes.join(' ') : '')],
            ['Foreground', 'Remove background', pages.Sources.Foreground + ' mask precision subject extraction'],
            [
                'Motion',
                'Motion control',
                'Source motion reference footage prepared control video SCAIL pose alignment CLIP Vision VACE first last frame ' +
                    'depth ControlNet block interval outlines strength control patch LTX control LoRA match motion fps frame rate ' +
                    'optical flow guide preparation ' + pages.Sources.Guide + ' ' +
                    Object.keys(spec.preprocessing.processors || {}).join(' '),
            ],
        ],
        Timeline: [
            [
                'Build',
                'Build timeline',
                'mode video audio manual story settings scene cuts skip tail frames trim end reset timeline clear shots ' + pages.Project.Build,
            ],
            ['Detection', 'Detect scenes', pages.Timing.Detection],
            ['Cuts', 'Shot length & cuts', pages.Timing.Cuts + ' timing edit boundaries moving'],
            [
                'Advanced',
                'Part planning',
                pages.Render.Advanced +
                    ' max part seconds part length model limits grouping separate at cuts H3 shots Wan shots LTX shots group prompts timed shots warm up use preceding source motion anti-drift anchor protection keystone attention',
            ],
            ['Transitions', 'Default transitions', pages.Timing.Transitions],
            ['Transition', 'Selected transition', pages.Shots.Transition],
        ],
        Prompts: [
            [
                'Direction',
                'Global direction & sound',
                'global direction global sound story brief ordered prompts shared prompt camera audio music dialogue ambience lip sync singing n/a soundscape' +
                    (form.config.planning.model === 'H3 video to video' ? ' H3 generation prompt template Ref2VA' : ''),
            ],
            ['Editor', 'Edit shot prompt', pages.Shots.Editor + ' previous next drafts accept'],
            ['Group', 'Grouped prompt', 'combined prompt part prompt override saved text review'],
            [
                'Smart LM',
                'Smart LM & batch actions',
                pages.Shots['Smart LM'] + ' setup model analysis task vision target appearance',
            ],
        ],
        Render: [
            [
                'Sampler',
                'Sampler & seed',
                'Live preview seed increment random loader settings sampler steps CFG scheduler denoise stage 1 stage 2 Wan schedule split step high low noise negative prompt shift',
            ],
            ['Parts', 'Part timings', pages.Render.Parts + ' part list frame ranges fps'],
            [
                'Takes',
                'Takes & retakes',
                'part seed join pick compare following parts render selected rerender continuity saved prompts',
            ],
            [
                'Delivery',
                'Review & output',
                'save video queue pause for review return partial playback previous cut captions generation data',
            ],
        ],
    };
    const keys = Object.keys(groups);
    const owner = name => keys.find(k => groups[k].some(([id]) => id === name));
    const first = key => groups[key][0][0];
    const names = { Runs: 'Home', Saved: 'Takes', Guide: 'Motion' };
    function jump(tab, page) {
        if (page) page = names[page] || page;
        const group = owner(page) ?? (tab === 'Shots' ? 'Prompts' : tab === 'Timing' ? 'Timeline' : tab);
        return [group, page || first(group)];
    }
    function values() {
        const c = form.config,
            s = c.studio.sampler,
            g = c.planning,
            p = current(),
            m = kind =>
                form.controller.state.imageSources &&
                (kind === 'image' ? form.controller.state.imageSources.filter(v => !v.end_for) : c.media.filter(v => v.kind === kind)).length;
        const many = (n, label) => n + ' ' + label + (n === 1 ? '' : 's');
        const kind = { manual: 'Manual', video: 'From video', audio: 'From audio', story: 'Story' }[c.mode];
        return {
            Home: c.studio.name,
            Settings: canvasLabel(form),
            Connections: g.model,
            Media: many(m('image'), 'image') + ' · ' + many(m('video'), 'clip') + ' · ' + many(m('audio'), 'track'),
            Assignment: c.image_assignment || 'In order',
            Audio: spec.planning.audioModels.includes(g.model) ? g.motion[g.model].audio_mode
                : c.audio.conditioning_audio === 'isolate_vocals'
                    ? 'Isolated vocals'
                    : c.audio.fit === 'pad'
                      ? 'Pad silence'
                      : c.audio.fit,
            Foreground: c.preprocess?.remove_background ? 'On · ' + c.preprocess?.model : 'Off',
            Build: kind,
            Detection: c.detection.mode[0].toUpperCase() + c.detection.mode.slice(1),
            Cuts: form.row ? 'Shot ' + (form.index + 1) + ' · ' + fmt(form.row.duration) : 'No shot',
            Transitions: c.transition.picture === 'cut' ? 'Cut' : c.transition.picture,
            Transition: form.row?.transition ? 'Override' : 'Inherit',
            Editor: form.row ? 'Shot ' + (form.index + 1) : 'Add a shot',
            Direction: c.mode === 'story' || c.brief ? 'Story brief & prompts' : c.direction ? 'Shared across shots' : 'Empty',
            'Smart LM': many(c.shots.filter(s => s.draft != null).length, 'draft'),
            Group: p ? (p.to - p.from === 1 ? 'Shot ' : 'Shots ') + p.range : '',
            Takes: p ? 'Part ' + (p.i + 1) + ' · ' + many(p.takes.length, 'take') : 'No parts',
            Sampler: spec.planning.wanFamilies?.[g.model] ? wanSchedule(g, s, spec.planning.wanFamilies[g.model]).summary
                : g.model === 'Native LTX 2.5' ? ltxSteps(g) + ' · Euler ancestral' : s.steps + ' steps · ' + s.sampler_name,
            Advanced: spec.planning.guides[g.model] ? 'Up to ' + fmt(g.motion[g.model].part_seconds)
                : spec.planning.wanFamilies?.[g.model] ? 'Up to ' + g.wan_seconds + ' s'
                : g.model === 'Native LTX 2.5' ? 'Up to ' + g.ltx_seconds + ' s' : g.model.includes('H3')
                ? g.shot_mode
                : g.model.startsWith('WAN')
                  ? g.wan_context + ' frames'
                  : 'Model limits',
            Motion: spec.planning.guides[g.model] ? g.motion[g.model].guide : 'Guided models only',
            Parts: parts.length + ' parts · ' + frameCount() + ' frames',
            Delivery: saved() + ' of ' + (form.cutTotal ?? '…') + ' in cut',
        };
    }
    const quick = [
        [
            'Timeline tools',
            'Edit shot · Add shot · Duplicate · Move earlier · Move later · Delete · Split · Merge',
            '.ct-edit',
        ],
        ['Zoom & fit', 'Zoom in · Fit timeline', '.ct-zoom'],
        [
            'Visible tracks',
            'Footage · References · Prompts · Audio · Transitions · Render parts · Tracks',
            '.ct-tracks-button',
        ],
        [
            'Preview source',
            'Timeline edit · Original footage · Foreground · Motion guide · Assigned reference',
            '.vs-source',
        ],
        [
            'Player controls',
            'Play · Pause · Pin edit · Previous next shot · Scrub by frame · Player · Transport',
            '.vs-play',
        ],
        [
            'Compare takes',
            'Player · Preview · Take · Compare · Join · Live · Cut so far',
            '.vs-view [data-view="take"]',
        ],
        ['Remove take', 'Remove preview · Replace picked take', '.vs-removeTake'],
        ['Reset timeline', 'Clear takes only · Unlock settings · Clear shots', '.vs-resetTimeline'],
        ['Build preview', 'Rebuild preview · Play edit', '.vs-buildPreview'],
        ['Calculate parts', 'Render plan', '.vs-calculate'],
        ['Render selected', 'Retake a part · Render a shot · Queue', '.vs-render'],
        ['Resume unfinished', 'Run · Render all · Stop after part', '.vs-resume'],
        ['Output cut', 'Continue · Downstream · Picks · Partial', '.vs-output'],
    ];
    function map() {
        const box = overlay(form, 'All controls', 'vs-map');
        const input = el('input');
        input.type = 'search';
        input.placeholder = 'Find a control, e.g. seed, cuts, background, prompt…';
        input.setAttribute('aria-label', 'Find a control');
        const grid = el('div', 'map-grid');
        function fill() {
            const query = input.value.toLowerCase().trim().split(/\s+/),
                match = s => query.every(w => s.toLowerCase().includes(w));
            grid.replaceChildren();
            for (const [i, [name, rows]] of Object.entries(groups).entries()) {
                const col = el('section', 'ct-stack');
                col.append(el('strong', 'map-title', two(i + 1) + '   ' + name));
                for (const [id, title, tags] of rows) {
                    const value = values()[id] || '';
                    const searching = !!query[0];
                    if (!match([name, title, tags, value].join(' '))) continue;
                    const b = btn(title, () => {
                        box.close();
                        form.open(name, id);
                        if (!searching) return;
                        if (
                            id === 'Smart LM' &&
                            query.some(s => /loader|quantization|model|task|context|tokens|setup/.test(s))
                        )
                            return form.setupWriter();
                        const field = Array.from(
                            form.body.querySelectorAll('input:not([type=hidden]),textarea,select,button')
                        ).find(n =>
                            match(
                                n.getAttribute('aria-label') ||
                                    n.closest('label')?.firstElementChild?.textContent ||
                                    n.textContent
                            )
                        );
                        if (field) {
                            const section = field.closest('details');
                            if (section) section.open = true;
                            field.scrollIntoView({ block: 'nearest' });
                            field.focus({ preventScroll: true });
                        } else if (
                            id === 'Direction' &&
                            form.config.mode !== 'story' &&
                            query.some(s => /ordered/.test(s))
                        )
                            note('Choose Use Story mode to enter one prompt per line.');
                        else if (id === 'Media') note('Click a source thumbnail to preview, trim or reorder it.');
                        else if (id === 'Foreground')
                            note('Enable Remove background to see mask and device settings.');
                    });
                    b.title = tags;
                    b.append(hint(value));
                    col.append(b);
                }
                if (col.childElementCount > 1) grid.append(col);
            }
            if (query[0]) {
                const tools = el('section', 'ct-stack');
                tools.append(el('strong', 'map-title', 'Player & timeline'));
                for (const [label, tags, sel] of quick) {
                    if (!match(label + ' ' + tags)) continue;
                    const b = btn(label, () => {
                        box.close();
                        const target = q(sel);
                        if (!target) return;
                        if (sel === '.ct-tracks-button') return target.click();
                        const found = target.disabled ? target.parentElement : target;
                        found.scrollIntoView({ block: 'nearest' });
                        found.focus({ preventScroll: true });
                        found.classList.add('located');
                        setTimeout(() => found.classList.remove('located'), 1800);
                    });
                    b.append(hint(tags));
                    tools.append(b);
                }
                if (tools.childElementCount > 1) grid.append(tools);
            }
            grid.classList.toggle('filtered', !!query[0]);
            if (!grid.children.length) grid.append(hint('Try a shorter search.'));
        }
        input.oninput = fill;
        input.onkeydown = e => {
            if (e.key === 'Enter') {
                e.preventDefault();
                grid.querySelector('button')?.click();
            }
        };
        box.append(
            input,
            grid,
            hint('Click a shot to edit its prompt, a boundary to adjust timing, or a render part to compare takes.')
        );
        fill();
        box.showModal();
        input.focus();
    }
    function guided() {
        return !!spec.planning.guides[form.config.planning.model];
    }
    function components(id) {
        const c = form.config,
            g = c.planning,
            p = current();
        const portal = (group, key, title) => form.link(group, key, title);
        if (id === 'Home') {
            const name = describe(
                el('input'),
                c.studio.path ? 'Branch the project to use a new name. The current run stays in its project folder.'
                    : 'Set the folder name before adding sources. Renaming a draft and saving creates a separate copy.'
            );
            name.value = c.studio.name;
            name.maxLength = 80;
            name.disabled = !!c.studio.path;
            // Preserve the button under the pointer when the user clicks Save directly from Name.
            name.onchange = () => form.edit(() => (c.studio.name = name.value.trim() || 'Untitled'), false);
            const restore = btn('Restore cut', () => form.run('restore'));
            restore.disabled = !form.ui.canRestore;
            const card1 = card(
                'Project',
                label('Name', name),
                label('Open project', form.projectMenu()),
                label('Open run', form.runMenu()),
                row(
                    btn('New project', () => form.newProject()),
                    btn('Save project', () => form.run('save_project'), 'ct-primary'),
                    restore
                )
            );
            if (c.studio.path)
                card1.append(
                    hint(c.studio.path),
                    row(
                        btn('Refresh takes', () => form.run('refresh')),
                        btn('Branch project', () => form.branch())
                    )
                );
            else if (c.studio.directory) card1.append(hint(c.studio.directory + (c.studio.project_revision ? '/project.json' : ' · Unsaved draft')));
            else card1.append(hint('Name the project before adding files. Save project keeps the edit on disk.'));
            const overview = el('section', 'ct-card project-list');
            overview.append(el('strong', 'ct-title', 'Project overview'));
            const jumps = [
                ['Settings', 'Model & size', g.model + ' · ' + canvasLabel(form)],
                ['Media', 'Source files', values().Media],
                ['Build', 'Timeline', c.shots.length + ' shots · ' + fmt(form.total)],
                ['Advanced', 'Part planning', values().Advanced],
                ['Direction', 'Global direction', c.direction?.trim() || 'Not set'],
                [
                    'Editor',
                    'Shot prompts',
                    values()['Smart LM'] + ' · ' + c.shots.filter(s => s.locked).length + ' locked',
                ],
                ['Sampler', 'Sampler & seed', values().Sampler + ' · ' + c.studio.sampler.seed],
                ['Takes', 'Render', saved() + ' of ' + (form.cutTotal ?? '…') + ' parts in cut'],
            ];
            for (const [dest, title, text] of jumps) {
                const b = btn('', () => form.open(owner(dest), dest), 'status-link');
                b.title = title + '  ·  ' + text;
                describe(b, 'Open ' + title + ' · ' + text);
                b.append(el('strong', '', title), hint(text), el('span', '', '›'));
                overview.append(b);
            }
            return [card1, overview];
        }
        if (id === 'Settings') {
            const boxes = fields(form, 'Render', 'Settings');
            const model = boxes[0].querySelector('.ct-card');
            model.append(portal('Timeline', 'Advanced', 'Part planning →'));
            if (spec.planning.wanFamilies?.[g.model]) model.append(portal('Render', 'Sampler', 'Wan schedule & seed →'));
            if (c.run) boxes.push(btn('Branch project', () => form.branch()));
            return boxes;
        }
        if (id === 'Connections') {
            const [, b, d, e] = connection(g.model);
            return [
                card(b, hint(d), hint(e), portal('Project', 'Settings', 'Model and size →')),
                lineText(
                    'Before Studio',
                    'Smart Model Loader, LoRAs, optional patches, Smart Folder and the encoders required for the selected path.'
                ),
                lineText(
                    'In Studio',
                    'Source files, prompts, grouping, run selection, sampling, decode, preview and takes.'
                ),
                lineText(
                    'After Studio',
                    'Adjustments, upscale and Save Video Data receive the selected cut, soundtrack, frame rate, captions and generation metadata.'
                ),
            ];
        }
        if (id === 'Motion') {
            if (!guided())
                return [
                    card(
                        'Video-to-video controls',
                        hint(g.model + ' does not use a motion guide. Choose a guided family such as H3 video to video to configure motion and prepare a guide.'),
                        portal('Project', 'Settings', 'Model and size →')
                    ),
                ];
            return [...fields(form, 'Render', 'Motion'), preprocessing(form, 'Guide')];
        }
        if (id === 'Media') {
            const [library] = fields(form, 'Sources', id);
            showMotionRate(form, library);
            library.append(preparedSlot(form, 'foreground'), preparedSlot(form, 'guide'));
            return [library];
        }
        if (['Assignment', 'Foreground'].includes(id)) return fields(form, 'Sources', id);
        if (id === 'Audio') {
            const sections = form.timing(id);
            const mode = motionAudioMode(form);
            if (mode) sections[0].firstElementChild.after(mode);
            if (mode && g.motion[g.model].audio_mode === 'Generate model audio') {
                const disabled = g.model.includes('H3') && c.sound.trim() === noSound;
                sections[0].append(
                    hint(disabled
                        ? 'Global sound is N/A. The cut uses the routed soundtrack or silence. Edit Global sound to allow generated audio.'
                        : c.run
                        ? 'Inherit and Automatic keep generated sound in the cut. Choose Video audio under Soundtrack to use the original audio without rendering again.'
                        : 'The source preview plays the soundtrack. The render generates its own sound and ignores Conditioning. Change Audio mode to guide it with your recording.'),
                    portal('Prompts', 'Direction', 'Global sound →')
                );
            }
            return sections;
        }
        if (['Detection', 'Transitions', 'Cuts'].includes(id)) {
            const blocks = form.timing(id);
            if (id === 'Detection') storyCounts(form, blocks[1]);
            return blocks;
        }
        if (id === 'Build') {
            const source = timelineSource(form), build = project(form, 'Build');
            const blocks = [source];
            if (c.mode === 'story') source.append(button('Edit story prompts',
                'Open Story brief and Ordered prompts under Prompts → Global direction.', () => {
                    form.open('Prompts', 'Direction');
                    const brief = form.body.querySelector('[data-field="brief"]');
                    brief.closest('.ct-card').scrollIntoView({ block: 'nearest' });
                    brief.focus({ preventScroll: true });
                }));
            build[0].lastElementChild.before(form.number(c, 'skip_tail_frames', 'Skip tail frames', 0, 1, 4096));
            if (c.mode === 'story') storyCounts(form, build[0]);
            if (c.tail_trim && c.shots.length) {
                const { frames, fps } = c.tail_trim;
                build[0].append(hint('Current edit ends ' + fmt(frames / fps) + ' early (' + frames + ' frames at ' + fps + ' fps).'));
            }
            if (g.model !== 'WAN InfiniteTalk' && c.video.duration && (c.mode === 'video' || (c.mode === 'manual' && !c.explicit_mode))) {
                const tip = 'Set Target shots to -1 for automatic splitting. ' + shotLimitTip(g, spec.planning) +
                    ' Turn off cuts under Detect scenes for even spacing. Use 1 for one continuous shot. Ordered prompts keep their own boundaries.';
                const duration = build[0].querySelector('[aria-label="Default (s)"]');
                describe(duration, tip);
                duration.closest('label').title = tip;
                build[0].append(hint(tip));
            }
            if (form.timelineLocked) build[0].append(hint('Reset timeline → Clear takes only unlocks the render settings and keeps your shots and prompts.'));
            else if (c.shots.length && !c.automatic)
                build[0].append(hint('Build timeline keeps manual cuts. Use Reset timeline on the toolbar to start over with the same sources and settings.'));
            build[0].append(portal('Timeline', 'Advanced', 'Part planning →'));
            blocks.push(build[0]);
            return blocks;
        }
        if (id === 'Direction') {
            const blocks = [sharedPrompts(form), storyPrompts(form)];
            if (g.model === 'H3 video to video') {
                blocks.push(card('H3 video to video', h3TemplateButton(form),
                    hint('These shared instructions combine the picture, motion guide and audio with your shot prompts. Changes apply to new runs. Saved runs keep their own copy.')));
            }
            return blocks;
        }
        if (['Editor', 'Transition', 'Smart LM'].includes(id)) {
            const content = form.inspector(id);
            if (id === 'Editor' && form.row) {
                const top = content[0].firstChild;
                const step = (symbol, offset, name) => {
                    const b = button(symbol, 'Edit the ' + name.toLowerCase() +
                        ' and move the playhead to that shot. Show its assigned image when available.',
                        () => form.stepPrompt(offset), name);
                    b.disabled = !c.shots[form.index + offset];
                    return b;
                };
                const nav = row(step('←', -1, 'Previous prompt'), top.firstElementChild, step('→', 1, 'Next prompt'));
                nav.classList.add('vs-shot-nav');
                top.prepend(nav);
                if (form.stacked) nav.after(btn('Smart LM', () => form.open('Prompts', 'Smart LM')));
                if (p)
                    content.push(
                        btn(
                            'Grouped prompt  ·  Part ' + (p.i + 1) + '  ·  Shots ' + p.range,
                            () => form.openGroup(),
                            'inline-link'
                        )
                    );
            }
            return content;
        }
        if (id === 'Group') {
            const content = p
                ? [
                      card(
                          'Part ' + (p.i + 1) + ' · Shots ' + p.range,
                          btn('Edit grouped prompt', () => form.openGroup()),
                          el('div', 'ct-saved', form.grouped(p))
                      ),
                  ]
                : [hint('Build the timeline and calculate its parts first.')];
            if (Object.keys(c.studio.seeds).length || Object.keys(c.studio.overrides).length) {
                content.push(
                    btn('Reset part edits', () =>
                        form.edit(() => {
                            c.studio.seeds = {};
                            c.studio.overrides = {};
                            delete form.ui.effective;
                        })
                    )
                );
            }
            return content;
        }
        if (id === 'Takes') return form.takesPage();
        if (id === 'Sampler') return samplerPage(form);
        if (id === 'Advanced') {
            return [
                ...fields(form, 'Render', 'Advanced'),
                hint('Calculate parts to check the plan. A retake covers every shot in the selected part.'),
                portal('Render', 'Parts', 'Part timings →'),
            ];
        }
        if (id === 'Parts') {
            const list = el('div', 'ct-stack');
            parts.forEach(p => {
                const b = btn('', () => goPart(p.i), 'status-link');
                describe(b, 'Review part ' + (p.i + 1) + ' and its saved takes.');
                b.append(
                    el('strong', '', 'Part ' + (p.i + 1)),
                    hint(
                        (p.to - p.from === 1 ? 'Shot ' : 'Shots ') +
                            p.range +
                            ' · ' +
                            time(p.start) +
                            ' – ' +
                            time(p.end)
                    ),
                    el('span', '', inCut(p) ? '✓ T' + (p.pick + 1) : '›')
                );
                list.append(b);
            });
            const report = fields(form, 'Render', 'Parts');
            if (report[0].matches('details')) report[0].open = false;
            return [card('Render plan', hint(values().Parts + ' · ' + form.fps + ' fps'), list), ...report];
        }
        if (id === 'Delivery') {
            const undo = btn('Restore previous cut', () => form.run('restore'));
            undo.disabled = !form.ui.canRestore;
            return [
                card(
                    'Review before output',
                    form.check(
                        c.studio,
                        'partial',
                        'Output completed prefix',
                        'Allow a normal workflow queue to deliver just the finished parts. The soundtrack ends with the last completed frame.'
                    ),
                    hint('The output uses one picked take per completed part.'),
                    btn('Show output cut', () => form.view('cut'), 'pick'),
                    undo
                ),
                form.link('Project', 'Connections', 'View workflow connections →'),
                ...form.reviewList(),
            ];
        }
        return [];
    }
    const shortLabels = {
        Home: 'Project & runs',
        Settings: 'Model & size',
        Connections: 'Connections',
        Media: 'Media library',
        Assignment: 'Image assignment',
        Audio: 'Audio routing',
        Foreground: 'Remove background',
        Motion: 'Motion control',
        Build: 'Build timeline',
        Detection: 'Detect scenes',
        Cuts: 'Shot length & cuts',
        Advanced: 'Part planning',
        Transitions: 'Transitions',
        Transition: 'Selected transition',
        Editor: 'Shot prompt',
        Direction: 'Global direction',
        'Smart LM': 'Smart LM',
        Group: 'Grouped prompt',
        Sampler: 'Sampler & seed',
        Parts: 'Part timings',
        Takes: 'Takes & retakes',
        Delivery: 'Review & output',
    };
    function showInspector() {
        form.textSizes.disconnect();
        const { tab, body, focus } = form,
            pinned = !form.stacked,
            menu = q('.ct-subs');
        form.tabs.replaceChildren(
            ...keys.map(k => {
                const b = btn(k, () => form.open(k));
                describe(b, groups[k].map(([, label]) => label).join(' · '));
                b.setAttribute('aria-pressed', k === tab);
                return b;
            })
        );
        body.dataset.page = tab + '.' + focus;
        const desc = values();
        const root = el('div', 'task-list');
        menu.replaceChildren();
        menu.classList.toggle('pinned', pinned);
        menu.dataset.group = tab;
        for (const [id, title] of groups[tab]) {
            const active = id === focus && (pinned || !form.folded);
            const head = btn(
                '',
                () => {
                    if (!pinned && active) {
                        form.folded = true;
                        showInspector();
                        return;
                    }
                    form.open(tab, id);
                },
                'task-row'
            );
            head.setAttribute('aria-label', title);
            describe(head, title + ' · ' + (desc[id] || 'Choose a section'));
            if (pinned) {
                head.textContent = shortLabels[id];
                head.setAttribute('aria-pressed', active);
                menu.append(head);
            } else {
                head.setAttribute('aria-expanded', active);
                head.append(el('b', '', title), hint(desc[id]), el('span', 'arrow', active ? '⌄' : '›'));
                root.append(head);
            }
            if (active) {
                const stack = el('div', 'task-stack');
                stack.append(...components(id));
                root.append(stack);
            }
        }
        body.replaceChildren(root);
        body.inert = !!form.pending;
        body.scrollTop = form.folded ? 0 : (form.scrolls.get(body.dataset.page) ?? 0);
        if (!pinned && !form.folded && !form.scrolls.has(body.dataset.page)) {
            const header = root.querySelector('[aria-expanded=true]');
            body.scrollTop = Math.min(header?.offsetTop || 0, Math.max(0, body.scrollHeight - body.clientHeight));
        }
        for (const strip of body.querySelectorAll('.ct-slots'))
            strip.scrollLeft = form.scrolls.get(strip.dataset.kind) ?? 0;
    }

    return { jump, first, owner, shortLabels, showInspector, map };
}
