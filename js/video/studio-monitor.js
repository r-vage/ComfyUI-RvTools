/** Player modes share Creator's frame clock. Browsing a candidate never changes a pick. */
import { api } from '../comfy/index.js';
import { element as el } from '../panels/panel-controls.js';
import { button, describe } from './creator-help.js';
import { previewPanel, seekVideo } from './creator-preview.js';
import { timeline } from './creator-tracks.js';

const modes = {
    edit: ['Source', 'Review the assigned picture, footage or the built timeline with its soundtrack.'],
    take: ['Take', 'Loop the selected part. Select a take below to preview it without changing the cut.'],
    cut: [
        'Cut so far',
        'Play the picked takes and soundtrack. During a render, watch finished parts at preview size before the final blends.',
    ],
    compare: ['Compare', 'Play the current cut on the left and the candidate on the right, with one soundtrack.'],
    join: ['Join', 'Loop one second either side of the next join, or the previous join for the last part.'],
    live: [
        'Live',
        'Watch the KSampler preview at each step using the ComfyUI preview method. The first frame can include warmup.',
    ],
};

export function fileURL(file) {
    return api.apiURL('/view?' + new URLSearchParams(file));
}

// While the queue is busy, avoid re-encoding the entire prefix after each part.
function progressPlayer(form) {
    const video = form.player,
        clips = form.clips;
    let active = clips[0],
        offset = 0;
    const listener = () => {
        if (form.player !== video) return;
        const next = clips[clips.indexOf(active) + 1];
        if (!next) return;
        form.seek(next.start / form.fps);
        video.play().catch(() => {});
    };
    video.onended = listener;
    video.onloadedmetadata = () => {
        seekVideo(video, offset);
    };
    return {
        get start() {
            return active.start;
        },
        seek(seconds) {
            const time = Math.max(0, Math.min(seconds, clips.at(-1).end / form.fps));
            const clip = clips.find(c => time * form.fps + 1e-6 < c.end) || clips.at(-1);
            offset = Math.max(0, time - clip.start / form.fps);
            if (clip !== active) {
                active = clip;
                video.src = fileURL(clip.file);
            } else if (video.readyState) seekVideo(video, offset);
            return time;
        },
    };
}

export function monitor(form) {
    const { mode, ui } = form;
    const source = ui.preview;
    const rendered = !['edit', 'live'].includes(mode);
    const interim = mode === 'cut' && form.clips.length;
    if (rendered)
        ui.preview = {
            file: interim
                ? form.clips[0].file
                : mode === 'cut' || form.watched !== form.selected?.id
                  ? ui.cut
                  : ui.candidate || ui.cut,
        };
    // Live has its own screen. Never show the assigned reference as a sampling result.
    form.liveImage = mode === 'live' ? el('img', 'vs-live') : null;
    const panel = previewPanel(form, form.liveImage);
    form.playlist = interim ? progressPlayer(form) : null;
    ui.preview = source;
    const bar = panel.firstChild;
    const select = bar.querySelector('select');
    select.className = 'vs-source';
    describe(
        select,
        'Select footage, an assigned reference, or the edited timeline. Build preview adds processing and sound.'
    );
    const change = select.onchange;
    select.onchange = () => {
        form.mode = 'edit';
        change();
    };
    bar.className = 'vs-monitor-bar';
    const views = el('nav', 'vs-view');
    for (const [id, [name, tip]] of Object.entries(modes)) {
        const b = button(name, tip, () => form.view(id));
        b.dataset.view = id;
        b.setAttribute('aria-pressed', mode === id);
        b.disabled = !form.available(id);
        views.append(b);
    }
    bar.replaceChildren(select, views);
    const screen = panel.querySelector('.ct-screen');
    form.comparison = null;
    if (mode === 'compare' && ui.cut && ui.candidate) {
        const left = (form.comparison = el('video'));
        left.muted = left.playsInline = true;
        left.src = fileURL(ui.cut);
        left.onloadedmetadata = () => {
            seekVideo(left, form.position);
        };
        screen.prepend(left);
        screen.classList.add('compare');
        form.player.onplay = () => left.play().catch(() => {});
        form.player.addEventListener('pause', () => left.pause());
    }
    if (form.liveImage) {
        form.liveImage.alt = 'Sampler preview';
        form.waiting = el('span', 'ct-hint');
        screen.append(form.waiting);
    }
    const context = (form.context = el('span', 'vs-context'));
    const badge = (form.badge = el('span', 'vs-badge'));
    form.progress = el('div', 'vs-progress');
    screen.append(badge, context, form.progress);
    const transport = panel.querySelector('.ct-transport');
    transport.classList.add('vs-controls');
    const play = transport.querySelector('.ct-primary');
    play.classList.add('vs-play');
    form.scrub.classList.add('vs-seek');
    form.pin.classList.add('vs-pin');
    form.readout.classList.add('vs-tc');
    transport.replaceChildren(form.arrows[0], play, form.arrows[1], form.readout, form.scrub, form.pin);
    const review = (form.review = el('div', 'vs-review'));
    panel.append(review);
    return panel;
}

export function showTakes(form) {
    const p = form.current,
        selected = form.selected;
    const open = button(
        p ? 'Part ' + (p.i + 1) + ' ▾' : 'No parts',
        'Change this part’s prompt, seed or retake range.',
        () => form.open('Render', 'Takes')
    );
    open.disabled = !p;
    open.className = 'vs-part';
    const takes = el('div', 'vs-takes');
    p?.takes.forEach((take, i) => {
        const b = button(
            '',
            'Watch take ' + (i + 1) + ' · Seed ' + (take.seed || 'unknown') + '. The picked take stays in the cut.',
            () => {
                form.browse.set(p.i, take.id);
                form.view('take');
            },
            'Take ' + (i + 1)
        );
        b.className = 'take' + (take.picked ? ' good' : '');
        b.setAttribute('aria-pressed', selected === take);
        const file = take.picked ? form.ui.cut : form.watched === take.id && form.ui.candidate;
        if (file) {
            const thumb = el('video');
            thumb.preload = 'metadata';
            thumb.muted = true;
            thumb.src = fileURL(file) + '#t=' + (p.start + 0.5) / form.fps;
            b.append(thumb);
        }
        const text = el('span', '', 'Take ' + (i + 1));
        text.append(el('small', '', take.picked ? '✓ In cut' : 'Preview'));
        b.append(text);
        takes.append(b);
    });
    const details = button(
        'Details',
        'Read the saved prompt, seed and sampler settings. Copy them to the draft to make a variation.',
        () => form.inspectTake()
    );
    details.disabled = !selected;
    const remove = button(
        'Remove take',
        'Review removal of this take. Removing the last take unlocks render settings and keeps the shots.',
        () => form.removeTake()
    );
    remove.className = 'vs-removeTake';
    remove.disabled = !selected || !!form.pending || form.uploading;
    const count = form.rangeTakes().length;
    const pick = button(
        count > 1 ? 'Use ' + count + ' parts' : 'Use take',
        'Update the selected cut and keep a backup. Other picks stay as they are.',
        () => form.run('pick', form.selection())
    );
    pick.className = 'pick';
    pick.disabled = !form.hasCandidate() || !!form.pending;
    form.review.replaceChildren(open, takes, details, remove, pick);
    showProgress(form);
    for (const b of form.shell.querySelectorAll('[data-view]')) b.disabled = !form.available(b.dataset.view);
}

export function showProgress(form) {
    const { job, samplingStep, liveImage, liveURL } = form;
    if (liveImage) {
        liveImage.hidden = !liveURL;
        if (liveURL) {
            if (liveImage.src !== liveURL) liveImage.src = liveURL;
        } else liveImage.removeAttribute('src');
        form.waiting.hidden = !!liveURL;
        if (!form.config.studio.sampler.preview) form.waiting.textContent = 'Live preview is disabled in Studio.';
        else if (form.pending?.previewMethod === 'none')
            form.waiting.textContent = 'Sampler previews are disabled in ComfyUI settings.';
        else
            form.waiting.textContent = samplingStep
                ? 'Waiting for a sampler frame. Check Preview method in ComfyUI settings.'
                : 'Waiting for the first sampler frame…';
    }
    form.progress.style.width = samplingStep ? (100 * samplingStep.value) / samplingStep.max + '%' : '0%';
    form.badge.textContent =
        job && samplingStep
            ? 'Part ' + job.part + ' · Step ' + samplingStep.value + ' / ' + samplingStep.max
            : form.mode === 'edit' && form.ui.preview ? 'Built preview' : modes[form.mode][0];
    const p = liveImage && job ? form.parts[job.part - 1] : form.current;
    form.context.textContent = p
        ? 'Part ' + (p.i + 1) + (p.to - p.from === 1 ? ' · Shot ' : ' · Shots ') + p.range
        : 'Shot ' + (form.index + 1);
    form.context.hidden = liveImage && job ? !p : !form.row;
}

function changedJoin(parts, index) {
    const current = parts[index];
    const take = current.takes[current.pick];
    if (!index || !take) return false;
    // A short H3 part can use visible frames from more than one earlier take.
    const history = take.motion_takes ?? [take.previous];
    return history.some((id, i) => {
        const part = parts[index - history.length + i];
        return part?.takes[part.pick]?.id !== id;
    });
}

export function tracks(form) {
    const box = timeline(form);
    const lane = box.querySelector('[data-track=parts]');
    if (lane) {
        box.querySelector('[data-track=shots]').after(lane);
        lane.querySelector('.ct-lane-name').textContent = 'Parts';
        lane.querySelectorAll('.ct-cell').forEach((cell, i) => {
            const p = form.parts[i];
            cell.dataset.part = i;
            const check = changedJoin(form.parts, i);
            cell.classList.toggle('used', p.pick >= 0);
            cell.classList.toggle('check', check);
            const status = p.pick < 0 ? 'Pending' : (check ? '⚠ Check join · ' : '✓ ') + 'T' + (p.pick + 1);
            cell.replaceChildren(
                el('b', '', String(i + 1)),
                el('span', 'part-name', '  ·  Shots ' + p.range),
                el('span', 'chosen', '  ' + status)
            );
            describe(
                cell,
                'Review part ' +
                    (i + 1) +
                    ' · Shots ' +
                    p.range +
                    ' · ' +
                    p.count +
                    ' frames at ' + form.fps + ' fps (' + Number((p.count / form.fps).toFixed(3)) + ' s) · ' +
                    p.takes.length +
                    (p.takes.length === 1 ? ' take · ' : ' takes · ') +
                    status
            );
            cell.tabIndex = 0;
            cell.setAttribute('role', 'button');
            cell.setAttribute('aria-label', 'Open part ' + (i + 1));
            cell.onpointerdown = e => {
                e.stopPropagation();
                e.preventDefault();
            };
            cell.onclick = () => form.goPart(i);
            cell.onkeydown = e => {
                if (['Enter', ' '].includes(e.key)) {
                    e.preventDefault();
                    form.goPart(i);
                }
            };
        });
    }
    for (const [track, dest] of Object.entries({
        shots: 'Editor',
        refs: 'Assignment',
        prompts: 'Editor',
        footage: 'Media',
        audio: 'Audio',
        transitions: 'Transitions',
        parts: 'Parts',
        time: 'Cuts',
    })) {
        const name = box.querySelector('[data-track="' + track + '"] .ct-lane-name');
        if (name) {
            describe(name, 'Open ' + form.sections.shortLabels[dest]);
            name.onclick = () => form.open(form.sections.owner(dest), dest);
        }
    }
    box.querySelector('.ct-tracks').addEventListener(
        'pointerdown',
        event => {
            if (event.target.closest('.ct-edge')) {
                if (form.pending) {
                    event.preventDefault();
                    event.stopImmediatePropagation();
                } else form.open('Timeline', 'Cuts');
                return;
            }
            const shot = event.target.closest('[data-shot]');
            if (!shot || event.button !== 0) return;
            event.stopImmediatePropagation();
            form.jump(+shot.dataset.shot, true);
            const dest = { refs: 'Assignment', transitions: 'Transition', prompts: 'Editor', shots: 'Editor' }[
                shot.closest('[data-track]').dataset.track
            ];
            if (dest) form.open(form.sections.owner(dest), dest);
        },
        true
    );
    const build = button(
        'Build timeline',
        'Apply the current sources, timing and ordered prompts. Reset timeline first to discard manual edits.',
        () => form.run('build')
    );
    build.className = 'vs-build';
    const reset = button(
        'Reset timeline',
        form.timelineLocked
            ? 'Clear all takes to unlock render settings. Choose whether to keep or clear the shots and prompts.'
            : 'Clear shots, shot prompts and planned parts. Keep sources, prepared videos and settings. Click Build timeline when ready.',
        () => form.resetTimeline()
    );
    reset.className = 'vs-resetTimeline';
    box.querySelector('.ct-toolbar .ct-grow').before(build, reset);
    return box;
}
