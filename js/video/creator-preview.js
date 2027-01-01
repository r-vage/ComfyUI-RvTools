/** The review movie supplies the playback clock. Scrubbing also works before the first queue. */
import { api } from '../comfy/index.js';
import { element as el } from '../panels/panel-controls.js';
import { button, describe } from './creator-help.js';

export function canMatchFootage(c) {
    const motion = c.planning?.motion?.[c.planning.model];
    return c.studio && !c.run && motion?.match_fps && motion.guide !== 'Prepared control video'
        && c.media.some(m => m.kind === 'video' && !m.missing);
}

export function previewOptions(form) {
    const options = { preview: 'Timeline edit' };
    if (!form.videos.length) return options;
    const { run, planning, preprocess } = form.config;
    const saved = run?.source_guidance?.prepared_guide;
    if (saved) {
        options.preview_guide = 'Saved guide';
        if (preprocess?.remove_background && form.config.prepared?.foreground) options.preview_foreground = 'Foreground';
        const originals = form.config.original_media?.filter(m => m.kind === 'video') ?? [];
        if (!originals.length || !originals.every(m => m.file)) return options;
    }
    options.preview_video = 'Original footage';
    if (canMatchFootage(form.config)) options.preview_matched = 'Matched footage';
    if (preprocess?.remove_background) options.preview_foreground = 'Foreground';
    if (!saved && preprocess?.prepare_guide && form.controller.spec.planning.guides[planning?.model]) {
        options.preview_guide = 'Motion guide';
    }
    return options;
}

// Automatic H3 uses RGB footage without a visual target and outlines with one.
// Ignore sound fields and keep the guide when only the wording changes.
export function automaticGuideTarget(c) {
    const model = c.planning?.model;
    if (c.run || model !== 'H3 video to video' || c.planning.motion?.[model]?.guide !== 'Automatic') return null;
    const visual = text => !!text?.split(/^[ \t]*(?:overall_soundscape|non_diegetic_music)[ \t]*:/im, 1)[0].trim();
    if (visual(c.direction) || c.shots.some(s => visual(s.prompt))) return true;
    const pictures = new Set(c.media.filter(m => m.kind === 'image' && !m.missing).map(m => m.id));
    return c.shots.length ? c.shots.some(s => pictures.has(s.image)) : !!(c.pending_images?.length ?? pictures.size);
}

export function reviewKey(c) {
    // Prompt drafting and locking leave an otherwise valid movie available.
    const motion = c.planning?.motion?.[c.planning.model];
    return JSON.stringify([c.planning?.model, c.planning?.guidance, c.preprocess, motion?.guide, motion?.match_fps, motion?.scail_pose, automaticGuideTarget(c),
        c.resolution, c.aspect, c.image_fit, c.width, c.height, c.media, c.prepared, c.video.audio, c.tail_trim,
        c.audio.master, c.audio.soundtrack, c.audio.fit, c.transition, c.shots.map(s => [s.duration, s.image, s.transition])]);
}

export function seekVideo(video, seconds) {
    // Chromium can truncate twice when converting currentTime to microseconds.
    // Seek just inside the requested frame without moving the editor's cut.
    video.currentTime = seconds > 0 ? seconds + 2e-6 : 0;
}

function player(form, preview) {
    const video = el('video');
    video.controls = true;
    video.playsInline = true;
    video.preload = 'auto';
    video.setAttribute('aria-label', 'Timeline preview');
    describe(video, 'Use the video controls to review cuts, adjust volume or watch full screen. Playback stays inside the editor.');
    const current = () => video === form.player && video.isConnected;
    const track = () => {
        if (!current() || video.paused) return;
        form.seek(video.currentTime, true);
        form.frame = requestAnimationFrame(track);
    };
    video.onplaying = () => {
        if (!current()) return;
        form.setPlaying(true);
        cancelAnimationFrame(form.frame);
        track();
    };
    video.onpause = video.onseeked = video.onended = () => {
        if (!current() || video.seeking || !video.paused) return;
        form.setPlaying(false);
        form.seek(video.currentTime, true);
        form.select(form.atTime());
    };
    video.onloadedmetadata = () => {
        if (current() && form.position > 0) seekVideo(video, form.position);
    };
    video.onerror = () => {
        if (current()) form.status.textContent = 'The preview could not be opened. Use Build preview to refresh it.';
    };
    video.src = api.apiURL('/view?' + new URLSearchParams(preview.file));
    return video;
}

export function previewPanel(form, liveImage = null) {
    const preview = form.ui.preview;
    const panel = el('div', 'ct-monitor ct-stack'), bar = el('div', 'ct-line');
    const switcher = describe(el('select'), 'Choose the edit, original footage or a processed video. Run to Creator to build the preview with sound.');
    switcher.setAttribute('aria-label', 'Preview source');
    for (const [action, label] of Object.entries(previewOptions(form))) switcher.add(new Option(label, action));
    if (form.config.media.some(m => m.kind === 'image')) switcher.add(new Option('Assigned reference','reference'));
    else form.referenceOnly = false;
    switcher.value = form.referenceOnly ? 'reference' : form.previewAction;
    switcher.onchange = () => {
        form.pausePreview();
        form.referenceOnly = switcher.value === 'reference';
        if (!form.referenceOnly && switcher.value !== form.previewAction) {
            form.previewSource = switcher.value;
            delete form.ui.preview;
        }
        form.render();
    };
    switcher.disabled = switcher.options.length < 2;
    form.shotCounter = el('strong', 'ct-shot-counter');
    bar.append(form.shotCounter, el('span', 'ct-hint', form.referenceOnly ? 'Edit reference' : preview
        ? (preview.audio ? 'Preview with sound' : 'Preview · No soundtrack')
        : 'Local preview'), el('span', 'ct-grow'), switcher);
    const screen = el('div', 'ct-screen');
    form.player = form.video = null;
    if (liveImage) {
        screen.append(liveImage);
    } else if (preview && !form.referenceOnly) {
        form.player = player(form, preview);
        screen.append(form.player);
    } else {
        form.video = el('video'); form.video.muted = true; form.video.playsInline = true;
        form.image = el('img'); form.image.alt = 'Assigned reference';
        form.placeholder = el('span', 'ct-hint');
        screen.append(form.video, form.image, form.placeholder);
    }
    const scrub = form.scrub = el('input','ct-scrub');
    Object.assign(scrub,{type:'range',min:0,max:Math.max(0, Math.ceil(form.total * form.fps)-1),step:1,disabled:!form.total});
    scrub.setAttribute('aria-label','Scrub by frame');
    describe(scrub,'Seek to a specific frame of the timeline.');
    scrub.oninput = () => {
        form.pausePreview();
        form.seek(scrub.valueAsNumber / form.fps);
        form.select(form.atTime()); form.follow();
    };
    const transport = el('div','ct-transport');
    const play = button('▶','Play or pause locally without queuing a render.',() => form.play(),'Play');
    play.className = 'ct-primary';
    play.disabled = !!liveImage || !form.total || !form.player && !form.referenceOnly && ['preview_guide','preview_foreground','preview_matched'].includes(form.previewAction);
    form.setPlaying = playing => {
        form.playing = playing;
        play.textContent = playing ? 'Ⅱ' : '▶';
        play.setAttribute('aria-label', playing ? 'Pause' : 'Play');
    };
    const step = (symbol,dir,label) => button(symbol, 'Pause and go to the ' + label.toLowerCase() + '.', () => form.stepShot(dir), label);
    form.arrows = [step('⏮',-1,'Previous shot'),step('⏭',1,'Next shot')];
    const controls = el('div','ct-line');
    controls.append(form.arrows[0],play,form.arrows[1]);
    const end = el('div','ct-line');
    form.pin = button('Pin edit','Keep editing this shot while the playhead visits other shots.',() => {
        form.pinned = !form.pinned;
        if (!form.pinned) form.select(form.atTime());
        form.syncSelection();
    },'Pin edit');
    form.pin.disabled = !form.row;
    form.frameLabel = el('small','ct-hint');
    end.append(form.frameLabel,form.pin);
    form.readout = el('strong','ct-clock');
    transport.append(form.readout,controls,end);
    panel.append(bar,screen,scrub,transport);
    return panel;
}

export function seekPreview(form, time, index, fromPlayer) {
    const shots = form.config.shots;
    form.shotCounter.textContent = shots.length ? 'Shot ' + (index + 1) + ' / ' + shots.length : 'Preview';
    const frame = Math.floor(time * form.fps + 1e-6);
    form.scrub.value = frame;
    form.arrows[0].disabled = index <= 0;
    form.arrows[1].disabled = index < 0 || index >= shots.length-1;
    form.frameLabel.textContent = 'Frame ' + frame;
    if (form.player) {
        if (!fromPlayer && form.player.readyState) seekVideo(form.player, time);
        return;
    }
    if (!form.video) return; // The sampler owns the screen during Live.
    const shot = shots[form.referenceOnly ? form.index : index], src = form.url(form.config.media.find(m => m.id === shot?.image));
    const mode = form.referenceOnly ? 'reference' : form.previewAction;
    const processed = mode === 'preview_foreground' || mode === 'preview_guide' || mode === 'preview_matched'
        || (mode === 'preview_video' && !!form.config.run?.source_guidance?.prepared_guide);
    const showVideo = !form.referenceOnly && !processed && form.videoLength && (mode === 'preview_video' || !src);
    form.image.hidden = processed || !src || !!showVideo;
    if (!form.image.hidden && form.image.getAttribute('src') !== src) form.image.src = src;
    form.placeholder.hidden = !form.image.hidden || !!showVideo;
    form.placeholder.textContent = processed ? 'Use Build preview to review this video.' : shot ? 'No visual source assigned' : 'Preview';
    form.video.hidden = !showVideo;
    if (!showVideo) return;
    let at = (form.total ? time / form.total : 0) * form.videoLength;
    const clips = form.videos;
    for (const clip of clips) {
        if (at >= clip.length && clip !== clips.at(-1)) { at -= clip.length; continue; }
        const source = form.url(clip.item);
        if (source && form.video.getAttribute('src') !== source) form.video.src = source;
        form.video.currentTime = at + (clip.item.start || 0);
        break;
    }
}
