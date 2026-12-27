import { app, api } from '../comfy/index.js';
import { captureScrollableWheelInVue, forwardCanvasNavigation } from '../widgets/widget-utils.js';
import {
    BACKUPS, downloadArchive, fingerprint, folderFiles, originalBytes, pickedFiles, stamp, updateFolder, workflowFilter,
} from './files.js';

const TYPE = 'Workflow Migrator [RvTools]';
const LIMIT = 16 * 1024 * 1024;
const ZIP_LIMIT = 512 * 1024 * 1024;
const encoder = new TextEncoder();
const decoder = new TextDecoder('utf-8', { fatal: true });

function element(tag, text, className) {
    const item = document.createElement(tag);
    if (text) item.textContent = text;
    if (className) item.className = className;
    return item;
}

async function convert(text, signal, scanOnly) {
    const response = await api.fetchApi('/rvtools/workflow/migrate', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, signal,
        body: JSON.stringify({ workflow_json: text, scan_only: scanOnly }),
    });
    if (!response.ok) {
        if (response.status === 400) throw Error('Invalid or unsupported workflow JSON.');
        throw Error('Conversion request failed (HTTP ' + response.status + ').');
    }
    const { workflow_json, changes, issues, requires_kjnodes } = await response.json();
    if (requires_kjnodes) {
        const types = globalThis.LiteGraph?.registered_node_types;
        if (!types?.SetNode || !types?.GetNode) issues.push('Install ComfyUI-KJNodes for SetNode and GetNode.');
        else changes.push('Set and Get use the installed ComfyUI-KJNodes.');
    }
    return { changes, issues, workflow_json };
}

async function inspectFile(row, matches, signal) {
    const file = row.handle ? await row.handle.getFile() : row.file;
    if (file.size > LIMIT) throw Error('File exceeds the 16 MiB limit.');
    const original = new Uint8Array(await file.arrayBuffer());
    const text = decoder.decode(original);
    if (!matches(text)) return false;
    const { changes, issues } = await convert(text, signal, true);
    if (!changes.length && !issues.length) return false;
    // Keep reports and file handles, never two complete copies per result.
    if (changes.length && row.handle) row.digest = await fingerprint(original);
    Object.assign(row, { changes, issues, size: file.size, selected: changes.length > 0 && !issues.length });
    return true;
}

function status(row) {
    if (row.updated) return 'Updated';
    if (row.failed) return 'Skipped';
    if (row.issues.length) return 'Review';
    return 'Ready';
}

function downloadBlob(blob, filename) {
    const link = element('a');
    link.href = URL.createObjectURL(blob);
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
}

function attach(node) {
    if (node.widgets?.some(w => w.name === '_rvtools_migration')) return;
    if (!document.querySelector('link[data-rvtools-migration]')) {
        const style = element('link');
        style.rel = 'stylesheet';
        style.dataset.rvtoolsMigration = '';
        style.href = new URL('./workflow-migrator.css', import.meta.url).href;
        document.head.append(style);
    }
    const root = element('div', null, 'rv-migration');
    root.setAttribute('aria-label', 'Workflow migration');
    root.onpointerdown = root.onkeydown = event => event.stopPropagation();
    const controls = element('div', null, 'rv-mig-bar');
    const actions = element('div', null, 'rv-mig-bar');
    const results = element('div', null, 'rv-mig-results');
    const list = element('div', null, 'rv-mig-list');
    const details = element('div', null, 'rv-mig-details');
    const summary = element('strong', 'Select workflow JSON files to begin');
    const notice = element('div', '', 'rv-mig-notice');
    notice.setAttribute('role', 'status');
    list.tabIndex = details.tabIndex = 0;
    results.append(list, details);
    const heading = element('div', null, 'rv-mig-bar');
    heading.append(summary, element('span', 'Check model, task and widget settings before running.'));
    let rows = [], directory = null, busy = false, focus = null, scanned = 0;
    const controller = new AbortController();
    const { signal } = controller;

    function button(parent, text, title, action) {
        const item = element('button', text);
        item.type = 'button';
        item.title = title;
        item.onclick = action;
        parent.append(item);
        return item;
    }

    function chooseInput(folder) {
        const input = element('input');
        input.type = 'file';
        input.accept = '.json';
        input.multiple = true;
        input.hidden = true;
        if (folder) input.webkitdirectory = true;
        input.onchange = () => {
            try {
                const files = pickedFiles(input.files);
                scan(files, null);
            } catch (error) {
                notice.textContent = error.message;
            } finally {
                input.value = '';
            }
        };
        root.append(input);
        return input;
    }

    const fileInput = chooseInput(false);
    const directoryInput = chooseInput(true);
    const choose = button(controls, 'Choose files', 'Review one or more JSON files and download a ZIP.', () => fileInput.click());
    const folder = button(controls, 'Choose folder', 'Scan subfolders, skipping RvTools Backups. No files change during scanning.', async () => {
        if (!window.showDirectoryPicker) return directoryInput.click();
        try {
            const handle = await window.showDirectoryPicker({ mode: 'read' });
            await scan(folderFiles(handle, signal), handle);
        } catch (error) {
            if (error.name !== 'AbortError') notice.textContent = error.message;
        }
    });
    const select = button(heading, 'Select ready', 'Select only files with no manual steps.', () => {
        for (const row of rows) row.selected = status(row) === 'Ready';
        notice.textContent = hint();
        render();
    });
    const clear = button(heading, 'Clear selection', 'Deselect all files.', () => {
        for (const row of rows) row.selected = false;
        notice.textContent = hint();
        render();
    });
    const count = element('span', '0 selected');
    actions.append(count);
    const report = button(actions, 'Save report', 'Download changes and manual steps for listed files.', () => {
        const lines = rows.flatMap(row => [
            '[' + status(row) + '] ' + row.path, ...row.issues, ...row.changes, '',
        ]);
        downloadBlob(new Blob([lines.join('\n')], { type: 'text/plain;charset=utf-8' }), 'RvTools-report-' + stamp() + '.txt');
    });
    async function prepare(row, original) {
        const { changes, issues, workflow_json } = await convert(decoder.decode(original), signal, false);
        if (JSON.stringify([changes, issues]) !== JSON.stringify([row.changes, row.issues])) {
            throw Error('The proposed changes differ from the review. Scan again.');
        }
        return encoder.encode(workflow_json);
    }

    const download = button(actions, 'Download ZIP', 'Save the selected copies, their originals and a report. Review files may still need manual work.', async () => {
        const timestamp = stamp();
        busy = true;
        buttons();
        try {
            const batch = [];
            let size = 0;
            for (const row of selected()) {
                notice.textContent = 'Preparing ZIP · ' + row.path;
                const original = await originalBytes(row);
                const converted = await prepare(row, original);
                size += original.length + converted.length;
                if (size > ZIP_LIMIT) throw Error('ZIP exceeds 512 MiB. Select fewer files.');
                batch.push({ ...row, original, converted });
            }
            const blob = downloadArchive(batch, timestamp);
            downloadBlob(blob, 'RvTools-' + timestamp + '.zip');
            notice.textContent = 'ZIP prepared. The originals are in ' + BACKUPS + '/' + timestamp + '.';
        } catch (error) {
            notice.textContent = error.message;
        } finally {
            busy = false;
            buttons();
        }
    });
    const save = button(actions, 'Back up & update', 'Update only ready files in the chosen folder after verifying all backups.', update);
    save.className = 'rv-mig-primary';
    const help = element('div', 'Choose files for a ZIP or a folder to update in place. JSON is processed in memory on your ComfyUI host. No queue needed.', 'rv-mig-help');
    if (!window.showDirectoryPicker) help.textContent = 'Choose files or a folder for a ZIP. JSON is processed in memory on your ComfyUI host. No queue needed.';
    root.append(help, controls, heading, results, notice, actions);
    const selected = () => rows.filter(row => row.selected);

    function buttons() {
        const selection = selected();
        count.textContent = selection.length + ' selected';
        choose.disabled = folder.disabled = busy;
        report.disabled = busy || !rows.length;
        select.disabled = busy || !rows.some(row => status(row) === 'Ready');
        clear.disabled = download.disabled = busy || !selection.length;
        save.disabled = download.disabled || !directory || selection.some(row => status(row) !== 'Ready');
        save.hidden = !window.showDirectoryPicker;
        list.inert = busy;
    }

    function inspect(row) {
        focus = row;
        details.replaceChildren(element('strong', row.path));
        for (const [title, lines] of [['Manual steps', row.issues], ['Changes', row.changes]]) {
            if (!lines.length) continue;
            details.append(element('h4', title + ' · ' + lines.length));
            for (const line of lines) details.append(element('div', line));
        }
        details.scrollTop = 0;
        for (const item of list.children) item.classList.toggle('is-current', rows[Number(item.dataset.index)] === row);
    }

    function render() {
        const top = list.scrollTop;
        list.replaceChildren();
        if (!rows.length) {
            summary.textContent = scanned ? 'No workflows to migrate' : 'Select workflow JSON files to begin';
            list.append(element('strong', 'Workflow files'), element('p', 'Scan a single file or a whole folder, including its subfolders.'));
            details.replaceChildren(element('strong', 'Review before updating'),
                element('p', 'Ready files are selected automatically. Files with manual steps can be included in the ZIP only.'),
                element('p', 'Originals keep their folder structure inside RvTools Backups, grouped by date and time.'));
        } else {
            const totals = {};
            rows.forEach((row, i) => {
                const state = status(row);
                totals[state] = (totals[state] || 0) + 1;
                const line = element('div', null, 'rv-mig-file');
                line.dataset.index = i;
                line.dataset.state = state;
                const check = element('input');
                check.type = 'checkbox';
                check.checked = row.selected;
                check.disabled = !row.changes.length || row.updated;
                check.setAttribute('aria-label', 'Select ' + row.path);
                check.onchange = () => {
                    row.selected = check.checked;
                    inspect(row);
                    buttons();
                    notice.textContent = selected().some(r => r.issues.length)
                        ? 'Manual steps remain. Download these files as copies in the ZIP.' : hint();
                };
                line.append(check);
                button(line, row.path, row.path, () => inspect(row));
                line.append(element('span', state));
                list.append(line);
            });
            summary.textContent = Object.entries(totals).map(([k, v]) => v + ' ' + k.toLowerCase()).join(' · ');
            inspect(focus || rows[0]);
        }
        list.scrollTop = top;
        buttons();
    }

    function hint() {
        const prefix = scanned ? scanned + ' scanned · ' + (scanned - rows.length) + ' hidden. ' : '';
        return prefix + (directory ? 'Backups go in ' + directory.name + '/' + BACKUPS + '/.'
            : 'The ZIP includes a report and a separate folder for backups.');
    }

    async function scan(files, handle) {
        busy = true;
        rows = [];
        scanned = 0;
        focus = null;
        directory = handle;
        render();
        try {
            const sources = await api.fetchApi('/rvtools/workflow/migration-sources', { signal });
            if (!sources.ok) throw Error('Could not load migration rules. Restart ComfyUI and refresh the browser.');
            const matches = workflowFilter(await sources.json());
            for await (const row of files) {
                signal.throwIfAborted();
                notice.textContent = 'Scanning ' + (++scanned) + ' · ' + rows.length + ' listed · ' + row.path;
                try {
                    if (!await inspectFile(row, matches, signal)) continue;
                } catch (error) {
                    signal.throwIfAborted();
                    Object.assign(row, { failed: true, changes: [], issues: [error.message] });
                }
                rows.push(row);
            }
            notice.textContent = scanned ? hint() : 'No JSON workflows found.';
        } catch (error) {
            notice.textContent = 'Scan interrupted. ' + error.message;
        } finally {
            busy = false;
            if (!signal.aborted) render();
        }
    }

    async function update() {
        const batch = selected();
        const timestamp = stamp();
        const location = directory.name + '/' + BACKUPS + '/' + timestamp;
        if (!window.confirm('Update ' + batch.length + ' selected workflows in ' + directory.name +
            '?\n\nAll originals will be backed up and verified first in\n' + location)) return;
        busy = true;
        buttons();
        let current;
        try {
            if (await directory.requestPermission({ mode: 'readwrite' }) !== 'granted') throw Error('Write permission denied. Download a ZIP instead.');
            await updateFolder(directory, batch, timestamp, signal, (phase, row) => {
                current = row.path;
                notice.textContent = phase + ' · ' + current;
            }, prepare);
            notice.textContent = 'Updated ' + batch.length + '. Originals saved in ' + location;
        } catch (error) {
            notice.textContent = 'Stopped after ' + batch.filter(r => r.updated).length + ' updates. ' +
                (current ? current + ' · ' : '') + error.message + ' Backup location is ' + location;
        } finally {
            busy = false;
            if (!signal.aborted) render();
        }
    }

    notice.textContent = hint();
    render();
    const widget = node.addDOMWidget('_rvtools_migration', 'custom', root, {
        getValue: () => '', setValue: () => {}, getMinHeight: () => 370, hideOnZoom: false, serialize: false, margin: 5,
    });
    widget.serialize = false;
    widget.computeLayoutSize = () => ({ minWidth: 620, minHeight: 370 });
    node.setSize([Math.max(800, node.size[0]), Math.max(510, node.size[1])]);
    const dispose = [forwardCanvasNavigation(root)];
    for (const pane of [list, details]) {
        dispose.push(captureScrollableWheelInVue(pane));
        pane.onwheel = e => {
            if (!(e.buttons & 4) && (e.deltaY < 0 ? pane.scrollTop > 0 : pane.scrollTop + pane.clientHeight < pane.scrollHeight - 1)) e.stopPropagation();
        };
    }
    const remove = widget.onRemove?.bind(widget);
    widget.onRemove = () => {
        controller.abort();
        for (const fn of dispose) fn();
        remove?.();
    };
}

app.registerExtension({
    name: 'RvTools.WorkflowMigrator',
    nodeCreated(node) {
        if (node.comfyClass === TYPE || node.type === TYPE) attach(node);
    },
});
