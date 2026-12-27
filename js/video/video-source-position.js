/** Source-player trim controls. Copyright (c) 2026 r-vage. Apache-2.0. */
import { block, icon, iconButton } from './loader-editor.js';
import { button, element } from '../panels/panel-controls.js';

export function sourcePosition(seconds, duration, fps, count) {
    const [numerator, denominator = 1] = String(fps ?? '').split('/').map(Number);
    const rate = numerator / denominator;
    const time = Math.max(0, Number.isFinite(seconds) ? seconds : 0);
    if (!Number.isFinite(rate) || rate <= 0) return { time, rate: null, frame: null, last: null };
    const last = Number.isInteger(count) && count > 0 ? count - 1
        : Number.isFinite(duration) && duration > 0 ? Math.max(0, Math.ceil(duration * rate - 1e-8) - 1) : null;
    const frame = Math.min(last ?? Infinity, Math.floor(time * rate + 1e-5));
    return { time, rate, frame, last };
}

export function sourceTimeLabel(seconds) {
    const milliseconds = Math.max(0, Math.round(seconds * 1000));
    const pad = (value, length = 2) => String(value).padStart(length, '0');
    const hours = Math.floor(milliseconds / 3600000);
    return `${hours ? `${pad(hours)}:` : ''}${pad(Math.floor(milliseconds / 60000) % 60)}:${pad(Math.floor(milliseconds / 1000) % 60)}.${pad(milliseconds % 1000, 3)}`;
}

export function createSourcePositionControls(video, setStart) {
    let source = null, info = null, trim = null, destroyed = false;
    const root = element('div', 'evl-position'); root.setAttribute('role', 'group'); root.setAttribute('aria-label', 'Preview controls');
    const label = element('span', 'ml-frame'); label.setAttribute('aria-label', 'Source preview position');
    label.title = 'Zero-based source frame estimated from the reported source FPS (≈). Variable-frame-rate files need Preview trim for exact review.';
    const active = block('ml-range'), needle = block('ml-needle'), scrub = element('input', 'ml-scrub');
    scrub.type = 'range'; scrub.min = 0; scrub.step = 'any';
    scrub.setAttribute('aria-label', 'Seek preview');
    scrub.oninput = () => seek(scrub.valueAsNumber);
    const clock = element('span', 'ml-clock');
    const play = iconButton('play', 'Play preview', () => {
        if (video.paused) void video.play().catch(() => {});
        else video.pause();
    });
    play.className = 'ml-play';
    const sound = button('Mute', 'Mute preview', () => { video.muted = !video.muted; });
    const seconds = element('input', 'ml-seconds medium');
    seconds.type = 'number'; seconds.min = '0'; seconds.step = 'any';
    seconds.setAttribute('aria-label', 'Seek source seconds'); seconds.title = 'Enter a source time in seconds and press Enter. This only moves the preview; Set start here applies it to this slot.';
    const position = () => sourcePosition(video.currentTime, video.duration, info?.fps, info?.frame_count_estimate);
    const ready = () => Boolean(video.readyState >= 1 && !video.error);
    function seek(time) {
        if (!ready() || !Number.isFinite(time)) return;
        video.pause();
        const max = Number.isFinite(video.duration) ? Math.max(0, video.duration - 1e-6) : Infinity;
        video.currentTime = Math.max(0, Math.min(time + 1e-6, max));
        refresh();
    }
    function step(delta) {
        const value = position();
        if (value.frame !== null) seek(Math.max(0, Math.min(value.last ?? Infinity, value.frame + delta)) / value.rate);
    }
    const previous = iconButton('back', 'Previous source frame', () => step(-1));
    const next = iconButton('forward', 'Next source frame', () => step(1));
    const apply = button('Set start here', 'Set start frame from preview', () => {
        const value = position();
        if (!source || video.seeking || !ready() || value.frame === null || value.frame > 2 ** 31 - 1) return;
        video.pause(); setStart(source.id, value.frame);
    });
    previous.title = next.title = 'Step the source preview by one frame at its reported FPS. Does not change the trim until Set start here is clicked.';
    apply.title = 'Use the preview position as this slot’s zero-based Start frame. Load cap stays unchanged. For variable frame rates, check Preview trim.';
    const commit = () => { if (seconds.value !== '' && seconds.checkValidity()) seek(seconds.valueAsNumber); };
    seconds.onchange = commit;
    seconds.onkeydown = event => { if (event.key === 'Enter') { event.preventDefault(); commit(); seconds.blur(); } };
    root.append(block('ml-seek', block('ml-rail', active, needle, scrub)),
        block('line ml-transport', play, previous, next, clock, label, element('span', 'grow'), seconds, apply, sound));
    function refresh() {
        if (destroyed || root.hidden) return;
        const value = position(), available = ready(), duration = video.duration;
        const timed = available && Number.isFinite(duration) && duration > 0;
        scrub.disabled = !timed;
        play.disabled = Boolean(video.error);
        if (play.dataset.paused !== String(video.paused)) {
            play.dataset.paused = String(video.paused);
            play.setAttribute('aria-label', video.paused ? 'Play preview' : 'Pause preview');
            play.replaceChildren(icon(video.paused ? 'play' : 'pause'));
        }
        const mute = video.muted ? 'Unmute' : 'Mute';
        if (sound.textContent !== mute) {
            sound.textContent = mute;
            sound.setAttribute('aria-label', mute + ' preview');
        }
        scrub.max = timed ? duration : 1;
        scrub.value = value.time;
        const percent = t => (timed ? Math.min(100, 100 * t / duration) : 0) + '%';
        active.style.left = percent(trim?.start || 0);
        active.style.right = trim ? percent(Math.max(0, duration - trim.end)) : '0';
        needle.style.left = percent(value.time);
        const text = video.error ? 'Unavailable' : sourceTimeLabel(value.time);
        if (clock.textContent !== text) clock.textContent = text;
        const frame = value.frame === null ? '' : 'Frame ≈ ' + value.frame;
        if (label.textContent !== frame) label.textContent = frame;
        seconds.disabled = !available;
        if (document.activeElement !== seconds) seconds.value = value.time.toFixed(3);
        previous.disabled = !available || value.frame === null || value.frame <= 0;
        next.disabled = !available || value.frame === null || (value.last !== null && value.frame >= value.last);
        apply.disabled = video.seeking || !available || value.frame === null || value.frame > 2 ** 31 - 1;
    }
    const events = ['play', 'volumechange', 'loadedmetadata', 'loadeddata', 'durationchange', 'seeking', 'seeked', 'timeupdate', 'pause', 'ended', 'emptied', 'error'];
    for (const event of events) video.addEventListener(event, refresh);
    return {
        element: root, refresh,
        source(row, data, range) {
            source = row?.file ? row : null; info = data; trim = range;
            root.hidden = !video.getAttribute('src');
            for (const control of [previous, next, seconds, apply, label]) control.hidden = !source;
            refresh();
        },
        destroy() { destroyed = true; source = info = null; for (const event of events) video.removeEventListener(event, refresh); },
    };
}
