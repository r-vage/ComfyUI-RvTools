/** Persistent video playlist editor. Copyright (c) 2026 r-vage. MIT License. */
import { uuid } from '../shared/uuid.js';
import { api } from '../comfy/index.js';
import { isConfiguringGraph } from '../widgets/widget-utils.js';
import { LoaderEditor, numberLabel, toggle } from './loader-editor.js';
import { createVideoBrowser, videoElement as el, videoFileKey, videoPath, videoURL } from './video-browser.js';
import { videoSlots } from './video-slots.js';
import { selectedVideoPreviewRows, videoOverlaySettings, isVideoOverlay } from './video-overlays.js';
import { createSourcePositionControls } from './video-source-position.js';

const acceptsVideo = file => /\.(mp4|webm|mkv|mov|avi|m4v|mpg|mpeg|ts)$/i.test(file.name);
// A graph reload can replace nodes without calling their onRemoved hooks.
const previewOwners = new Set();
export function releaseVideoPreviews() {
    for (const reset of previewOwners) reset(true);
}

export function createVideoEditor(node, binding) {
    let disposed = false, revision = 0, probeRevision = 0, job = null, jobRunning = false, poll = null, selectedSource = null;
    let joined = null, trim = null, report = '', uploadChain = Promise.resolve();
    let sourceRange = null, rangeKey = null, seekPending = false, playbackFrame = null;
    let pickerTarget = null, uploadTarget = null;
    const fileRevisions = new Map();
    const fileRevisionKey = (id, field = 'file') => JSON.stringify([id, field]);
    const probes = new Map(), controllers = new Set();
    const actions = {
        rows: () => rows(), active: () => currentRow()?.id, update: editRow,
        render: () => render(), probe: file => probes.get(videoFileKey(file)),
        include(id) { editRow(id, { enabled: !rows().find(row => row.id === id).enabled }); },
        select(id) { present({ activeId: id, tab: 'source' }); render(); },
        choose(field = 'file') {
            if (!currentRow()) actions.add();
            browser.close();
            pickerTarget = { id: currentRow().id, field };
            browser.open();
        },
        play() { if (video.paused) void video.play().catch(() => {}); else video.pause(); },
        close: () => browser.close(),
        assign: assignFile,
        add() {
            const next = rows().slice();
            if (next.length >= 128) return;
            const row = { id: uuid(), file: null, start_frame: 0, load_cap: 0, enabled: true, mute: false, use_metadata: false };
            next.push(row);
            present({ activeId: row.id, tab: 'source' });
            persist(next);
        },
        remove: () => removeRow(currentRow()?.id),
        duplicate: () => duplicateRow(currentRow()?.id),
        reorder(from, to) {
            const next = rows().slice(), a = next.findIndex(row => row.id === from), b = next.findIndex(row => row.id === to);
            if (a >= 0 && b >= 0 && a !== b) { next.splice(b, 0, next.splice(a, 1)[0]); persist(next); }
        },
        thumbnail: file => videoURL('/rvtools/load_video/thumbnail', file),
        restore(config, id) {
            present({ activeId: id, tab: 'source' });
            binding.controller.edit(state => { state.config = config; }, false);
            actions.changed(true); void probeRows();
        },
        changed(refresh) { markStale(); render(refresh); },
    };
    const ui = new LoaderEditor(binding.controller, true, actions);
    const root = ui.shell;
    const fileInput = document.createElement('input'); fileInput.type = 'file'; fileInput.multiple = true;
    fileInput.accept = 'video/*,.mkv,.avi,.m4v,.ts'; fileInput.hidden = true;
    const video = document.createElement('video'); video.playsInline = true; video.preload = 'metadata';
    video.setAttribute('aria-label', 'Video preview');
    const positionControls = createSourcePositionControls(video, (id, frame) => editRow(id, { start_frame: frame }));
    const status = ui.status;
    const build = el('button', 'Build joined preview', 'primary'), trimPreview = el('button', 'Preview trim');
    trimPreview.title = 'Preview selected trim with its layers and measured frame timing.';
    const cancel = el('button', 'Cancel preview'); cancel.hidden = true;
    ui.screen.append(video);
    ui.under.append(positionControls.element);
    ui.footer.append(cancel, trimPreview, build);
    root.append(fileInput, binding.buildProgress);
    video.onclick = actions.play;

    const presentation = () => node.properties?.rvtoolsVideo || {};
    function changeGraph(action) {
        node.graph?.beforeChange?.();
        action();
        node.graph?.afterChange?.();
        node.setDirtyCanvas?.(true, true);
    }
    function present(patch) {
        const value = { ...presentation(), ...patch };
        if (JSON.stringify(value) === JSON.stringify(presentation())) return;
        changeGraph(() => { node.properties ||= {}; node.properties.rvtoolsVideo = value; });
    }
    const rows = () => binding.config.clips;
    const currentRow = () => rows().find(row => row.id === presentation().activeId) ?? rows()[0];
    function persist(next, mediaChanged = true, input) {
        ui.remember(input);
        binding.controller.edit(state => { state.config.clips = next; }, false);
        if (mediaChanged) markStale();
        else status.textContent = 'Metadata source saved.';
        render(!input);
    }
    function editRow(id, patch, input) {
        const next = rows().map(row => {
            let value = row.id === id ? { ...row, ...patch } : { ...row };
            if (patch.use_metadata && row.id !== id) value.use_metadata = false;
            if (!value.enabled || !value.file) value.use_metadata = false;
            return value;
        });
        if ('start_frame' in patch || 'load_cap' in patch) {
            present({ activeId: id, tab: 'source' });
        }
        persist(next, Object.keys(patch).some(name => name !== 'use_metadata'), input);
    }
    function addFiles(files) {
        const next = rows().slice();
        let added = null;
        for (const file of files) {
            const empty = next.find(row => !row.file);
            if (next.length >= 128 && !empty) { status.textContent = 'A playlist supports at most 128 clips.'; break; }
            const ref = { type: file.type || 'input', subfolder: file.subfolder || '', filename: file.filename || file.name };
            added = empty || { id: uuid(), start_frame: 0, load_cap: 0, enabled: true, mute: false, use_metadata: false };
            added = { ...added, file: ref };
            if (empty) next[next.indexOf(empty)] = added;
            const key = fileRevisionKey(added.id);
            fileRevisions.set(key, (fileRevisions.get(key) || 0) + 1);
            if (!empty) next.push(added);
        }
        if (added) { present({ activeId: added.id, tab: 'source', openClips: [...new Set([...(presentation().openClips || []), added.id])] }); persist(next); }
        void probeRows();
    }
    function duplicateRow(id = presentation().activeId) {
        const next = rows().slice(), row = next.find(item => item.id === id); if (!row || next.length >= 128) return;
        const copy = { ...JSON.parse(JSON.stringify(row)), id: uuid(), use_metadata: false };
        next.splice(next.findIndex(item => item.id === row.id) + 1, 0, copy);
        present({ activeId: copy.id, tab: 'source' }); persist(next);
    }
    function removeRow(id = presentation().activeId) {
        const row = rows().find(item => item.id === id); if (!row) return;
        const next = rows().filter(item => item.id !== row.id);
        for (const field of ['file', 'mask']) {
            const key = fileRevisionKey(id, field); fileRevisions.set(key, (fileRevisions.get(key) || 0) + 1);
        }
        present({ activeId: id === presentation().activeId ? next[0]?.id || null : presentation().activeId,
            openClips: (presentation().openClips || []).filter(key => key !== id) }); persist(next);
    }
    function assignFile(id, file, field = 'file') {
        const next = rows().slice(), index = next.findIndex(item => item.id === id);
        if (index < 0) return;
        const row = next[index] = { ...next[index] };
        const key = fileRevisionKey(id, field); fileRevisions.set(key, (fileRevisions.get(key) || 0) + 1);
        const reference = file ? { type: file.type || 'input', subfolder: file.subfolder || '', filename: file.filename || file.name } : null;
        if (field === 'mask') row.overlay = { ...videoOverlaySettings(row, binding.effects), mask: reference };
        else row.file = reference;
        present({ activeId: id, tab: 'source', openClips: [...new Set([...(presentation().openClips || []), id])] });
        persist(next); void probeRows();
    }
    function source(file) {
        const key = file ? videoFileKey(file) : null;
        if (key === selectedSource) return;
        selectedSource = key;
        rangeKey = null; sourceRange = null; seekPending = false;
        video.pause();
        if (file) { video.src = videoURL('/view', file); video.load(); }
        else { video.removeAttribute('src'); video.load(); }
    }
    function stopPlaybackWatch() {
        if (playbackFrame !== null) cancelAnimationFrame(playbackFrame);
        playbackFrame = null;
    }
    function seekRangeStart() {
        if (!sourceRange || video.readyState < 1) return;
        seekPending = false;
        // Seek just inside the frame: media timestamps are quantized to µs,
        // and floating-point subtraction can otherwise show the preceding one.
        video.currentTime = sourceRange.start + 1e-6;
    }
    function applySourceRange(row, info) {
        // HTML video seeks by seconds, not frame index. The exact trim button
        // uses decoded source timestamps when a file has variable frame timing.
        const [numerator, denominator = 1] = String(info?.fps || '').split('/').map(Number);
        const rate = numerator / denominator;
        const key = row && rate > 0 && Number.isFinite(rate) ? `${row.id}:${row.start_frame}:${row.load_cap}:${rate}` : null;
        if (key === rangeKey) return;
        rangeKey = key; sourceRange = null; seekPending = false;
        if (!key) return;
        const duration = Number.isFinite(info.duration) ? info.duration : Infinity;
        const start = Math.min(row.start_frame / rate, Math.max(0, duration - 1 / rate));
        const end = Math.min(row.load_cap ? (row.start_frame + row.load_cap) / rate : duration, duration);
        sourceRange = { start, end, last: Math.max(start, end - 1 / rate), capped: end < duration };
        video.pause(); seekPending = true; seekRangeStart();
    }
    function checkRangeEnd() {
        if (!sourceRange?.capped || video.paused || video.currentTime < sourceRange.end) return;
        video.pause();
        video.currentTime = sourceRange.last + 1e-6;
    }
    function watchPlayback() {
        playbackFrame = null;
        if (disposed || video.paused) return;
        checkRangeEnd();
        positionControls.refresh();
        if (sourceRange && !video.paused) playbackFrame = requestAnimationFrame(watchPlayback);
    }
    video.addEventListener('loadedmetadata', () => { if (seekPending) seekRangeStart(); });
    video.addEventListener('play', () => {
        if (!sourceRange) return;
        if (video.currentTime < sourceRange.start || video.currentTime >= sourceRange.last) seekRangeStart();
        stopPlaybackWatch(); playbackFrame = requestAnimationFrame(watchPlayback);
    });
    video.addEventListener('pause', stopPlaybackWatch);
    video.addEventListener('timeupdate', checkRangeEnd);
    function updatePlayer() {
        const tab = presentation().tab, row = currentRow(), info = row?.file ? actions.probe(row.file) : null;
        const result = tab === 'joined' ? joined : tab === 'trim' ? trim : null;
        const view = (name, value, enabled = true) => toggle(name, value === (result ? tab : 'source'), () => {
            present({ tab: value }); updatePlayer();
        }, enabled);
        ui.views.replaceChildren(view('Source', 'source'), ...trim ? [view('Trim', 'trim')] : [],
            view('Joined', 'joined', !!joined));
        const file = result?.file ?? row?.file;
        ui.empty.hidden = !!file;
        video.hidden = !file;
        source(!result && info?.input_subfolder ? { ...file, subfolder: info.input_subfolder } : file);
        applySourceRange(result ? null : row, info);
        positionControls.source(result ? null : row, result ? null : info, sourceRange);
        ui.name.textContent = result ? result.label : row ? numberLabel(ui.index) + ' · ' + (file?.filename || 'Empty slot') : 'Drop videos to begin';
        ui.name.title = result ? report : file?.filename ?? '';
        ui.signal.textContent = result?.stale ? 'Outdated · rebuild' : !result && info?.width
            ? `${info.width}×${info.height} · ${info.fps} fps · ${info.duration?.toFixed(2)} s` : '';
        ui.signal.classList.toggle('warn', !!result?.stale);
    }
    function render(refresh = true) {
        if (disposed || binding.controller.invalid) return;
        videoSlots(ui, binding, actions, refresh);
        const row = currentRow();
        trimPreview.disabled = jobRunning || !row?.file;
        build.disabled = jobRunning || !rows().some(r => r.enabled && r.file && !isVideoOverlay(r));
        updatePlayer();
    }
    async function probeRows() {
        const requestedRevision = probeRevision;
        for (const row of rows()) {
            if (disposed || requestedRevision !== probeRevision) return;
            if (!row.file) continue;
            const key = videoFileKey(row.file);
            if (probes.has(key)) continue;
            probes.set(key, { loading: true });
            const controller = new AbortController(); controllers.add(controller);
            try {
                const response = await api.fetchApi(videoPath('/rvtools/load_video/probe', row.file), { signal: controller.signal, cache: 'no-store' });
                const info = await response.json();
                if (disposed || controller.signal.aborted || requestedRevision !== probeRevision) return;
                probes.set(key, info); render(key === (currentRow()?.file && videoFileKey(currentRow().file)) && !ui.form.contains(document.activeElement));
                if (info.error) status.textContent = `${row.file.filename}: ${info.error}`;
            } catch (error) { if (!disposed && requestedRevision === probeRevision && error.name !== 'AbortError') { probes.set(key, { error: error.message }); render(); } }
            finally { controllers.delete(controller); }
        }
    }
    const browser = createVideoBrowser({
        host: () => ui.dialog || document.body,
        getState: () => presentation().browser || {},
        onStateChange: value => present({ browser: value }),
        onChoose: file => assignFile(pickerTarget?.id, file, pickerTarget?.field),
        onUpload() { uploadTarget = pickerTarget; fileInput.multiple = false; fileInput.click(); },
    });
    function uploadFiles(files, target = null) {
        const selected = [...files].filter(acceptsVideo);
        if (!selected.length) return;
        const generation = probeRevision, key = target ? fileRevisionKey(target.id, target.field) : null;
        const ticket = (fileRevisions.get(key) || 0) + 1;
        if (target) fileRevisions.set(key, ticket);
        uploadChain = uploadChain.then(async () => {
            const failures = [];
            let uploaded = 0, reused = 0;
            for (const [index, file] of selected.entries()) {
                if (disposed || generation !== probeRevision) return;
                status.textContent = `Uploading ${index + 1}/${selected.length}: ${file.name}`;
                const controller = new AbortController(); controllers.add(controller);
                try {
                    const data = new FormData(); data.append('video', file, file.name);
                    const response = await api.fetchApi('/rvtools/load_video/upload', { method: 'POST', body: data, signal: controller.signal });
                    const saved = await response.json();
                    if (!response.ok) throw new Error(saved.error || 'Upload failed');
                    if (!disposed && generation === probeRevision) {
                        if (saved.reused) reused++; else uploaded++;
                        if (target && fileRevisions.get(key) !== ticket) continue;
                        const ref = { type: 'input', subfolder: saved.subfolder || '', filename: saved.name };
                        const sourceKey = videoFileKey(ref);
                        if (!probes.get(sourceKey)?.loading) probes.delete(sourceKey);
                        if (selectedSource === sourceKey) selectedSource = null;
                        if (!target) addFiles([ref]);
                        else assignFile(target.id, ref, target.field);
                    }
                } catch (error) { if (!disposed && generation === probeRevision && error.name !== 'AbortError') failures.push(`${file.name}: ${error.message}`); }
                finally { controllers.delete(controller); }
            }
            if (!disposed && generation === probeRevision) {
                const counts = [uploaded && `Uploaded ${uploaded}`, reused && `Reused ${reused}`].filter(Boolean);
                status.textContent = [...counts, ...failures].join(' · ');
            }
        });
    }
    fileInput.onchange = () => { uploadFiles(fileInput.files, uploadTarget); fileInput.value = ''; uploadTarget = null; browser.close(); };
    root.ondragover = event => {
        if (event.dataTransfer.types.includes('Files')) { event.preventDefault(); root.classList.add('ml-drop'); }
    };
    root.ondragleave = event => { if (!root.contains(event.relatedTarget)) root.classList.remove('ml-drop'); };
    root.ondrop = event => {
        root.classList.remove('ml-drop');
        if (!event.dataTransfer.files.length) return;
        event.preventDefault(); event.stopPropagation();
        uploadFiles(event.dataTransfer.files);
    };
    function discard(result) {
        if (result?.job) void api.fetchApi(`/rvtools/load_video/preview/${result.job}`, {
            method: 'DELETE', keepalive: true,
        }).catch(() => {});
    }
    function resetPreviews(refresh = false) {
        previewOwners.delete(resetPreviews);
        revision++;
        void releaseJob();
        discard(joined); discard(trim); joined = trim = null;
        selectedSource = undefined;
        if (refresh) render();
    }
    async function releaseJob() {
        if (poll) clearTimeout(poll); poll = null;
        const previous = job; job = null; jobRunning = false; cancel.hidden = true;
        binding.showBuildProgress(null);
        if (previous) { try { await api.fetchApi(`/rvtools/load_video/preview/${previous}`, { method: 'DELETE', keepalive: true }); } catch { /* server expiry also cleans abandoned jobs */ } }
    }
    function markStale() {
        revision++;
        for (const result of [joined, trim]) if (result) result.stale = true;
        if (jobRunning) void releaseJob();
        status.textContent = joined ? 'Joined preview outdated' : 'Settings saved.';
    }
    async function buildPreview(selectedOnly) {
        if (disposed || jobRunning) return;
        const row = currentRow(); if (selectedOnly && !row?.file) return;
        const released = releaseJob();
        previewOwners.add(resetPreviews);
        const requestedRevision = ++revision;
        status.textContent = 'Building preview…'; jobRunning = true; cancel.hidden = false;
        binding.showBuildProgress({ stage: 'Preparing preview', value: 0, max: 0 }); render();
        await released;
        if (disposed || requestedRevision !== revision) return;
        let payload;
        try {
            payload = binding.previewOptions();
            payload.playlist = selectedOnly ? JSON.stringify({ version: 1, clips: selectedVideoPreviewRows(rows(), row) })
                : JSON.stringify({ version: 1, clips: rows().filter(item => item.file) });
        } catch (error) { status.textContent = error.message; await releaseJob(); render(); return; }
        try {
            const response = await api.fetchApi('/rvtools/load_video/preview', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || 'Preview request failed');
            if (disposed || requestedRevision !== revision) { await api.fetchApi(`/rvtools/load_video/preview/${data.id}`, { method: 'DELETE' }); return; }
            job = data.id; jobRunning = true; cancel.hidden = false;
            async function check() {
                if (!job || disposed || requestedRevision !== revision) return;
                try {
                    const response = await api.fetchApi(`/rvtools/load_video/preview/${job}`);
                    const data = await response.json();
                    if (disposed || requestedRevision !== revision) return;
                    if (!response.ok || data.status === 'error') throw new Error(data.error || 'Preview failed');
                    if (data.status === 'complete') {
                        const ready = { file: data.result, job, label: selectedOnly ? 'Trim · ' + row.file.filename : 'Joined preview' };
                        discard(selectedOnly ? trim : joined);
                        if (selectedOnly) trim = ready;
                        else joined = ready;
                        job = null; jobRunning = false; cancel.hidden = true;
                        binding.showBuildProgress(null);
                        status.textContent = selectedOnly ? 'Selected trim preview ready.' : 'Joined preview ready.';
                        present({ tab: selectedOnly ? 'trim' : 'joined' }); render();
                    } else {
                        if (data.progress) {
                            binding.showBuildProgress(data.progress);
                            const { stage, value, max } = data.progress;
                            const percent = Number.isFinite(value) && max > 0 ? ` ${Math.floor(Math.max(0, Math.min(1, value / max)) * 100)}%` : '';
                            status.textContent = `${stage || 'Building preview'}…${percent}`;
                        }
                        poll = setTimeout(check, 500);
                    }
                } catch (error) {
                    if (disposed || requestedRevision !== revision) return;
                    status.textContent = error.message; await releaseJob(); render();
                }
            }
            void check();
        } catch (error) { if (!disposed && requestedRevision === revision) { status.textContent = error.message; await releaseJob(); render(); } }
    }
    build.onclick = () => void buildPreview(false); trimPreview.onclick = () => void buildPreview(true);
    cancel.onclick = () => { revision++; void releaseJob().then(render); status.textContent = 'Preview cancelled.'; };
    video.addEventListener('error', () => { if (!disposed) status.textContent = 'Source cannot play in this browser or preview expired. Build a compatible preview.'; });
    for (const event of ['pointerdown', 'pointerup', 'pointermove', 'keydown', 'keyup', 'wheel', 'contextmenu']) root.addEventListener(event, e => e.stopPropagation());

    function refreshSettings() {
        if (node.id === -1) return;
        // The flexible preview absorbs control-row changes inside the user's
        // current/saved size. Fitting to content here would shrink every edit.
        node.setDirtyCanvas?.(true, true);
    }
    const originalDragOver = node.onDragOver, originalDrop = node.onDragDrop;
    node.onDragOver = function (event) { return [...(event.dataTransfer?.files || [])].some(acceptsVideo) || originalDragOver?.apply(this, arguments); };
    node.onDragDrop = function (event) { if ([...(event.dataTransfer?.files || [])].some(acceptsVideo)) { uploadFiles(event.dataTransfer.files); return true; } return originalDrop?.apply(this, arguments); };
    render();
    if (!isConfiguringGraph()) requestAnimationFrame(() => { if (!disposed) { refreshSettings(); void probeRows(); } });
    let cleaned = false;
    function destroy() {
        if (cleaned) return;
        cleaned = disposed = true;
        for (const controller of controllers) controller.abort();
        controllers.clear(); resetPreviews(); ui.destroy(); browser.destroy();
        stopPlaybackWatch(); positionControls.destroy();
        video.pause(); video.removeAttribute('src'); video.load();
    }
    return {
        render, destroy, close: () => ui.close(),
        settingsChanged() { binding.resolved = null; markStale(); refreshSettings(); render(); void probeRows(); },
        restore() {
            binding.resolved = null;
            ui.reset(); probeRevision++; resetPreviews();
            if (presentation().tab === 'metadata') ui.tab = 3;
            for (const controller of controllers) controller.abort();
            probes.clear();
            refreshSettings(); render(); void probeRows();
        },
        executed(message) {
            binding.resolved = message?.rvtools_load_inputs?.[0];
            revision++;
            void releaseJob();
            discard(joined);
            const file = message?.rvtools_video?.[0];
            joined = file ? { file, label: 'Joined output' } : null;
            report = message?.rvtools_report?.[0] || '';
            status.textContent = joined ? 'Joined output ready.' : 'Joined preview unavailable.';
            status.title = report.slice(-2000);
            if (joined) present({ tab: 'joined' });
            render();
        },
    };
}
