/** Embedded timeline editor. A single time cursor drives preview, transport and selection. */
import { app, api } from '../comfy/index.js';
import { element as el } from '../panels/panel-controls.js';
import { action, card, collapse, renderLayout, showPage, toggle } from './creator-layout.js';
import { SizeMenu } from '../panels/panel-size-menu.js';
import { BrowserTextSizes } from '../panels/panel-text-layout.js';
import { button, cutRule, describe, fieldTips, row, videoTips } from './creator-help.js';
import { clamp, clone, renderKey, times } from './creator-state.js';
import { executionTarget } from '../shared/execution-scope.js';
import { openWriterSetup, writerSettings } from './creator-writer.js';
import { previewOptions, previewPanel, reviewKey, seekPreview } from './creator-preview.js';
import { canvasLabel, rememberCanvas } from './creator-sizing.js';
import { shotPicture } from './creator-sources.js';

const caption = (name, control, tip) => {
    const label = el('label');
    label.title = tip;
    label.append(el('span', '', name), describe(control, tip));
    control.setAttribute('aria-label', name);
    return label;
};
const numberText = n => Number(n.toFixed(3));

export class CreatorForm {
    constructor(controller) {
        this.controller = controller; this.root = controller.root; this.defaults = controller.state.value();
        this.openSource = {}; this.zoom = 1; this.snap = true;
        this.sizes = new SizeMenu();
        this.textSizes = new BrowserTextSizes('VideoTimelineCreator');
        this.active = {};
        this.scrolls = new Map();
        this.tracks = {};
        this.ui = {}; this.index = 0; this.position = 0;
    }
    get config() { return this.controller.state.config; }
    get row() { return this.config.shots[this.index]; }
    get total() { return times(this.config.shots).at(-1); }
    get previewBoundaries() { return this.ui.preview?.boundaries; }
    get fps() { return this.controller.spec.planning.fps[this.config.planning?.model] || this.config.fps || this.ui.fps || 24; }
    get videos() {
        return this.config.media.filter(m => m.kind === 'video' && !m.missing).map(item => ({
            item, length: (item.end || item.duration || 0) - (item.start || 0),
        })).filter(m => m.length > 0);
    }
    get videoLength() { return this.videos.reduce((a, b) => a + b.length, 0); }
    name(m) {
        const file = m.storage === 'output' ? m.file?.split('/').at(-1) : m.file;
        return (file || m.binding || m.id) + (m.end_for ? ' · last' : m.shot_only ? ' · shot only' : '') + (m.missing ? ' · missing' : '');
    }
    url(item) {
        if (!item || item.missing) return '';
        let ref = this.ui.files?.[item.id];
        if (item.file) {
            const path = item.file.split('/'), filename = path.pop();
            ref = { filename, subfolder: path.join('/'), type: item.storage === 'output' ? 'output' : 'input' };
        }
        return ref ? api.apiURL('/view?' + new URLSearchParams(ref)) : '';
    }
    edit(action, redraw = true, remember = true) {
        this.controller.edit(state => {
            const movie = this.ui.preview && reviewKey(state.config);
            if (remember) state.remember();
            action(state);
            if (movie && movie !== reviewKey(state.config)) {
                this.pausePreview();
                delete this.ui.preview;
            }
            delete this.ui.report;
            if (!state.config.run || this.ui.saved_parts) delete state.config.parts;
        }, redraw);
    }
    change(action) {
        this.edit(state => {
            this.index = state.change(action, this.index, this.position);
            this.tab = 'Shots'; this.active.Shots = 'Editor';
            this.position = times(this.config.shots)[this.index] ?? 0;
        });
    }
    rememberScroll() {
        if (!this.body) return;
        this.scrolls.set(this.body.dataset.page, this.body.scrollTop);
        for (const strip of this.body.querySelectorAll('.ct-slots')) this.scrolls.set(strip.dataset.kind, strip.scrollLeft);
    }
    open(tab, page) {
        this.sizes.close();
        this.rememberScroll();
        this.tab = tab;
        if (page) this.active[tab] = page;
        showPage(this);
    }
    link(tab, page, label) {
        return button(label, 'Go to ' + tab + ' → ' + page, () => this.open(tab, page));
    }
    select(index, force = false) {
        if ((!force && this.pinned) || !this.config.shots[index] || this.index === index) return;
        this.index = index;
        // Switching shots must not reconstruct the movie or a settings form being edited.
        if (this.tab === 'Shots' || ['Timing.Cuts', 'Sources.Assignment','Timing.Transitions'].includes(this.body.dataset.page)) {
            this.open(this.tab);
        }
        this.syncSelection();
    }
    syncSelection() {
        const {index} = this;
        for (const cell of this.shell.querySelectorAll('[data-shot]')) cell.classList.toggle('ct-current', Number(cell.dataset.shot) === index);
        this.pin.textContent = this.pinned ? 'Pinned ' + (index + 1) : 'Pin edit';
        this.pin.setAttribute('aria-pressed', this.pinned);
        this.syncTools();
        if (this.referenceOnly) seekPreview(this, this.position, this.atTime(), true);
    }
    stepShot(offset) {
        const index = this.atTime() + offset;
        if (!this.config.shots[index]) return;
        this.pausePreview();
        this.jump(index);
        (this.arrows[offset > 0 ? 1 : 0].disabled ? this.arrows[offset > 0 ? 0 : 1] : this.arrows[offset > 0 ? 1 : 0]).focus({preventScroll:true});
    }
    jump(index, force = false) {
        this.pausePreview();
        const frame = this.previewBoundaries?.[index];
        this.seek(frame == null ? times(this.config.shots)[index] : frame / this.fps);
        this.select(index, force);
        this.follow();
    }
    follow() {
        const view = this.shell.querySelector('.ct-scroll');
        if (view.scrollWidth <= view.clientWidth) return;
        const x = this.head.offsetParent.offsetLeft + this.head.offsetLeft;
        const label = this.shell.querySelector('.ct-lane-name').offsetWidth;
        if (x < view.scrollLeft + label || x >= view.scrollLeft + view.clientWidth - 3) view.scrollLeft = x - view.clientWidth / 4;
    }
    atTime() {
        if (!this.config.shots.length) return -1;
        const cuts = this.previewBoundaries;
        if (cuts) {
            const next = cuts.findIndex(frame => frame > this.position * this.fps + 1e-6);
            return (next < 0 ? cuts.length - 1 : next) - 1;
        }
        const i = times(this.config.shots).findIndex(t => t > this.position);
        return (i < 0 ? this.config.shots.length : i) - 1;
    }
    section(name, child, tip, initial = true) {
        const box = el('details', 'ct-section');
        const summary = describe(el('summary', '', name), tip);
        box.open = this.controller.state.editor.sections?.[name] ?? initial;
        summary.onclick = event => {
            // Commit before a same-turn widget redraw can detach this disclosure.
            event.preventDefault();
            box.open = !box.open;
            this.controller.edit(state => {
                state.editor.sections ??= {};
                state.editor.sections[name] = box.open;
            }, false);
        };
        box.append(summary, child);
        return box;
    }
    number(obj, key, label, min = 0, step = .01, max = 86400, description = fieldTips[key]) {
        const input = el('input'); input.type = 'number';
        input.min = min; input.max = max; input.step = step; input.value = numberText(obj[key] ?? 0);
        input.onchange = () => {
            let value = input.valueAsNumber;
            // The shot-count spinner jumps directly between automatic and one shot.
            if (key === 'count' && min === -1 && value === 0) {
                value = obj[key] === -1 ? 1 : -1;
                input.value = value;
            }
            if (!Number.isFinite(value) || value < min || value > max || step >= 1 && !Number.isInteger((value - min) / step)) {
                input.value = obj[key] ?? 0; return;
            }
            // Committing on blur must leave the Build timeline button under the pointer.
            const buildSetting = obj === this.config && obj.studio && ['duration', 'count', 'skip_tail_frames'].includes(key);
            this.edit(() => {
                obj[key] = value;
                if (obj === this.row) this.config.automatic = false;
            }, !buildSetting && !['start', 'end'].includes(key));
        };
        const tip = obj === this.row && key === 'duration'
            ? 'Length of this shot in seconds. Changing it shifts every later shot and the end of the timeline.'
            : description;
        return caption(label, input, typeof tip === 'function' ? tip(obj, this.fps) : tip);
    }
    choice(obj, key, label, options, tip = fieldTips[key], fallback = '') {
        const select = el('select');
        if (Array.isArray(options)) options = Object.fromEntries(options.map(v => [v, v]));
        const current = obj[key] ?? fallback;
        if (!Object.hasOwn(options, current)) options[current] = current + ' (missing)';
        for (const [value, name] of Object.entries(options)) select.add(new Option(name, value));
        select.value = current;
        select.onchange = () => this.edit(() => {
            obj[key] = select.value || null;
            if (obj === this.row && key === 'image') obj.manual_image = true;
            if (obj === this.row) this.config.automatic = false;
        });
        return caption(label, select, tip);
    }
    check(obj, key, label, tip, fallback = false) {
        return toggle(label, obj[key] ?? fallback, () => this.edit(() => { obj[key] = !(obj[key] ?? fallback); }), tip);
    }
    text(obj, key, label, placeholder = '') {
        const input = el('textarea'); input.placeholder = placeholder; input.value = obj[key] ?? '';
        this.textSizes.attach(input, key);
        input.disabled = key === 'prompt' && obj.locked;
        let fresh = true;
        input.onfocus = () => {
            fresh = true;
            if (obj === this.row && !this.pinned) this.pausePreview();
        };
        input.oninput = () => {
            this.edit(() => {
                obj[key] = input.value;
                if (key === 'direction' || key === 'sound') obj['edited_' + key] = true;
                if (key === 'prompt') this.config.automatic = false;
            }, false, fresh);
            fresh = false;
        };
        return caption(label, input, input.disabled ? 'Unlock this shot to edit its prompt or apply a draft.' : fieldTips[key]);
    }
    audioChoice(key, label) {
        const options = { auto: 'Automatic', embedded: 'Video audio', mute: 'Mute' };
        if (key !== 'master') options.inherit = 'Inherit';
        if (key === 'conditioning_audio' && this.controller.spec.vocalGuide) options.isolate_vocals = 'Isolate vocals';
        for (const m of this.config.media) if (m.kind === 'audio') options[m.id] = this.name(m);
        return this.choice(this.config.audio, key, label, options);
    }
    effects(target) {
        const { studio, planning, run } = this.config;
        const motionTip = studio && planning.model === 'WAN InfiniteTalk'
            ? run && !run.wan_overlap_in_warmup
                ? 'This run keeps its original motion behavior. Branch the project to enable Continue motion at cuts.'
                : 'Continue motion carries the last visible frames across the cut. New shot and Automatic start from the assigned picture and allow time for reframing.'
            : fieldTips.motion;
        return row(this.choice(target, 'picture', 'Visual', this.controller.spec.blends),
            this.number(target, 'seconds', 'Blend (s)', 0, .05, 60),
            this.choice(target, 'motion', 'Motion', { auto: 'Automatic', new: 'New shot', continue: 'Continue motion' }, motionTip),
            this.number(target, 'influence', 'Prior prompt %', 0, 1, 100));
    }
    detectButton() {
        const detail = this.config.shots.length ? 'Refresh cuts. Shots at matching start times keep their edits.'
            : 'Build the first timeline using the pictures in Sources.';
        return action(this, 'Detect scenes', 'detect', cutRule(this.config.detection) + ' ' + detail);
    }
    timing(page) {
        const c = this.config, v = c.video, d = c.detection, s = this.row;
        if (page === 'Cuts') {
            if (!s) return [this.link('Project','Build','Build a timeline →')];
            const t = times(c.shots), i = this.index + 1, fps = this.fps;
            const items = [card('Shot ' + i + ' · ' + numberText(t[i-1]) + ' – ' + numberText(t[i]) + ' s',
                this.number(s,'duration','Seconds',.001,.001), el('span','ct-hint','Changing the duration moves all later shots.'))];
            if (i < c.shots.length) {
                const cut = Math.round(t[i] * fps), low = Math.floor(t[i-1] * fps + 1e-6) + 1, high = Math.ceil(t[i+1] * fps - 1e-6) - 1;
                const move = frame => {
                    if (low > high) return;
                    const value = clamp(frame, low, high);
                    this.edit(state => {
                        state.moveBoundary(i, value / fps);
                        if (!this.pinned) this.position = Math.max(t[i-1], (value - 1) / fps);
                    });
                };
                const input = el('input');
                Object.assign(input,{type:'number', min:low, max:high, value:cut, disabled:low>high});
                input.onchange = () => { if (input.checkValidity() && input.value) move(input.valueAsNumber); else input.value = cut; };
                const prev = button('− 1 frame','Move the cut earlier.', () => move(cut - 1));
                const next = button('+ 1 frame','Move the cut later.', () => move(cut + 1));
                prev.disabled = cut <= low;
                next.disabled = cut >= high;
                items.push(card('Cut to shot ' + (i + 1), caption('Cut frame',input,'Preserve the combined length of both shots.'),
                    row(prev,next),el('span','ct-hint','Drag a divider on the timeline or nudge this cut by one frame.')));
            }
            items.push(toggle('Snap to frames',this.snap,() => { this.snap = !this.snap; this.open('Timing'); },
                'Snap the playhead to nearby cuts and align cuts to whole frames.'));
            return items;
        }
        if (page === 'Detection') return [
            card('Video uses', row(...Object.keys(videoTips).map(key => this.check(v,key,key,videoTips[key])))),
            card('Scene detection', this.choice(d,'mode','Cuts',['combined','manual','automatic']),
                this.number(d,'threshold','Threshold',.01), this.check(d,'gradual','Gradual transitions',fieldTips.gradual),
                this.number(d,'minimum','Min frames',1,1), this.number(d,'limit','Cuts/s (−1 = all)',-1,1),
                this.number(d,'samples','Samples',2,1,64), this.number(d,'sample_fps','Sample fps',.1,.1,120),
                this.text(d,'manual','Manual cuts (seconds)','2, 4.5, 9.25'), this.detectButton(), el('span','ct-hint',cutRule(d)))];
        if (page === 'Audio') return [
            card('Track routing',this.audioChoice('master','Master'),this.audioChoice('timing_audio','Timing'),
                this.audioChoice('conditioning_audio','Conditioning'),this.audioChoice('soundtrack','Soundtrack'),
                this.audioChoice('activity_audio','Activity'),
                this.choice(c.audio,'fit','Mismatch',{pad:'Pad silence',trim:'Trim excess',repeat:'Repeat'})),
            card('Duration and distribution', this.choice(c.audio,'switch','Distribute shots',['Even spacing','Activity resumes','Silence starts']),
                this.number(c.audio,'search','Search (s)',0,.1,30),
                action(this,'Fit duration','retime','Scale all shots to match the video, timing track or connected storyboard duration.'))];
        const transition = card('Default transition',this.effects(c.transition),
            el('span','ct-hint','Applies to cuts without a shot override.'));
        if (s) transition.append(this.link('Shots','Transition','Outgoing transition for shot ' + (this.index+1) + ' →'));
        return [transition];
    }
    get referenceMode() {
        const planning = this.config.planning;
        const wan = this.controller.spec.planning.wanFamilies?.[planning.model];
        return wan ? planning[wan.mode] : planning.model === 'Native LTX 2.5' ? planning.ltx_mode : null;
    }
    reference() {
        const options = { '': 'No reference' };
        for (const m of this.config.media) if (m.kind === 'image' && !m.end_for) options[m.id] = this.name(m);
        const mode = this.referenceMode;
        const text = mode === 'Text to video';
        const ref = row(this.choice(this.row,'image',text ? 'Draft reference' : 'Reference', options,
            text ? 'Available to Smart LM only. No picture is sent to the sampler.' : undefined),shotPicture(this,this.row));
        ref.classList.add('ct-reference');
        const { planning, studio, image_assignment, media } = this.config;
        const h3End = studio && planning.model.includes('H3') && !this.controller.spec.planning.guides[planning.model]
            && planning.guidance === 'First and last' && image_assignment !== 'Per source clip';
        const vaceEnd = studio && planning.model === 'WAN VACE' && planning.motion[planning.model].reference_mode?.startsWith('First and last');
        if (mode === 'First and last' || h3End || vaceEnd) {
            const key = h3End ? 'h3_end' : vaceEnd ? 'vace_end' : planning.model === 'Native LTX 2.5' ? 'ltx_end' : 'wan_end';
            const paired = media.find(m => m.end_for && m.end_for === this.row.image);
            const choices = { ...options, '': paired ? 'Paired · ' + this.name(paired) : 'Next reference' };
            for (const m of media) if (m.end_for) choices[m.id] = this.name(m);
            const end = this.choice(this.row, key, 'Last frame', choices,
                'Choose a shot override or use the paired last image. Without a pair the next shot supplies the end. The final shot uses the following library picture or its own start.');
            const fields = el('div', 'ct-stack');
            fields.append(ref, end);
            return fields;
        }
        return ref;
    }
    writerTools() {
        const c = this.config, s = this.row;
        const setup = button('Setup…','Choose models, tasks and token limits for analysis and prompt drafts.',
            () => this.setupWriter(), 'Smart LM setup');
        setup.setAttribute('aria-haspopup','dialog');
        const editor = c.studio ? 'Timeline Studio' : 'Timeline Creator';
        const items = [card('Smart LM · ' + (c.writer_mode === 'creator' ? editor : 'Connected loader'),setup)];
        if (s) {
            const tools = row();
            for (const [label,name,tip] of [
                ['Draft','draft','Suggest a prompt based on this shot, its duration and its reference.'],
                ['Rewrite','rewrite','Refine this prompt without sending the reference picture.'],
                ['Analyze shot','inspect','Analyze this shot using the analysis task from Setup.'],
            ]) {
                const b = button(label,s.locked ? 'Unlock the prompt to use Smart LM.' : tip,() => this.run(name), label + ' with Smart LM');
                b.disabled = s.locked;
                tools.append(b);
            }
            const restore = button('Restore','Replace the prompt with its original description.',
                () => this.edit(() => { s.prompt = s.original; }), 'Restore the original description');
            restore.disabled = s.locked;
            tools.append(restore);
            items.push(card('Shot ' + (this.index+1),tools,this.link('Shots','Editor','Review prompt and draft →')));
        }
        items.push(card('Batch actions',
            el('span','ct-hint','For ordered prompts, click Build timeline first. Generate prompts uses each shot’s text. Analyze sources describes the images or footage and ignores the prompt list.'),
            row(action(this,'Analyze sources','analyze','Describe the media in unlocked shots. This skips ordered prompts. Target Appearance combines video movement and the assigned picture.'),
                action(this,'Analyze changed','changed','Analyze shots with new timing, media, sampling or analysis settings.')),
            row(action(this,'Generate prompts','generate','Write drafts using the shot text and assigned pictures. Build the timeline first to use ordered prompts.'),
                action(this,'Generate missing','missing','Write drafts only for unlocked shots with an empty prompt. Shots with ordered prompts are skipped.'))));
        return items;
    }
    inspector(page) {
        const s = this.row, c = this.config, shots = c.shots;
        if (page === 'Smart LM') return this.writerTools();
        if (!s) return [card('Start with a shot or drop a source', el('span','ct-hint','Build timeline reads connected media and ordered prompts.'),
            button('+ Shot','Start the timeline with a blank shot of the default length.', () => this.change('add'),'Create the first shot'),
            this.link('Sources','Media','Add media →'),this.link('Project','Build','Build options →'))];
        if (page === 'Saved') {
            const saved = this.ui.saved_parts ?? c.parts ?? [];
            const prompts = saved.filter(p => p.prompt && p.shots.includes(s.id)).map(p => p.prompt);
            return [this.section('Saved render prompts',el('div','ct-saved',prompts.join('\n\n') || 'No saved prompt for this shot.'),
                'Original render prompts for the parts that cover this shot.')];
        }
        if (page === 'Transition') {
            const override = toggle('Transition override',!!s.transition,() => this.edit(() => {
                if (s.transition) delete s.transition;
                else s.transition = clone(c.transition);
            }), 'Customize only the transition to the following shot.');
            const effects = this.effects(s.transition ?? c.transition);
            if (!s.transition) for (const field of effects.querySelectorAll('input,select')) field.disabled = true;
            return [card('Shot ' + (this.index+1) + (shots[this.index+1] ? ' → ' + (this.index+2) : ' · End'),
                override,effects,this.link('Timing','Transitions','Default transition →'))];
        }
        const drafts = shots.filter(shot => !shot.locked && shot.draft != null);
        const pending = button('Next draft · ' + drafts.length,'Jump to the next unlocked draft.',() => {
            const next = drafts.find(shot => shots.indexOf(shot) > this.index) ?? drafts[0];
            this.jump(shots.indexOf(next),true);
        },'Next draft');
        pending.disabled = !drafts.length;
        const top = row(el('strong','ct-grow','Shot ' + (this.index+1) + ' / ' + shots.length),pending,
            this.check(s,'locked','Lock','Protect this prompt from editing, analysis and drafting. Assign images also keeps this reference.'));
        const fields = el('div','ct-shot-fields');
        const seconds = this.number(s,'duration','Seconds',.001,.001);
        seconds.append(el('small','ct-hint', Math.round(s.duration * this.fps) + ' frames'));
        fields.append(seconds,this.reference());
        const prompt = this.text(s,'prompt','Shot prompt','Describe the action, composition and camera…');
        prompt.className = 'ct-prompt';
        const editor = el('section','ct-card ct-editor');
        editor.append(top,fields,prompt);
        const smart = el('section','ct-card ct-drafts');
        smart.append(row(el('strong','ct-grow','Smart LM'),el('span','ct-count',s.draft != null ? 'Draft' : 'No pending draft')));
        if (s.draft != null) {
            const accept = button('Apply to shot ' + (this.index+1),'Replace just this prompt.',() => this.applyDrafts([s]),'Accept the reviewed draft');
            accept.disabled = s.locked;
            const all = button('Apply all · ' + drafts.length,'Apply drafts for every unlocked shot.',() => this.applyDrafts(shots),'Apply all');
            all.disabled = !drafts.length;
            const draft = this.text(s,'draft','Reviewed draft');
            draft.className = 'ct-prompt';
            smart.append(draft,row(accept,button('Discard','Keep the prompt and discard this draft.',
                () => this.edit(() => { delete s.draft; })),el('span','ct-grow'),all));
        } else smart.append(this.link('Shots','Smart LM','Draft, rewrite or analyze →'));
        return [editor,smart];
    }
    applyDrafts(rows) {
        this.edit(() => {
            for (const s of rows) if (!s.locked && s.draft != null) {
                s.prompt = s.draft; delete s.draft;
            }
        });
    }
    get previewAction() { return Object.hasOwn(previewOptions(this), this.previewSource) ? this.previewSource : 'preview'; }
    seek(value, fromPlayer = false) {
        // A paused seek can echo the browser's rounded timestamp. Keep the
        // exact requested position across redraws and subsequent edits.
        if (fromPlayer && this.player?.paused && Math.abs(value - this.position) < 3e-6) value = this.position;
        const time = this.position = clamp(value, 0, this.total);
        this.head.style.left = (this.total ? time / this.total * 100 : 0) + '%';
        const frame = Math.floor(time * this.fps + 1e-6);
        this.readout.textContent = [Math.floor(time/60),Math.floor(time)%60,frame%this.fps].map(n => String(n).padStart(2,'0')).join(':');
        this.readout.title = numberText(time) + ' s · frame ' + frame;
        const index = this.atTime();
        seekPreview(this, time, index, fromPlayer);
        if (fromPlayer) this.select(index);
        this.syncTools();
        if (fromPlayer) this.follow();
    }
    pausePreview() {
        cancelAnimationFrame(this.frame); this.frame = null;
        this.player?.pause();
        this.setPlaying?.(false);
    }
    play() {
        if (this.playing) return this.pausePreview();
        if (!this.total) return;
        if (this.position >= this.total) { this.seek(0); this.select(0); }
        if (this.player && !this.referenceOnly) {
            const video = this.player;
            video.play().catch(error => {
                if (video === this.player && error.name !== 'AbortError') this.status.textContent = error.message;
            });
            return;
        }
        // Silent local review uses the same presentation clock as the prepared movie.
        const start = performance.now() - this.position * 1000;
        this.setPlaying(true);
        const tick = now => {
            this.seek((now - start) / 1000, true);
            if (this.position >= this.total) this.pausePreview();
            else this.frame = requestAnimationFrame(tick);
        };
        this.frame = requestAnimationFrame(tick);
    }
    setupWriter() {
        if (!this.writerDialog?.open) this.writerDialog = openWriterSetup(this);
    }
    async run(action) {
        this.pausePreview();
        this.status.textContent = action === this.previewAction ? 'Building preview…' : 'Preparing…';
        try { await this.submit(action); }
        catch (error) { this.pending = null; this.status.textContent = error.message; }
    }
    reviewedKey(config) {
        return this.review && this.review.edit === renderKey(config) ? this.review.key : undefined;
    }
    executed(packet) {
        const job = this.pending;
        if (!packet || !job || (job.token ?? '') !== packet.request) return;
        if (job.before !== this.controller.value()) {
            this.status.textContent = 'The edit changed during preparation. Run again to refresh.'; this.pending = null; return;
        }
        this.ui = { ...packet };
        // Only a matching execution may release the next queue. Never serialize this
        // approval or compare against the pre-build state, which may have no shots yet.
        if (packet.review_key) this.review = {edit:renderKey(packet.state), key:packet.review_key};
        const firstTimeline = !this.config.shots.length && packet.state.shots.length;
        if (job.action === 'parts') {
            this.tab = 'Render'; this.active.Render = 'Parts';
            this.tracks.parts = true;
        } else if (firstTimeline && this.tab === 'Project' && (packet.preview || job.action === 'build')) {
            this.tab = 'Shots'; this.active.Shots = 'Editor';
        }
        if (packet.preview) {
            this.referenceOnly = this.pinned = false;
            this.index = this.position = 0;
            this.previewSource = packet.preview.source;
        } else if (packet.drafts_ready && packet.targets.length) {
            this.tab = 'Shots'; this.active.Shots = 'Editor';
            this.index = packet.state.shots.findIndex(s => s.id === packet.targets[0]);
            this.position = times(packet.state.shots)[this.index] ?? 0;
        }
        this.controller.edit(state => {
            state.remember();
            state.config = packet.state;
            rememberCanvas(this);
        });
        if (job.action === 'parts') {
            const tracks = this.shell.querySelector('.ct-scroll');
            tracks.scrollTop = tracks.scrollHeight;
        }
        if (packet.drafts_ready) {
            this.pending = null;
            const count = packet.targets.length;
            const ready = count ? count + ' draft' + (count === 1 ? '' : 's') + ' ready. Review under Shots → Editor.' : '';
            this.status.textContent = [ready, ...(packet.warnings ?? [])].filter(Boolean).join(' · ');
            return;
        }
        if (!packet.targets.length) {
            if (['inspect', 'analyze', 'changed', 'draft', 'generate', 'missing', 'rewrite'].includes(job.action)) {
                this.status.textContent = 'No unlocked shots match this action.';
            }
            this.pending = null;
            return;
        }
        job.before = this.controller.value();
        this.status.textContent = 'Waiting for Smart LM review…';
    }
    reviewed(event) {
        const job = this.pending;
        if (!job || !this.ui.targets?.length || String(event.node) !== job.target || event.prompt_id !== job.promptId) return;
        const result = event.output?.prompt_review?.[0];
        if (!result) return;
        this.pending = null;
        if (this.controller.value() !== job.before || result.texts.length !== this.ui.targets.length) {
            this.status.textContent = 'Drafts no longer match the selected shots. Prepare again.'; return;
        }
        this.tab = 'Shots'; this.active.Shots = 'Editor';
        this.edit(() => {
            this.ui.targets.forEach((id, i) => {
                const s = this.config.shots.find(row => row.id === id);
                if (!s || s.locked) return;
                if (['inspect', 'analyze', 'changed'].includes(job.action)) {
                    s.original = result.originals[i]; s.analysis_key = s.source_key;
                }
                s.draft = result.texts[i];
            });
            this.index = this.config.shots.findIndex(s => s.id === this.ui.targets[0]);
            this.position = times(this.config.shots)[this.index];
        });
    }
    newProject() {
        this.pinned = this.referenceOnly = false;
        this.tracks = {};
        this.tab = 'Project'; this.active.Project = 'Direction';
        this.pausePreview(); this.ui = {}; this.pending = null; this.review = null; this.index = this.position = 0;
        this.openSource = {}; this.previewSource = 'preview';
        this.edit(state => {
            const { planning, preprocess, image_assignment, image_fit, guide_opening, remove_opening_flash } = state.config;
            state.config = { ...JSON.parse(this.defaults), ...writerSettings(state.config) };
            if (preprocess) state.config.preprocess = preprocess;
            if (image_assignment) state.config.image_assignment = image_assignment;
            if (image_fit) state.config.image_fit = image_fit;
            if (guide_opening != null) state.config.guide_opening = guide_opening;
            if (remove_opening_flash != null) state.config.remove_opening_flash = remove_opening_flash;
            state.config.planning = planning;
            if (this.controller.spec.shotSeconds) state.config.duration = this.controller.spec.shotSeconds[planning.model];
            state.config.video.motion = !!this.controller.spec.planning.guides[planning.model];
        });
    }
    render() {
        this.sizes.close();
        this.pausePreview();
        this.root.querySelectorAll('audio,video').forEach(item => {
            item.pause(); item.removeAttribute('src'); item.load();
        });
        if (!this.events || this.events.signal.aborted) {
            this.events = new AbortController();
            const signal = this.events.signal;
            api.addEventListener('executed', ({detail}) => {
                const root = app.rootGraph ?? app.graph;
                if (detail.workflow_id && root.id && detail.workflow_id !== root.id) return;
                if (!this.pending) return;
                if (detail.output?.creator) {
                    let target;
                    try { target = executionTarget(root, this.controller.node); } catch { return; }
                    if (String(detail.display_node ?? detail.node) === target) this.executed(detail.output.creator[0]);
                } else this.reviewed(detail);
            }, { signal });
            for (const name of ['execution_interrupted', 'execution_error']) api.addEventListener(name, ({detail}) => {
                if (this.pending && this.pending.promptId === detail.prompt_id) this.failed(detail);
            }, { signal });
        }
        this.rememberScroll();
        const view = this.shell?.querySelector('.ct-scroll');
        this.index = Math.max(0, Math.min(this.index, this.config.shots.length - 1));
        this.tab ??= this.row ? 'Shots' : 'Project';
        if (!this.row) this.pinned = false;
        if (!this.body) this.zoom = clamp(Math.ceil(this.config.shots.length / 8), 1, 12);
        const left = view?.scrollLeft ?? 0, top = view?.scrollTop ?? 0;
        this.renderLayout();
        const tracks = this.shell.querySelector('.ct-scroll');
        tracks.scrollTo(left,top);
        this.seek(this.position);
        this.syncSelection();
    }
    renderLayout() { renderLayout(this); }
    failed(detail) {
        this.pending = null;
        this.status.textContent = detail.exception_message || 'Preparation interrupted.';
    }
    showStatus() {
        const c = this.config;
        if (!c.stop) this.review = null;
        if (c.pending_images) {
            this.status.textContent = 'Image changes pending · Use Build timeline in Sources or Project';
            return;
        }
        let next = 'Ready to render';
        if (c.stop && !this.reviewedKey(c)) next = 'Review before rendering';
        else if (c.stop && this.ui.action !== 'continue') next = 'Queue again to continue';
        const size = canvasLabel(this) || (c.shots.some(s => s.image) ? 'Build preview to get input size' : '');
        this.status.textContent = [...(this.ui.warnings ?? []), c.run ? c.run.family + ' · ' + c.run.completed + ' completed parts' : '',
            size, next].filter(Boolean).join('   ·   ');
    }
    syncSummaries() {
        if (!this.pending) this.showStatus();
        if (this.player && !this.ui.preview) {
            this.player.removeAttribute('src'); this.player.load();
            this.root.querySelector('.ct-monitor')?.replaceWith(previewPanel(this));
            this.seek(this.position);
        }
        if (!this.ui.report) this.root.querySelector('.ct-summary')?.remove();
        if (!this.config.parts) {
            this.root.querySelector('.ct-render-parts')?.remove();
            const parts = this.shell.querySelector('[data-toggle="parts"]');
            parts.disabled = true;
            parts.setAttribute('aria-pressed', 'false');
        }
        const cell = this.root.querySelector('.ct-lane[data-track=prompts]')?.querySelectorAll('.ct-cell')[this.index];
        if (cell && this.row) cell.title = cell.textContent = (this.row.locked ? '◆ ' : '') + (this.row.prompt || 'Empty');
        const redo = this.root.querySelector('[aria-label="Redo"]');
        if (redo) redo.disabled = !this.controller.state.redo.length;
        const undo = this.root.querySelector('[aria-label="Undo"]');
        if (undo) undo.disabled = !this.controller.state.undo.length;
    }
    dispose() {
        this.textSizes.disconnect();
        this.sizes.close();
        this.popup?.close();
        collapse(this);
        this.scrolls.clear(); this.body = null;
        this.active = {}; this.tab = null; this.tracks = {};
        this.pinned = this.referenceOnly = false;
        this.rulerObserver?.disconnect();
        if (this.template?.open) this.template.close();
        this.writerDialog?.close();
        this.pausePreview(); this.events?.abort(); this.pending = null; this.review = null;
        this.ui = {}; this.openSource = {}; this.previewSource = 'preview';
        this.index = this.position = 0;
        this.root.querySelectorAll('audio,video').forEach(item => { item.pause(); item.removeAttribute('src'); item.load(); });
    }
}
