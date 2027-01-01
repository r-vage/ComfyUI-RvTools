import { app, api } from '../comfy/index.js';
import { emitLanguageRegistryChanged } from './registry-events.js';

const COMMAND = 'RvTools.WD14.Training';
const DIALOG = 'rvtools-wd14';
let announced;

function registered(id) {
    if (!id || id === announced) return;
    announced = id;
    emitLanguageRegistryChanged();
}

async function request(action, data = {}) {
    const response = await api.fetchApi('/rvtools/wd14/training', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, ...data }), timeoutMs: action === 'scan' ? null : 30000,
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || 'WD14 request failed.');
    return result;
}

function openTraining() {
    if (document.getElementById(DIALOG)) return;
    if (!document.getElementById(DIALOG + '-css')) {
        const link = document.createElement('link');
        link.id = DIALOG + '-css';
        link.rel = 'stylesheet';
        link.href = new URL('./wd14-training.css', import.meta.url).href;
        document.head.append(link);
    }
    const modal = document.createElement('dialog');
    modal.id = DIALOG;
    modal.setAttribute('aria-label', 'WD14 Training');
    modal.innerHTML = `
        <header><h2>WD14 Training</h2><span>Local classifier fine-tuning</span>
            <button data-id="close" aria-label="Close" title="Closing keeps active training running">✕</button>
        </header>
        <main>
            <fieldset data-id="setup">
                <section>
                    <h3>Dataset</h3>
                    <label>Base model<select data-id="model"></select></label>
                    <div class="wd-path">
                        <label>Location<select data-id="root"><option value="input">Input</option><option value="output">Output</option></select></label>
                        <label>Subfolder<input data-id="folder" placeholder="datasets/portraits" autocomplete="off"></label>
                    </div>
                    <small>Pair each image with a .txt file of the same name. Includes subfolders.</small>
                    <button data-id="scan">Check dataset</button>
                </section>
                <section>
                    <h3>Training</h3>
                    <div class="wd-grid">
                        <label title="Run the frozen model on CUDA when available or force CPU. The classifier trains on CPU.">Features
                            <select data-id="device"><option value="auto">Auto</option><option value="cuda">CUDA</option><option value="cpu">CPU</option></select>
                        </label>
                        <label title="How many passes to train. The export uses the epoch with the lowest validation loss.">Epochs
                            <input data-id="epochs" type="number" min="1" max="200"></label>
                        <label title="Number of cached image features per classifier update.">Batch size
                            <input data-id="batch" type="number" min="1" max="512"></label>
                        <label title="How far each update can move the classifier weights.">Learning rate
                            <input data-id="learning_rate" type="number" min="0.000001" max="0.1" step="any"></label>
                        <label title="Percent of images kept for validation only.">Validation %
                            <input data-id="validation" type="number" min="5" max="50"></label>
                        <label title="Use the same seed to repeat the image split and shuffle order.">Seed
                            <input data-id="seed" type="number" min="0" max="2147483647"></label>
                    </div>
                    <label>New model name<input data-id="name" value="WD14-custom" maxlength="68" autocomplete="off"></label>
                    <small>Trains existing general and character tags. Ratings stay fixed. Adds a verified copy to Smart LM.</small>
                </section>
            </fieldset>
            <section class="wd-library">
                <h3>Images</h3>
                <small data-id="summary">Check a dataset to review its captions.</small>
                <select data-id="filter" aria-label="Filter images">
                    <option value="all">All images</option>
                    <option value="issues">Needs review</option>
                    <option value="skipped">Skipped</option>
                    <option value="edited">Corrected</option>
                </select>
                <div data-id="list" class="wd-list"></div>
                <div data-id="pages" class="wd-row" hidden>
                    <button data-id="previous" aria-label="Previous page">‹</button>
                    <small data-id="page"></small>
                    <button data-id="next" aria-label="Next page">›</button>
                </div>
            </section>
            <section class="wd-review">
                <h3 data-id="title">Caption review</h3>
                <div class="wd-preview"><img hidden data-id="preview" alt="Selected dataset image">
                    <small data-id="placeholder">Select an image to preview it here.</small>
                </div>
                <label>Caption<textarea data-id="caption" rows="4" maxlength="16384" spellcheck="false"
                    placeholder="Comma-separated WD14 tags"></textarea></label>
                <small data-id="details">Only recognized tags can train. Include every tag that applies.</small>
                <div class="wd-row"><button data-id="undo" title="Remove this correction to read the original caption again">Use original</button>
                    <button data-id="save" title="Save to .rvtools-wd14.json and keep the original .txt file">Save correction</button></div>
                <small>Corrections stay in .rvtools-wd14.json. Original captions stay unchanged.</small>
            </section>
        </main>
        <footer>
            <div><div role="status" data-id="status"></div><progress hidden data-id="bar"></progress></div>
            <button data-id="stop" hidden title="Cancel the current job and discard its unfinished export">Stop</button>
            <button data-id="train" title="Train in a separate process and add a new local ONNX model to Smart LM">Train and add model</button>
        </footer>`;
    const el = Object.fromEntries([...modal.querySelectorAll('[data-id]')].map(e => [e.dataset.id, e]));
    let rows = [], sample = null, defaults, job, timer, available, busy = false;
    const pageSize = 100;
    let page = 0;
    const source = () => ({ model: el.model.value, root: el.root.value, folder: el.folder.value.trim().replace(/\/+$/, '') });
    const dirty = () => sample && sample.caption !== el.caption.value;
    const active = () => ['running', 'publishing', 'stopping'].includes(job?.state);
    const status = (text, kind = '') => {
        el.status.textContent = text;
        el.status.dataset.kind = kind;
    };
    function update() {
        el.setup.disabled = !!(busy || active() || dirty());
        el.list.inert = !!(busy || dirty());
        el.filter.disabled = !!(busy || dirty());
        el.pages.inert = el.filter.disabled;
        el.caption.disabled = busy || active() || !sample;
        el.save.disabled = el.caption.disabled || !dirty();
        el.undo.textContent = dirty() ? 'Discard edits' : 'Use original';
        el.undo.title = dirty() ? 'Discard unsaved changes' : 'Remove this correction to read the original caption again';
        el.undo.disabled = el.caption.disabled || !(dirty() || sample?.corrected);
        el.scan.disabled = !el.model.value || !el.folder.value.trim();
        el.train.disabled = el.setup.disabled || !available || rows.filter(r => !r.issue).length < 2;
        el.train.hidden = active();
        el.stop.hidden = !active();
        el.stop.disabled = busy || job?.state !== 'running';
    }
    async function perform(fn) {
        if (busy) return;
        busy = true;
        update();
        try { await fn(); }
        catch (e) { status(e.message, 'error'); }
        finally { busy = false; update(); }
    }
    function list() {
        const filtered = rows.filter(row => {
            if (el.filter.value === 'issues') return row.issue || row.unknown;
            if (el.filter.value === 'skipped') return row.issue;
            if (el.filter.value === 'edited') return row.corrected;
            return true;
        });
        const skipped = rows.filter(row => row.issue).length;
        el.summary.textContent = (rows.length - skipped) + ' usable · ' + skipped + ' skipped · ' +
            rows.filter(r => r.unknown).length + ' with unknown tags';
        el.list.replaceChildren();
        if (!filtered.length) el.list.textContent = rows.length ? 'No matching images.' : 'No images found.';
        const pages = Math.ceil(filtered.length / pageSize);
        el.pages.hidden = pages < 2;
        page = Math.max(0, Math.min(page, pages - 1));
        el.previous.disabled = page === 0;
        el.next.disabled = page >= pages - 1;
        el.page.textContent = (page + 1) + ' / ' + pages;
        const fragment = document.createDocumentFragment();
        for (const row of filtered.slice(page * pageSize, (page + 1) * pageSize)) {
            const item = document.createElement('button');
            item.dataset.image = row.image;
            item.title = row.image;
            item.textContent = row.image;
            item.setAttribute('aria-pressed', row.image === sample?.image);
            const info = document.createElement('small');
            info.textContent = (row.corrected ? 'Corrected · ' : '') +
                (row.issue || (row.unknown ? row.unknown + ' unknown' : 'Ready'));
            if (row.unknown || row.issue) info.className = 'wd-warning';
            item.append(info);
            fragment.append(item);
        }
        el.list.append(fragment);
    }
    function show(row) {
        sample = row;
        el.title.textContent = row?.image || 'Caption review';
        el.title.title = row?.image || '';
        el.placeholder.hidden = !!row?.preview;
        el.preview.hidden = !row?.preview;
        if (row?.preview) el.preview.src = 'data:image/jpeg;base64,' + row.preview;
        else el.preview.removeAttribute('src');
        el.placeholder.textContent = row ? 'Preview unavailable' : 'Select an image to preview it here.';
        el.caption.value = row?.caption || '';
        el.details.textContent = row ? [row.issue || (row.indices.length + ' matching tags'),
            row.unknown.length ? 'Ignored unknown tags — ' + row.unknown.join(', ') : ''].filter(Boolean).join(' · ')
            : 'Include every matching tag that applies.';
        el.details.classList.toggle('wd-warning', !!(row?.issue || row?.unknown.length));
        if (row) {
            const item = rows.find(r => r.image === row.image);
            Object.assign(item, { corrected: row.corrected, issue: row.issue, unknown: row.unknown.length });
            const y = el.list.scrollTop;
            list();
            el.list.scrollTop = y;
        }
    }
    const select = async image => show(await request('sample', { ...source(), image }));
    function reset() {
        rows = [];
        show(null);
        el.list.replaceChildren();
        el.filter.value = 'all';
        page = 0;
        el.summary.textContent = 'Check a dataset to review its captions.';
        if (available) status('Use at least two captioned images.');
        update();
    }
    async function save(caption) {
        const row = await request('correct', { ...source(), image: sample.image, caption, version: sample.version });
        show({ ...row, preview: sample.preview });
        status(caption === null ? 'Restored the original caption.' : 'Correction saved.', 'success');
    }
    function renderJob(state) {
        clearTimeout(timer);
        job = state;
        const p = job.progress;
        el.bar.hidden = !active();
        if (active()) {
            const counts = p && p.total > 1 ? ' · ' + p.current + ' / ' + p.total : '';
            const device = p?.provider ? ' · ' + p.provider.replace('ExecutionProvider', '') : '';
            const loss = p?.loss == null ? '' : ' · validation loss ' + p.loss.toFixed(5);
            status(job.name + ' · ' + (job.state === 'running' ? (p?.phase || 'Starting') + counts + device + loss : job.state));
            if (p?.total > 1) { el.bar.max = p.total; el.bar.value = p.current; }
            else el.bar.removeAttribute('value');
            if (modal.open) timer = setTimeout(poll, 750);
        } else if (job.state === 'complete') {
            const r = job.report;
            const score = ' · ' + r.tags + ' tags · best epoch ' + r.best_epoch + ' · validation loss ' +
                r.baseline.toFixed(5) + ' → ' + r.loss.toFixed(5);
            const message = job.registered ? 'Added ' + job.name + ' to Smart LM' :
                'Exported ' + job.name + '. Add the local folder in RvTools Manager.';
            const warning = r.loss >= r.baseline ? ' · No improvement on held-out images' : '';
            status(message + score + warning, warning || !job.registered ? 'warn' : 'success');
            if (job.registered) registered(job.id);
            if (![...el.model.options].some(o => o.value === 'LLM/' + job.name)) el.model.add(new Option('LLM/' + job.name, 'LLM/' + job.name));
        } else if (job.state === 'failed') status(job.error, 'error');
        else if (job.state === 'stopped') status('Training stopped. Unfinished files were removed.');
        update();
    }
    async function poll() {
        try {
            const result = await request('status');
            if (modal.open && active() && !busy) renderJob(result.job);
            else if (modal.open && active()) timer = setTimeout(poll, 750);
        } catch (e) {
            status('Waiting for the training process. ' + e.message, 'warn');
            if (modal.open && active()) timer = setTimeout(poll, 3000);
        }
    }

    el.scan.onclick = () => perform(async () => {
        reset();
        status('Checking images and captions…');
        rows = (await request('scan', source())).rows;
        list();
        if (rows.length) await select(rows[0].image);
        if (!available) status('Training requires the optional onnx package. Caption review is available.', 'warn');
        else if (rows.filter(r => !r.issue).length < 2) status('At least two usable images are required.', 'warn');
        else status('Unknown tags are ignored. Missing trained tags count as negative examples.');
    });
    for (const input of [el.folder, el.root, el.model]) input.oninput = reset;
    function turn(index) {
        page = index;
        list();
        el.list.scrollTop = 0;
    }
    el.filter.onchange = () => turn(0);
    el.previous.onclick = () => turn(page - 1);
    el.next.onclick = () => turn(page + 1);
    el.list.onclick = e => {
        const button = e.target.closest('button');
        if (button && !dirty()) perform(() => select(button.dataset.image));
    };
    el.caption.oninput = update;
    el.save.onclick = () => perform(() => save(el.caption.value));
    el.undo.onclick = () => {
        if (dirty()) { el.caption.value = sample.caption; update(); }
        else perform(() => save(null));
    };
    el.train.onclick = () => {
        for (const input of el.setup.querySelectorAll('input[type=number]')) {
            if (!input.value || !input.reportValidity()) { input.focus(); return; }
        }
        const options = Object.fromEntries(Object.keys(defaults).map(key =>
            [key, key === 'device' ? el.device.value : el[key].valueAsNumber]));
        options.validation /= 100;
        perform(async () => renderJob((await request('start', { ...source(), name: el.name.value.trim(), options })).job));
    };
    el.stop.onclick = () => perform(async () => renderJob((await request('stop', { id: job.id })).job));
    function close() {
        if (!dirty() || window.confirm('Discard the unsaved caption correction?')) modal.close();
    }
    el.close.onclick = close;
    modal.oncancel = e => { e.preventDefault(); close(); };
    modal.onclose = () => { clearTimeout(timer); modal.remove(); };
    modal.addEventListener('keydown', e => e.stopPropagation());
    document.body.append(modal);
    modal.showModal();
    perform(async () => {
        const data = await request('open');
        available = data.available;
        defaults = data.defaults;
        for (const [key, val] of Object.entries(defaults)) el[key].value = key === 'validation' ? val * 100 : val;
        for (const name of data.models) el.model.add(new Option(name, name));
        if (!data.models.length) status('Install a WD14 model with its tag CSV in the LLM folder.', 'warn');
        else if (!available) status('Training requires the optional onnx package. Caption review is available.', 'warn');
        else status('Choose your dataset. The base model stays unchanged.');
        if (data.job.state) renderJob(data.job);
    });
}

app.registerExtension({
    name: COMMAND,
    setup() { api.addEventListener('rvtools.wd14.registered', event => registered(event.detail?.id)); },
    commands: [{ id: COMMAND, label: 'WD14 Training', icon: 'pi pi-tags',
        tooltip: 'Review captions and fine-tune a local WD14 model', function: openTraining }],
    menuCommands: [{ path: ['RvTools'], commands: [COMMAND] }],
});
