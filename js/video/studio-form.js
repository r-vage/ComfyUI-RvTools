/** Per-node Studio state. The serialized document never contains preview URLs or the take library. */
import { app, api } from '../comfy/index.js';
import { enableCanvasPan } from '../panels/editor-pan.js';
import { element as el } from '../panels/panel-controls.js';
import { nextSeed, randomSeed, validSeed } from '../panels/panel-seed.js';
import { BrowserTextSizes } from '../panels/panel-text-layout.js';
import { executionTarget, saveQueuedConfiguration } from '../shared/execution-scope.js';
import { CreatorForm } from './creator-form.js';
import { clone, CreatorState, planningWithDefaults, times, uid } from './creator-state.js';
import { button, describe, overlay, row } from './creator-help.js';
import { card, expand } from './creator-layout.js';
import { reviewKey, seekVideo } from './creator-preview.js';
import { frameReferences, canvasLabel, rememberCanvas } from './creator-sizing.js';
import { sections, hint, label } from './studio-sections.js';
import { monitor, showProgress, showTakes, tracks } from './studio-monitor.js';
import { enableMediaDrops, preparationKeys } from './studio-media.js';

const sending = new Set(['resume', 'retake']);
const editing = new Set(['Cuts', 'Editor', 'Assignment', 'Transition', 'Group', 'Smart LM', 'Takes']);
const write = new Set(['generate', 'missing', 'draft', 'rewrite', 'analyze', 'changed', 'inspect']);
const root = () => app.rootGraph ?? app.graph;

function nearestFrame(value) {
    // Match creator_planner.project: half frames round to the even frame.
    const lower = Math.floor(value);
    return Math.abs(value - lower - 0.5) < 1e-8 ? lower + lower % 2 : Math.round(value);
}

// A timing edit retires the displayed plan before Python sees the new draft.
// Retain just the edited shot groups and their one-based split numbers.
function rememberPartEdits(studio, parts) {
    const edited = new Set([...Object.keys(studio.overrides), ...Object.keys(studio.seeds)]);
    if (!edited.size) {
        delete studio.override_groups;
        return;
    }
    if (!parts?.length) return;
    const seen = new Map();
    studio.override_groups = {};
    parts.forEach(({ shots }, i) => {
        const key = JSON.stringify(shots);
        const split = (seen.get(key) ?? 0) + 1;
        seen.set(key, split);
        if (edited.has(String(i + 1))) studio.override_groups[i + 1] = [shots, split];
    });
}
const geometry = c =>
    JSON.stringify([
        c.planning,
        c.planning.guidance === 'First and last' && c.image_assignment === 'Per source clip',
        c.width,
        c.height,
        c.resolution,
        c.aspect,
        c.shots.map(s => {
            const rule = s.transition || c.transition || {};
            return [s.id, s.duration, s.image, s.ltx_end, s.wan_end, s.h3_end, s.vace_end, rule.motion, rule.influence];
        }),
    ]);
const partText = t =>
    t?.settings?.steps
        ? t.settings.steps +
          ' steps · ' +
          t.settings.sampler_name +
          ' / ' +
          t.settings.scheduler +
          ' · CFG ' +
          t.settings.cfg
        : 'Imported take';
const actionButton = (key, title, tip, action, style = '') => {
    const b = button(title, tip, action);
    b.className = ('vs-' + key + ' ' + style).trim();
    return b;
};

const panArea = target => target.matches(
    '.ct-bar, .ct-grow, .ct-body, .vs-review, .vs-takes, .ct-toolbar, footer.ct-line, .ct-status, ' +
    '.ct-body :is(.task-list, .task-stack, .ct-card, .ct-section, .ct-stack, .ct-line, .ct-title), ' +
    '.ct-body :is(.ct-card, .ct-line) > strong'
);

export class StudioState extends CreatorState {
    constructor(raw, spec, editor) {
        super(raw, spec, editor);
        this.config.studio.sampler = { guided_shift: 0, ...spec.planning.wanSampler, ...this.config.studio.sampler };
        // Older copies of an N/A sound take included this render-only flag.
        delete this.config.studio.sampler.decode_audio;
        delete this.config.operation;
        this.config.writer_mode = 'creator';
        this.config.stop = true;
    }
}

export class StudioForm extends CreatorForm {
    constructor(controller) {
        super(controller);
        this.mediaDrops = new WeakMap();
        this.root.classList.add('rv-creator');
        this.textSizes = new BrowserTextSizes('VideoTimelineStudio');
        this.resetView();
    }
    resetView() {
        this.mode = 'edit';
        this.browse = new Map();
        this.parts = [];
        this.runs = [];
        this.tab = 'Project';
        this.focus = 'Home';
        this.active = {};
        this.tracks = { parts: true, prompts: false };
        this.scope = 'one';
        this.partIndex = null;
        this.watched = null;
        this.job = null;
        this.projects = [];
        this.uploading = false;
        this.dirty = false;
        this.clips = [];
        this.playlist = null;
    }
    get stacked() {
        return this.controller.state.editor.layout === 'stacked';
    }
    get total() {
        return !this.config.shots.length && this.ui.preview?.footage ? this.ui.video_duration : super.total;
    }
    get previewBoundaries() {
        return this.mode === 'edit' || this.mode === 'live' ? super.previewBoundaries : this.cutBoundaries;
    }
    get videos() {
        const c = this.config;
        const clips = super.videos;
        if (!c.media.some(m => m.kind === 'video')) {
            const item = [c.preprocess?.remove_background && c.prepared?.foreground,
                c.video.motion && c.preprocess?.prepare_guide && c.prepared?.guide]
                .find(slot => slot?.duration && !slot.key && !slot.missing);
            if (item) clips.push({ item, length: item.duration });
        }
        if (!c.tail_trim || !c.shots.length) return clips;
        // Match the source range used for preview, analysis and motion guidance across the whole playlist.
        const { frames, total, fps } = c.tail_trim;
        let remaining = clips.some(clip => clip.item.binding === 'saved-motion')
            ? (total - frames) / fps
            : clips.reduce((sum, clip) => sum + clip.length, 0) * (total - frames) / total;
        return clips.filter(clip => {
            clip.length = Math.min(clip.length, remaining);
            remaining -= clip.length;
            return clip.length > 0;
        });
    }
    get current() {
        const matches = p => p?.shots.includes(this.row?.id);
        const explicit = this.parts[this.partIndex];
        return matches(explicit) ? explicit : (this.parts.find(matches) ?? this.parts[0]);
    }
    get selected() {
        const p = this.current;
        return p?.takes.find(t => t.id === this.browse.get(p.i)) ?? p?.takes[p.pick] ?? p?.takes.at(-1);
    }
    get completed() {
        return this.config.run?.completed || 0;
    }
    get cutTotal() {
        if (!this.config.run) return this.parts.length;
        return this.ui.takes?.length ?? this.config.run.total ?? this.ui.saved_parts?.length;
    }
    get timelineLocked() {
        return !!(this.config.studio.path || this.config.run);
    }
    get canResetTimeline() {
        return !this.pending && !this.uploading && (this.timelineLocked || this.config.shots.length > 0);
    }
    get rendering() {
        return sending.has(this.pending?.action);
    }
    loaderSettings() {
        return Promise.resolve({});
    }
    rebuild() {
        const ids = new Map(this.config.shots.map((s, i) => [s.id, i]));
        // The catalog is indexed by the saved run. Calculate parts may have
        // split or regrouped the draft without changing a single saved take.
        const saved = this.ui.saved_parts;
        this.sameCut = !this.config.run || saved?.length === this.config.parts?.length;
        this.parts = (this.config.parts || []).map((part, i) => {
            const from = ids.get(part.shots[0]) ?? 0,
                to = (ids.get(part.shots.at(-1)) ?? from) + 1;
            const original = saved?.[i];
            const matches = original && original.start === part.start && original.count === part.count &&
                original.shots.length === part.shots.length && original.shots.every((id, j) => id === part.shots[j]);
            if (this.config.run && !matches) this.sameCut = false;
            const takes = matches ? this.ui.takes?.[i] ?? [] : [];
            return {
                ...part,
                i,
                from,
                to,
                range: to === from + 1 ? String(to) : from + 1 + '–' + to,
                end: part.start + part.count,
                takes,
                pick: takes.findIndex(t => t.picked),
            };
        });
        this.cutBoundaries = null;
        if (this.sameCut && this.parts.length) {
            // The rendered cut runs on whole frames. Keep the first part's
            // start for split shots and project internal cuts of grouped parts.
            const cuts = times(this.config.shots).map(t => nearestFrame(t * this.fps));
            for (const p of this.parts) {
                if (!p.i || this.parts[p.i - 1].to <= p.from) cuts[p.from] = p.start;
            }
            cuts[cuts.length - 1] = this.parts.at(-1).end;
            this.cutBoundaries = cuts;
        }
        if (!this.sameCut) this.scope = 'one';
        this.sections = sections(this);
    }
    link(tab, id, label) {
        const [group, page] = this.sections.jump(tab, id);
        return button(label, 'Go to ' + group + ' → ' + this.sections.shortLabels[page], () => this.open(group, page));
    }
    open(tab, id) {
        this.sizes.close();
        this.rememberScroll();
        this.folded = false;
        const [group, page] = this.sections.jump(tab, id);
        this.tab = group;
        this.focus = id ? page : this.active[group] || this.sections.first(group);
        this.active[group] = this.focus;
        if (id) this.scrolls.delete(this.tab + '.' + this.focus);
        this.sections.showInspector();
    }
    edit(action, redraw = true, remember = true) {
        if (this.pending) return;
        this.controller.edit(state => {
            const before = geometry(state.config),
                parts = state.config.parts,
                slots = state.config.prepared,
                prepared = slots && !state.config.run && preparationKeys(state.config, this.fps),
                source = reviewKey(state.config),
                sound = state.config.sound;
            if (remember) state.remember();
            action(state);
            if (prepared && slots === state.config.prepared) {
                const next = preparationKeys(state.config, this.fps);
                for (const [role, slot] of Object.entries(slots)) {
                    if (slot.key && next[role] !== prepared[role]) delete slots[role];
                }
            }
            if (before !== geometry(state.config)) {
                rememberPartEdits(state.config.studio, parts);
                delete state.config.parts;
                delete this.ui.report;
                this.partIndex = null;
                this.mode = 'edit';
            }
            if (source !== reviewKey(state.config) || sound !== state.config.sound) {
                delete this.ui.preview;
                delete this.ui.cut;
                delete this.ui.candidate;
                this.pausePreview();
            }
            this.dirty = true;
        }, redraw);
    }
    change(action) {
        this.edit(state => {
            this.index = Math.max(0, state.change(action, this.index, this.position));
            this.position = times(this.config.shots)[this.index] || 0;
        });
        this.open('Prompts', 'Editor');
    }
    select(i, force = false) {
        if (!this.config.shots[i] || (!force && this.pinned)) return;
        // A single shot can span several parts. At the end of playback keep
        // the final frame selected instead of falling back to the first split.
        const lastFrame = (this.parts.at(-1)?.end ?? 0) - 1;
        const frame = Math.min(Math.floor(this.position * this.fps + 1e-6), lastFrame);
        const active = this.parts[this.partIndex];
        if (!force && i === this.index && (!this.parts.length || (active && frame >= active.start && frame < active.end)))
            return;
        this.index = i;
        this.partIndex = this.parts.findIndex(p => frame >= p.start && frame < p.end);
        if (editing.has(this.focus)) this.sections.showInspector();
        this.syncSelection();
    }
    syncSelection() {
        super.syncSelection();
        for (const cell of this.shell.querySelectorAll('[data-part]'))
            cell.classList.toggle('focus', +cell.dataset.part === this.current?.i);
        showTakes(this);
        this.syncSummaries();
    }
    goPart(i) {
        const p = this.parts[i];
        if (!p) return;
        this.pausePreview();
        this.index = p.from;
        this.partIndex = i;
        // A raw source cut may lie just after the first frame of the rendered part.
        this.position = this.ui.preview?.boundaries || this.selected ? p.start / this.fps : this.partBounds[i];
        this.open('Render', 'Takes');
        if (this.config.studio.path && !this.ui.takes && !this.pending) return this.run('refresh');
        this.view(this.selected ? 'take' : 'edit');
        this.follow();
    }
    jump(i, force = false) {
        if (!this.config.shots[i]) return;
        // A partial movie clamps later seeks to its end, which would select
        // the first unfinished shot instead of the one the user clicked.
        const end = this.clips.at(-1)?.end ?? this.parts[this.completed - 1]?.end;
        const inCut = this.mode === 'cut' && this.cutBoundaries?.[i] < end;
        if (this.mode !== 'edit' && !inCut) this.view('edit');
        super.jump(i, force);
    }
    stepPrompt(offset) {
        // The editor can be pinned to a different shot from the playhead.
        const index = this.index + offset;
        const shot = this.config.shots[index];
        if (!shot) return;
        const picture = this.config.media.find(m => m.id === shot.image);
        const reference = !!this.url(picture);
        if (this.mode !== 'edit' || this.referenceOnly !== reference) {
            this.referenceOnly = reference;
            this.view('edit');
        }
        this.jump(index, true);
        const buttons = this.body.querySelectorAll('.vs-shot-nav button');
        const next = offset > 0 ? 1 : 0;
        (buttons[next].disabled ? buttons[1 - next] : buttons[next]).focus({ preventScroll: true });
    }
    seek(value, fromPlayer = false) {
        if (this.playlist) {
            // The movie clock restarts at zero for each freshly decoded part.
            if (fromPlayer) value += this.playlist.start / this.fps;
            else value = this.playlist.seek(value);
            return super.seek(value, true);
        }
        const p = this.current;
        if (fromPlayer && p && ['join', 'take', 'compare'].includes(this.mode)) {
            const [a, b] = this.span();
            if (value >= b - 0.001 && this.player && !this.player.paused) {
                seekVideo(this.player, a);
                value = a;
            }
        }
        if (this.comparison && Math.abs(this.comparison.currentTime - value) > 0.06)
            seekVideo(this.comparison, value);
        super.seek(value, fromPlayer);
    }
    span() {
        const p = this.current;
        if (!p) return [0, this.total];
        if (this.mode === 'join') {
            const boundary = (p.i + 1 < this.completed ? p.end : p.start) / this.fps;
            return [Math.max(0, boundary - 1), Math.min(this.total, boundary + 1)];
        }
        const last = this.rangeTakes().at(-1);
        const end = last ? last.start + last.count : p.end;
        return [p.start / this.fps, end / this.fps];
    }
    available(id) {
        if (id === 'edit') return true;
        if (id === 'live') return this.rendering;
        if (id === 'cut') return this.clips.length > 0 || (!!this.completed && (!this.rendering || !!this.ui.cut));
        if (!this.selected) return false;
        if (id === 'compare') return this.hasCandidate();
        if (id === 'join') return this.completed > 1;
        return true;
    }
    view(mode) {
        if (!this.available(mode)) return;
        this.pausePreview();
        const candidate = mode !== 'cut' && this.hasCandidate();
        if (
            !['edit', 'live'].includes(mode) &&
            !(mode === 'cut' && this.clips.length) &&
            (!this.ui.cut || (candidate && this.watched !== this.selected.id))
        ) {
            if (this.pending) {
                this.status.textContent = 'Finish the active queue before requesting another preview.';
                return;
            }
            this.nextView = mode;
            return this.run('watch', candidate ? this.selection() : {});
        }
        this.mode = mode;
        if (mode !== 'edit') this.referenceOnly = false;
        if (mode === 'cut') this.position = 0;
        if (['join', 'compare', 'take'].includes(mode)) {
            this.position = this.span()[0];
            this.pinned = true;
        }
        this.render();
    }
    grouped(p) {
        const custom = this.config.studio.overrides[p.i + 1];
        // A refresh or project save returns checkpoint prompts in saved order.
        if (!custom && !this.sameCut && !this.ui.protected) return 'Calculate parts to assemble this prompt.';
        if (custom === '') return this.ui.grouped?.[p.i] ?? 'Calculate parts to rebuild this prompt.';
        return custom ?? this.ui.effective?.[p.i] ?? p.prompt ?? 'Calculate parts to assemble this prompt.';
    }
    openGroup() {
        const p = this.current;
        if (!p) return;
        if (this.dirty || !this.ui.protected) {
            this.afterPlan = p.i;
            return this.run('parts');
        }
        const text = describe(
            el('textarea', 'group-text'),
            'Final render text for this part. Manual edits override the combined shot prompts.'
        );
        this.textSizes.attach(text, 'group');
        text.value = this.grouped(p) || this.ui.grouped[p.i];
        const built = this.ui.grouped[p.i];
        const box = overlay(this, 'Part ' + (p.i + 1) + ' · Shots ' + p.range, 'vs-pop');
        box.append(
            hint(
                'This text includes timing and any hidden lead-in. Rebuild to replace a saved override with current shot prompts.'
            ),
            text,
            row(
                button(
                    'Rebuild from shots',
                    'Use the current shot drafts and global direction instead of a manual override.',
                    () => (text.value = built)
                ),
                button('Apply to draft', 'Use this prompt for the next render. Existing takes stay unchanged.', () => {
                    if (!text.value.trim()) {
                        text.focus();
                        return;
                    }
                    box.close();
                    this.edit(() => (this.config.studio.overrides[p.i + 1] = text.value === built ? '' : text.value));
                    this.open('Render', 'Takes');
                })
            )
        );
        box.showModal();
    }
    inspectTake() {
        const p = this.current,
            t = this.selected;
        if (!t) return;
        const box = overlay(this, 'Part ' + (p.i + 1) + ' · Take ' + (p.takes.indexOf(t) + 1), 'vs-pop');
        const text = describe(el('textarea', 'group-text'), 'Read-only prompt actually used for this take.');
        text.readOnly = true;
        text.value = t.prompt;
        box.append(
            card(
                'Recorded settings',
                hint('Seed ' + (t.seed || 'unknown') + ' · ' + partText(t)),
                hint(
                    [t.family, t.loader?.model, t.loader?.loras, t.loader?.patched ? 'Patched model 1' : '',
                        t.loader?.model_2, t.loader?.loras_2, t.loader?.patched_2 ? 'Patched model 2' : '']
                        .filter(Boolean)
                        .join(' · ')
                )
            ),
            el('strong', '', 'Saved render prompt'),
            text,
            button(
                'Copy settings into draft',
                'Copy this take’s effective settings, seed and final prompt. Run a retake to see the result.',
                () => {
                    box.close();
                    this.edit(() => {
                        const s = this.config.studio;
                        const wan = this.controller.spec.planning.wanFamilies?.[t.family];
                        if (wan || (t.settings.steps && t.family !== 'Native LTX 2.5')) {
                            for (const key of wan?.samplerKeys ?? Object.keys(s.sampler))
                                if (Object.hasOwn(t.settings, key)) s.sampler[key] = t.settings[key];
                            if (!wan) s.sampler.pipe = false;
                            delete s.seed_policy;
                        }
                        if (t.seed) s.seeds[p.i + 1] = t.seed;
                        s.overrides[p.i + 1] = t.prompt;
                    });
                }
            )
        );
        box.showModal();
    }
    removeTake() {
        const p = this.current, take = this.selected;
        if (!take || this.pending || this.uploading) return;
        this.pausePreview();
        const part = p.i + 1, number = p.takes.indexOf(take) + 1;
        const dialog = overlay(this, 'Remove take ' + number + ' from part ' + part + '?', 'vs-pop');
        const options = { part, take: take.id };
        let replacement, confirm = 'Remove take';
        if (!take.picked) {
            dialog.append(hint('Remove this preview from the take list. The picked cut stays unchanged.'));
        } else if (p.takes.length > 1) {
            replacement = el('select');
            p.takes.forEach((other, i) => {
                if (other !== take) replacement.add(new Option('Take ' + (i + 1) + ' · Seed ' + (other.seed || 'unknown'), other.id));
            });
            dialog.append(hint('This take is in the cut. Choose which take to use in its place.'),
                label('Replacement', replacement));
        } else if (part < this.completed) {
            options.through = this.completed;
            confirm = 'Remove parts ' + part + '–' + this.completed;
            dialog.append(hint('This is the only take for part ' + part + '. To avoid a gap, this also removes all takes through part ' +
                this.completed + '. To keep later parts, cancel and render a replacement first.'));
        } else {
            dialog.append(hint('This part will be ready to render again.'));
        }
        const emptiesCut = take.picked && part === 1 && p.takes.length === 1;
        dialog.append(
            hint(emptiesCut
                ? 'This unlocks render settings and keeps your shots, prompts, sources and prepared videos. The saved run stays on disk. Undo restores it.'
                : 'Render settings stay locked while other parts are in the cut. Project → Restore cut reverses this removal.'),
            row(button('Cancel', 'Keep all takes.', () => dialog.close()),
                button(confirm, 'Remove from the active cut and take list. Saved media stays on disk.', () => {
                    dialog.close();
                    if (this.selected !== take || this.current !== p) return;
                    if (replacement) options.replacement = replacement.value;
                    this.run('remove_take', options);
                }))
        );
        dialog.showModal();
    }
    selection() {
        return { part: this.current.i + 1, take: this.selected?.id, following: this.scope === 'tail' };
    }
    rangeTakes() {
        const first = this.selected;
        if (!first) return [];
        if (!first.batch || this.scope !== 'tail') return [first];
        const rest = this.parts.slice(this.current.i + 1)
            .map(p => p.takes.find(t => t.batch === first.batch)).filter(Boolean);
        return [first, ...rest];
    }
    hasCandidate() {
        return this.rangeTakes().some(t => !t.picked);
    }
    takesPage() {
        const p = this.current,
            t = this.selected;
        if (!p)
            return [
                card(
                    'No render parts',
                    hint('Build the timeline, then calculate its parts to review grouped prompts.')
                ),
            ];
        const seeds = this.config.studio.seeds;
        const set = value =>
            this.edit(() => {
                if (value) seeds[p.i + 1] = value;
                else delete seeds[p.i + 1];
            });
        const input = describe(el('input', 'vs-seed'),
            'Override the seed only for this part. Leave empty to inherit the base seed and increment policy.');
        input.value = seeds[p.i + 1] || '';
        input.maxLength = 20;
        input.inputMode = 'numeric';
        input.oninput = () => input.setCustomValidity('');
        input.onchange = () => {
            const value = input.value.replace(/^0+(?=\d)/, '');
            if (!value || validSeed(value)) return set(value);
            input.value = seeds[p.i + 1] || '';
            input.setCustomValidity('Enter a seed between 0 and 18446744073709551615.');
            input.reportValidity();
        };
        input.placeholder = 'Inherit base seed';
        const controls = row(
            label('Part seed', input),
            button('Random', 'Choose a new seed only for this part.', () => set(randomSeed())),
            button('Inherit', 'Remove the override and use the base seed policy.', () => set(''))
        );
        controls.classList.add('seed-line');
        const scope = describe(
            el('select'),
            'Render one part or rebuild the completed suffix using the newly generated motion. Review the range before picking.'
        );
        scope.add(new Option('Only this part', 'one'));
        scope.add(new Option('Include following parts', 'tail'));
        scope.value = this.scope;
        scope.disabled = !this.sameCut || p.i + 1 >= this.completed;
        scope.onchange = () => {
            this.scope = scope.value;
            this.watched = null;
            delete this.ui.candidate;
            if (['take', 'compare', 'join'].includes(this.mode))
                return this.view(this.available(this.mode) ? this.mode : 'take');
            this.render();
        };
        const cards = [
            card(
                'Part ' + (p.i + 1) + (p.to - p.from === 1 ? ' · Shot ' : ' · Shots ') + p.range,
                hint(
                    (p.start / this.fps).toFixed(3) +
                        ' – ' +
                        (p.end / this.fps).toFixed(3) +
                        ' s · ' +
                        p.count +
                        ' frames · ' +
                        p.takes.length +
                        (p.takes.length === 1 ? ' take' : ' takes')
                ),
                controls,
                label('Retake range', scope),
                hint(
                    this.scope === 'tail'
                        ? 'Review these replacements as a range before using them.'
                        : 'Later picks stay in place. Check the join when the next part uses motion history.'
                ),
                row(
                    button('Grouped prompt', 'Review the final prompt with model timing.', () => this.openGroup()),
                    this.link('Render', 'Sampler', 'Sampler →')
                )
            ),
        ];
        if (t)
            cards.push(
                card(
                    'Take ' + (p.takes.indexOf(t) + 1) + (t.picked ? ' · In cut' : ' · Preview'),
                    hint('Seed ' + (t.seed || 'unknown') + ' · ' + partText(t)),
                    row(
                        button('Saved prompt', 'Inspect saved settings and copy them into the draft.', () =>
                            this.inspectTake()
                        ),
                        button('Review join', 'Loop the boundary with the neighboring picked part.', () =>
                            this.view('join')
                        )
                    ),
                    this.section(
                        'Saved render prompt',
                        el('div', 'ct-saved', t.prompt),
                        'Inspect the exact text used for this take.',
                        false
                    )
                )
            );
        return cards;
    }
    reviewList() {
        return this.parts.map(p =>
            button(
                'Part ' + (p.i + 1) + ' · ' + (p.pick < 0 ? 'Pending' : 'Take ' + (p.pick + 1)),
                'Open this part to compare its takes and review the join.',
                () => this.goPart(p.i)
            )
        );
    }
    runMenu() {
        const menu = describe(
            el('select', 'vs-library'),
            'Open a saved checkpoint and its take library. Refresh runs to rescan ComfyUI output.'
        );
        const path = this.config.studio.path;
        menu.add(new Option(path || 'Open saved run…', ''));
        menu.add(new Option('Refresh runs…', 'list'));
        for (const file of this.runs) menu.add(new Option(file, file));
        menu.setAttribute('aria-label', 'Open run');
        menu.onchange = () => {
            const value = menu.value;
            menu.value = '';
            if (value) this.run(value === 'list' ? 'list' : 'open', { path: value });
        };
        return menu;
    }
    projectMenu() {
        const menu = describe(el('select', 'vs-library'),
            'Reopen an editable project, including its sources, prompts, sampler and linked takes.');
        const studio = this.config.studio;
        menu.add(new Option(studio.project_revision ? studio.directory : 'Open saved project…', ''));
        menu.add(new Option('Refresh projects…', 'list'));
        for (const folder of this.projects) menu.add(new Option(folder, folder));
        menu.onchange = () => {
            const path = menu.value;
            menu.value = '';
            if (path) this.run(path === 'list' ? 'list' : 'load_project', { path });
        };
        return menu;
    }
    async uploadSources(files, kind) {
        if (this.pending || this.uploading || !files.length) return [];
        const signal = this.events.signal, { studio } = this.config;
        this.uploading = true;
        this.syncSummaries();
        try {
            // Only the first drop needs a queue to resolve the live Smart Folder.
            if (!studio.directory) {
                const folder = await new Promise(resolve => this.run('project_folder', {}, null, resolve));
                if (signal.aborted || this.config.studio !== studio) return [];
                if (!folder) throw Error(this.status.textContent || 'Could not open the project folder.');
                this.controller.edit(() => {
                    studio.directory = folder.directory;
                    studio.name = folder.name;
                }, false);
            }
            const additions = [];
            for (const file of files) {
                this.status.textContent = 'Adding ' + file.name + ' to ' + studio.name;
                const data = new FormData();
                data.append('directory', studio.directory);
                data.append('kind', kind);
                data.append('file', file, file.name);
                const response = await api.fetchApi('/rvtools/video_studio/upload', { method: 'POST', body: data, signal });
                const result = await response.json();
                if (!response.ok || !result.file) throw Error(result.error || 'Studio upload failed.');
                additions.push({ file: result.file, storage: 'output' });
            }
            return additions;
        } finally {
            if (!signal.aborted) {
                this.uploading = false;
                this.syncSummaries();
            }
        }
    }
    resetTimeline() {
        if (!this.canResetTimeline) return;
        const draft = this.config;
        const dialog = overlay(this, 'Reset timeline?', 'vs-pop');
        const cancel = button('Cancel', 'Keep the current timeline.', () => dialog.close());
        if (this.timelineLocked) {
            const clear = reset => {
                dialog.close();
                if (draft === this.config && this.canResetTimeline) this.run('clear_takes', { reset_timeline: reset });
            };
            dialog.append(
                hint('Clear all takes to unlock render settings in this project. The saved run stays on disk. Undo restores it.'),
                hint('Choose “Clear takes only” to keep your shots and prompts. “Clear timeline” also clears all shots, including locked shots, their prompts, drafts and part overrides. Both keep sources, prepared videos and global settings.'),
                row(cancel, button('Clear takes only', 'Keep this timeline and unlock settings.', () => clear(false)),
                    button('Clear timeline', 'Clear takes and shots to rebuild the timeline.', () => clear(true)))
            );
            dialog.showModal();
            return;
        }
        const clear = button('Clear timeline', 'Clear this draft timeline. Undo restores it.', () => {
            dialog.close();
            if (draft !== this.config || !this.canResetTimeline) return;
            this.pausePreview();
            this.browse.clear();
            this.watched = this.partIndex = null;
            this.pinned = this.referenceOnly = false;
            this.position = this.index = 0;
            this.previewSource = 'preview';
            const { files, peaks, video_duration, width, height, canvasKey } = this.ui;
            this.ui = { files, peaks, video_duration, width, height, canvasKey };
            this.edit(({ config: c }) => {
                c.shots = [];
                c.automatic = true;
                delete c.parts;
                delete c.tail_trim;
                c.studio.seeds = {};
                c.studio.overrides = {};
            });
            this.open('Timeline', 'Build');
        });
        dialog.append(
            hint('Clear all shots, including locked shots, their prompts and drafts, and calculated parts with their prompt and seed overrides.'),
            hint('Keep the project, sources, prepared videos, global direction, ordered prompts and build settings. Undo restores this edit.'),
            row(cancel, clear)
        );
        dialog.showModal();
    }
    newProject() {
        this.mode = 'edit';
        this.browse.clear();
        this.partIndex = null;
        this.focus = 'Home';
        this.ui = {};
        const { sampler, seed_policy } = this.config.studio;
        super.newProject();
        this.controller.state.historyProject = {};
        this.edit(() => Object.assign(this.config.studio, { sampler, seed_policy }), true, false);
        this.open('Project', 'Home');
    }
    branch() {
        this.browse.clear();
        this.mode = 'edit';
        this.ui.takes = [];
        this.ui.canRestore = false;
        this.edit(({ config: c }) => {
            c.studio.source = c.studio.path;
            c.studio.path = '';
            delete c.studio.directory;
            delete c.studio.project_revision;
            c.studio.seeds = {};
            c.studio.overrides = {};
            const originals = c.original_media?.filter(m => m.kind === 'video') ?? [];
            const usable = originals.filter(m => m.file || m.binding === 'video:0');
            if (c.run?.source_guidance?.prepared_guide ||
                (c.run?.source_guidance && originals.length && usable.length === originals.length)) {
                // Rebuild motion from the source clock, even for an unprocessed reference.
                c.media = c.media.filter(m => m.binding !== 'saved-motion').concat(clone(usable));
                delete c.original_media;
            }
            delete c.run;
            delete c.parts;
        });
        this.controller.state.historyProject = {};
        this.open('Project', 'Settings');
    }
    history(back) {
        if (this.pending) return;
        this.mode = 'edit';
        this.browse.clear();
        this.ui = {};
        this.controller.edit(state => {
            state.travel(back);
            // Undo edits, never the successful disk write that followed them.
            const saved = state.historyProject;
            if (!saved.directory) return;
            const studio = state.config.studio;
            if (!studio.project_revision && studio.name === saved.requested) {
                // Uploads can reserve a temporary folder. A name collision can
                // also give the first save a different name from the draft.
                studio.name = saved.name;
                studio.directory = saved.directory;
            }
            if (studio.directory === saved.directory) studio.project_revision = saved.project_revision;
        });
        if (this.config.run) this.run('refresh');
    }
    help() {
        const box = overlay(this, 'Video Timeline Studio', 'vs-pop');
        box.append(
            card(
                '1 · Prepare',
                hint(
                    'Set the model and size. Add media in Sources. Choose Story in Timeline for ordered prompts. Write the brief and prompts under Prompts → Global direction.'
                )
            ),
            card(
                '2 · Plan',
                hint(
                    'Build the timeline with or without prompts. Use the arrows in Shot prompt to write each shot, or choose Smart LM. Drag a cut to change timing. Set grouping and warmup in Timeline → Part planning. Click Calculate parts to check the result.'
                )
            ),
            card(
                '3 · Render',
                hint(
                    'Resume unfinished renders missing parts. A retake of an existing part stays separate until you choose Use take. Green marks picked parts.'
                )
            ),
            card(
                '4 · Deliver',
                hint(
                    'Compare the candidate with the cut and check the join. Output cut queues the workflow with the picked video. Save the workflow to keep draft edits.'
                )
            )
        );
        box.showModal();
    }
    header() {
        const bar = el('header', 'ct-bar ct-line');
        const layout = describe(
            el('select', 'vs-layout'),
            'Keep section buttons visible above the inspector, or expand one row at a time.'
        );
        layout.add(new Option('Pinned sections', 'pinned'));
        layout.add(new Option('Stacked sections', 'stacked'));
        layout.value = this.stacked ? 'stacked' : 'pinned';
        layout.setAttribute('aria-label', 'Section layout');
        layout.onchange = () =>
            this.controller.edit(state => {
                state.editor.layout = layout.value;
                this.folded = false;
                this.scrolls.clear();
            });
        this.expandButton = actionButton(
            'expand',
            this.dialog ? '× Close' : '⤢ Expand',
            'Move this editor into a larger dialog. Escape returns to the node.',
            () => expand(this)
        );
        this.expandButton.setAttribute('aria-label', this.dialog ? 'Close editor' : 'Expand editor');
        bar.append(
            el('span', 'ct-mark', 'VS'),
            el('strong', 'ct-brand', 'Video Timeline Studio'),
            this.runMenu(),
            el('span', 'ct-meta', [canvasLabel(this), this.fps + ' fps'].filter(Boolean).join(' · ')),
            el('span', 'vs-completed', this.completed + ' / ' + (this.cutTotal ?? '…') + ' parts'),
            el('span', 'ct-grow'),
            layout,
            actionButton('find', 'All controls', 'Search all 23 sections and jump to a field or timeline tool.', () =>
                this.sections.map()
            ),
            actionButton('guide', '?', 'Show the preparation, render, review and delivery steps.', () => this.help()),
            actionButton('undo', 'Undo', 'Undo the latest draft edit. Use Restore cut for saved picks.', () =>
                this.history(true)
            ),
            actionButton('redo', 'Redo', 'Reapply the last undone draft edit.', () => this.history(false)),
            this.expandButton
        );
        return bar;
    }
    footer() {
        const bar = el('footer', 'ct-line');
        this.status = el('span', 'ct-status');
        this.status.setAttribute('role', 'status');
        bar.append(
            actionButton(
                'buildPreview',
                'Build preview',
                'Build a viewing copy from the chosen sources with the playback soundtrack. No diffusion model is loaded.',
                () => this.run(this.previewAction)
            ),
            actionButton(
                'calculate',
                'Calculate parts',
                'Calculate exact retained frames and the combined prompt for each part without sampling.',
                () => this.run('parts')
            ),
            actionButton(
                'render',
                'Retake part',
                'Render this part using the preceding picked motion. Replacements wait for Use take.',
                () => this.run('retake', this.current ? this.selection() : { part: 1 }),
                'ct-primary'
            ),
            actionButton(
                'resume',
                'Resume unfinished',
                'Start a new run or render all missing parts. Completed parts survive a stop.',
                () => this.run('resume')
            ),
            actionButton(
                'stop',
                'Stop after part',
                'Finish and save the current part, then stop before starting another one.',
                () => this.stop()
            ),
            this.status,
            actionButton(
                'output',
                'Output cut →',
                'Queue the full workflow with the selected cut. Connected saving and upscaling nodes may run.',
                () => this.deliver(),
                'pick'
            )
        );
        return bar;
    }
    renderLayout() {
        if (!this.shell) {
            this.shell = el('div', 'ct-shell');
            this.shell.tabIndex = -1;
            this.shell.onkeydown = e => {
                if (
                    e.target.closest('input,textarea,select,button,summary,video') ||
                    e.ctrlKey ||
                    e.altKey ||
                    e.metaKey
                )
                    return;
                if (e.code === 'Space') {
                    e.preventDefault();
                    if (this.mode !== 'live') this.play();
                }
                if (['ArrowLeft', 'ArrowRight'].includes(e.key)) {
                    e.preventDefault();
                    this.stepShot(e.key === 'ArrowLeft' ? -1 : 1);
                }
            };
        }
        if (!this.dialog && this.shell.parentElement !== this.root) this.root.replaceChildren(this.shell);
        this.tab ??= 'Project';
        this.focus ??= 'Home';
        this.rebuild();
        if (
            !this.available(this.mode) ||
            (!['edit', 'live'].includes(this.mode) && !this.ui.cut && !this.clips.length)
        )
            this.mode = 'edit';
        frameReferences(this);
        const rail = el('aside', 'ct-rail'),
            work = el('div', 'ct-work');
        this.tabs = el('nav', 'ct-tabs');
        this.subs = el('nav', 'ct-subs');
        this.body = el('div', 'ct-body');
        rail.append(this.tabs, this.subs, this.body);
        work.append(rail, monitor(this));
        this.shell.replaceChildren(this.header(), work, tracks(this), this.footer());
        this.sections.showInspector();
        this.listen();
    }
    syncSummaries() {
        const field = name => this.shell.querySelector('.vs-' + name);
        const busy = !!this.pending || this.uploading,
            p = this.current;
        for (const name of ['calculate', 'buildPreview', 'build', 'resume']) field(name).disabled = busy;
        field('resetTimeline').disabled = !this.canResetTimeline;
        field('removeTake').disabled = busy || !this.selected;
        field('undo').disabled = busy || !this.controller.state.undo.length;
        field('redo').disabled = busy || !this.controller.state.redo.length;
        // A new run can plan and sample part 1 in the same submission. Later parts need picked motion.
        const render = field('render');
        const first = !p && !this.timelineLocked && this.config.shots.length > 0;
        const number = p ? p.i + 1 : first ? 1 : null;
        const blocked = this.config.pending_images || !this.config.shots.length
            ? 'Build the timeline before rendering.'
            : !number ? 'Calculate parts to select a part in this run.'
            : this.config.run?.restart ? 'Use Resume unfinished to branch the edited plan.'
            : number > this.completed + 1 ? 'Render part ' + (this.completed + 1) + ' first, or use Resume unfinished.'
            : '';
        render.disabled = busy || !!blocked;
        render.textContent = (p?.pick >= 0 ? 'Retake' : 'Render') + ' part' + (number ? ' ' + number : '');
        render.setAttribute('aria-label', render.textContent);
        describe(render, blocked || (first
            ? 'Calculate the plan and render only part 1. Use Calculate parts to review the plan first.'
            : 'Render this part using the preceding picked motion. Replacements wait for Use take.'));
        field('stop').disabled = !this.job || this.stopping;
        field('output').disabled =
            busy || !this.completed || (!this.config.studio.partial && this.completed !== this.cutTotal);
        this.body.inert = busy;
        const cell = this.shell.querySelectorAll('[data-track=prompts] .ct-cell')[this.index];
        if (cell && this.row) cell.title = cell.textContent = this.row.prompt || 'Empty';
        if (!busy) {
            const preview = this.ui.preview?.source;
            const source = preview === 'preview_guide' ? this.ui.guide || 'Motion guide'
                : preview === 'preview_foreground' ? 'Foreground' : '';
            const messages = [source, ...(this.ui.warnings ?? [])];
            if (this.config.pending_images) messages.push('Build timeline to apply image changes.');
            this.status.textContent = messages.filter(Boolean).join(' · ') ||
                (!this.row ? 'Add media or build a timeline.' : this.dirty ? 'Draft changed · Calculate parts to review.' : 'Ready');
        }
    }
    async stop() {
        if (!this.job) return;
        const { token, prompt_id } = this.job;
        try {
            const r = await api.fetchApi('/rvtools/loop/stop', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ token, prompt_id }),
            });
            if (!r.ok) throw Error('This render is no longer active.');
            this.stopping = true;
            this.syncSummaries();
            this.status.textContent = 'Stopping after this part…';
        } catch (error) {
            this.status.textContent = error.message;
        }
    }
    async deliver() {
        if (this.pending) return;
        try {
            if ((await app.queuePrompt(0, 1)) === false) throw Error('Output submission rejected.');
        } catch (error) {
            this.status.textContent = error.message;
        }
    }
    async run(action, operation = {}, recovery = null, folderReady = null) {
        if (this.pending || (this.uploading && !folderReady)) return;
        this.pausePreview();
        if (
            write.has(action) &&
            !this.config[['analyze', 'changed', 'inspect'].includes(action) ? 'analysis_lm' : 'draft_lm']?.model
        ) {
            this.setupWriter();
            this.status.textContent = 'Select a Smart LM model first.';
            return;
        }
        try {
            const id = executionTarget(root(), this.controller.node);
            const token = uid(),
                before = this.controller.value();
            // Partial queues bypass app.queuePrompt, which normally forwards this setting.
            const previewMethod =
                sending.has(action) && this.config.studio.sampler.preview
                    ? app.ui.settings.getSettingValue('Comfy.Execution.PreviewMethod')
                    : undefined;
            this.pending = { action, token, before, operation, id, previewMethod, recovery, folderReady };
            if (sending.has(action)) this.releaseLive();
            this.syncSummaries();
            this.status.textContent = sending.has(action) ? 'Submitting render…'
                : action === 'save_project' ? 'Saving project…' : 'Preparing…';
            const prompt = await app.graphToPrompt();
            if (this.pending?.token !== token || this.controller.disposed) return;
            if (!prompt.output[id]) throw Error('Enable Studio in this workflow.');
            const queued = JSON.parse(before);
            if (recovery && action === 'refresh') queued.run.revision = recovery.revision;
            if (sending.has(action)) {
                // Resolve once for the whole queue. Increment by part uses the zero-based part index.
                const { studio } = queued;
                const pinned = action === 'retake' && !operation.following && studio.seeds[operation.part];
                if (!pinned && studio.seed_policy === 'random') studio.sampler.seed = randomSeed();
                delete studio.seed_policy;
            }
            if (action === 'resume') operation = { ...operation, monitor: true };
            prompt.output[id].inputs.configuration = JSON.stringify({
                ...queued,
                action,
                operation,
                request: token,
                selected: this.row?.id,
            });
            saveQueuedConfiguration(prompt.workflow, id, JSON.stringify(queued));
            const result = await api.queuePrompt(0, prompt, { partialExecutionTargets: [id], previewMethod });
            if (!result?.prompt_id) throw Error('Studio submission rejected.');
            if (this.pending?.token === token) this.pending.promptId = result.prompt_id;
        } catch (error) {
            folderReady?.(null);
            this.failed({ exception_message: error.message });
        }
    }
    listen() {
        const signal = this.events.signal;
        if (this.listening === signal) return;
        this.listening = signal;
        enableCanvasPan(this, signal, panArea);
        enableMediaDrops(this, signal);
        const on = (key, fn) => api.addEventListener(key, ({ detail }) => fn(detail), { signal });
        on('rvtools.video-studio', packet => {
            if (!this.pending || packet.request !== this.pending.token) return;
            if (packet.stage && packet.max > 0) {
                this.progress.style.width = 100 * packet.value / packet.max + '%';
                this.status.textContent = packet.stage + ' · ' + packet.value + ' / ' + packet.max;
                if (packet.value === packet.max && write.has(this.pending.action)) {
                    this.status.textContent = packet.stage + ' complete · Preparing Smart LM…';
                }
                return;
            }
            if (packet.clip) {
                this.clips.push(packet.clip);
                const button = this.shell.querySelector('[data-view="cut"]');
                button.disabled = false;
                button.textContent = 'Cut so far · ' + packet.part;
                return;
            }
            if (packet.part !== this.job?.part) this.releaseLive();
            this.job = packet;
            this.pending.promptId = packet.prompt_id;
            this.syncSummaries();
            this.status.textContent =
                'Part ' + packet.part + ' of ' + packet.end + (packet.take ? ' saved' : ' · Seed ' + packet.seed);
            if (packet.take) this.recovery = packet;
            if (packet.take && this.pending.action === 'resume') {
                const cell = this.shell.querySelector('[data-part="' + (packet.part - 1) + '"]');
                if (cell) {
                    cell.classList.add('used');
                    cell.querySelector('.chosen').textContent = '  ✓ Saved';
                }
                this.shell.querySelector('.vs-completed').textContent =
                    packet.completed + ' / ' + packet.end + ' parts';
            }
            if (this.mode !== 'live' && !packet.take && !this.recovery && this.config.studio.sampler.preview)
                this.view('live');
            else showProgress(this);
        });
        on('progress', data => {
            if (!this.job || this.job.prompt_id !== data.prompt_id) return;
            this.samplingStep = data;
            showProgress(this);
        });
        on('b_preview_with_metadata', data => {
            if (
                !this.job ||
                data.jobId !== this.job.prompt_id ||
                String(data.displayNodeId ?? data.nodeId) !== this.pending?.id ||
                !data.blob ||
                !this.config.studio.sampler.preview ||
                this.pending.previewMethod === 'none'
            )
                return;
            const previous = this.liveURL;
            this.liveURL = URL.createObjectURL(data.blob);
            showProgress(this);
            if (previous) URL.revokeObjectURL(previous);
        });
    }
    failed(detail) {
        const recovery = this.recovery;
        const unchanged = this.pending?.before === this.controller.value();
        this.pending?.folderReady?.(null);
        this.finishJob();
        this.afterPlan = null;
        this.nextView = null;
        if (this.mode === 'live') this.view('edit');
        this.syncSummaries();
        if (recovery && unchanged) {
            // A saved part can advance the revision before an interruption. Reload
            // its catalog without throwing away the user's unfinished edits.
            const sameRun = this.config.run && this.config.studio.path === recovery.path;
            this.run(sameRun ? 'refresh' : 'open', { path: recovery.path, recover: true }, recovery);
        } else this.status.textContent = detail.exception_message || 'Studio interrupted.';
    }
    finishJob() {
        if (this.playlist) this.pausePreview();
        this.progress.style.width = '0%';
        this.releaseLive();
        this.clips = [];
        this.playlist = null;
        this.pending = null;
        this.job = null;
        this.stopping = false;
        this.recovery = null;
    }
    executed(packet) {
        const job = this.pending;
        if (!job || packet?.request !== job.token) return;
        this.finishJob();
        if (job.before !== this.controller.value()) {
            job.folderReady?.(null);
            this.syncSummaries();
            this.status.textContent = 'The draft changed during preparation. Refresh the run before continuing.';
            return;
        }
        const action = job.action;
        if (action === 'project_folder') {
            job.folderReady(packet);
            return;
        }
        if (action === 'list') {
            this.runs = packet.runs;
            this.projects = packet.projects ?? [];
            this.render();
            this.status.textContent = this.projects.length + ' projects · ' + this.runs.length + ' saved runs';
            return;
        }
        if (action === 'save_project') {
            const folder = packet.state.studio.directory;
            this.projects = [folder, ...this.projects.filter(p => p !== folder)];
        }
        const removing = action === 'remove_take' || action === 'clear_takes';
        const unlocked = removing && !packet.state.run;
        if (removing) {
            this.browse.clear();
            this.scope = 'one';
        }
        if (action === 'open' || action === 'load_project' || unlocked) {
            this.browse.clear();
            this.openSource = {};
            this.pinned = this.referenceOnly = false;
            this.partIndex = null;
            this.position = this.index = 0;
            this.mode = 'edit';
        }
        if (action === 'watch') {
            this.ui.cut = packet.cut;
            this.ui.candidate = packet.candidate;
            this.watched = job.operation.take;
            this.ui.takes = packet.takes;
            this.ui.saved_parts = packet.saved_parts;
            this.ui.canRestore = packet.canRestore;
            this.view(this.nextView || 'cut');
            this.nextView = null;
            return;
        }
        this.mode = 'edit';
        this.watched = null;
        if (action === 'pick' || action === 'restore') this.browse.clear();
        let usedBase = false;
        if (packet.rendered) {
            const { seeds } = packet.state.studio;
            usedBase = !seeds[packet.rendered.part];
            for (const [i, takes] of packet.takes.entries()) {
                const take = takes.find(t => t.batch === packet.rendered.batch);
                if (!take) continue;
                this.browse.set(i, take.id);
                if (!seeds[i + 1]) usedBase = true;
            }
            this.partIndex = packet.rendered.part - 1;
            this.index = packet.state.shots.findIndex(s => s.id === packet.state.parts[this.partIndex]?.shots[0]);
            this.tab = 'Render';
            this.focus = 'Takes';
        } else if (packet.preview) {
            this.referenceOnly = this.pinned = false;
            this.position = this.index = 0;
            this.previewSource = packet.preview.source;
        } else if (packet.drafts_ready && packet.targets.length) {
            this.index = packet.state.shots.findIndex(s => s.id === packet.targets[0]);
            this.position = times(packet.state.shots)[this.index] || 0;
            this.tab = 'Prompts';
            this.focus = 'Editor';
        } else if (action === 'parts' && this.afterPlan == null) {
            this.tab = 'Render';
            this.focus = 'Parts';
        }
        this.active[this.tab] = this.focus;
        this.ui = packet;
        this.dirty = !['open', 'parts', 'resume', 'retake', 'pick', 'restore'].includes(action);
        this.controller.edit(state => {
            if (job.recovery || (removing && !unlocked) || ['pick', 'restore', 'resume', 'retake', 'open', 'load_project'].includes(action))
                state.undo.length = state.redo.length = 0;
            else if (action !== 'refresh' && action !== 'save_project') state.remember();
            if (action === 'open' || action === 'load_project') state.historyProject = {};
            if (action === 'save_project') {
                const { directory, name, project_revision } = packet.state.studio;
                const saved = state.historyProject;
                if (saved.directory !== directory) saved.requested = state.config.studio.name;
                Object.assign(saved, { directory, name, project_revision });
            }
            if (packet.rendered) {
                const policy = state.config.studio.seed_policy;
                const { studio } = packet.state;
                if (policy) studio.seed_policy = policy;
                if (usedBase) {
                    const value = studio.sampler.seed;
                    state.editor.lastSeed = value;
                    if (policy) studio.sampler.seed = nextSeed({ value, policy }).value;
                } else studio.sampler.seed = state.config.studio.sampler.seed;
            } else if (action === 'open' && !job.recovery) delete packet.state.studio.seed_policy;
            packet.state.planning = planningWithDefaults(this.controller.spec.planning, packet.state.planning);
            state.config = packet.state;
            rememberCanvas(this);
        });
        if (unlocked) {
            if (job.operation.reset_timeline) this.open('Timeline', 'Build');
            this.status.textContent = 'Render settings unlocked. Save project to keep this draft. Undo restores the run.';
        } else if (action === 'save_project') {
            this.status.textContent = 'Saved ' + this.config.studio.directory + '/project.json';
        } else if (this.afterPlan != null) {
            this.partIndex = this.afterPlan;
            this.afterPlan = null;
            this.openGroup();
        } else if (packet.rendered || action === 'pick' || action === 'restore' || (removing && this.selected)) this.view('take');
        else if (action === 'open' && this.completed) this.view('cut');
        else if (action === 'refresh' && this.focus === 'Takes' && this.selected) this.view('take');
    }
    releaseLive() {
        if (this.liveURL) URL.revokeObjectURL(this.liveURL);
        this.liveURL = null;
        this.samplingStep = null;
    }
    dispose() {
        this.pending?.folderReady?.(null);
        this.releaseLive();
        super.dispose();
        this.resetView();
    }
}
