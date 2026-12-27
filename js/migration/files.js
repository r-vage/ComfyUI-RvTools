/** Browser-selected files only. No path is sent to ComfyUI. */

export const BACKUPS = 'RvTools Backups';
export const stamp = () => new Date().toISOString().replaceAll(':', '-').replace('.', '-');
const encoder = new TextEncoder();
const jsonName = name => /\.json$/i.test(name);
const backupName = name => name.toLowerCase() === BACKUPS.toLowerCase();

// Read identifiers only. Never stringify this parsed copy, since JS numbers
// cannot preserve every integer seed from a saved graph.
export function workflowFilter({ suffixes, exact, current, markers = {}, support = {} }) {
    const standalone = new Set(exact), skip = new Set(current);
    const match = id => typeof id === 'string' && !skip.has(id) &&
        (standalone.has(id) || suffixes.some(suffix => id.endsWith(suffix)));
    function rvaged(nodes) {
        const matches = new Set();
        for (const node of nodes) {
            const name = node?.type;
            const signature = markers[name] || support[name];
            if (!Array.isArray(signature) || node?.properties?.cnr_id || node?.properties?.aux_id) continue;
            if (node.outputs?.length === signature.length && signature.every((key, i) => node.outputs[i]?.name === key)) matches.add(name);
        }
        return matches.size > 1 && [...matches].some(name => Object.hasOwn(markers, name));
    }
    const graph = data => Array.isArray(data?.nodes) && (
        data.nodes.some(node => match(node?.type)) || rvaged(data.nodes) ||
        (Array.isArray(data.definitions?.subgraphs) && data.definitions.subgraphs.some(graph)) ||
        Object.values(data.extra?.groupNodes || {}).some(graph)
    );
    const prompt = data => data && typeof data === 'object' &&
        Object.values(data).some(node => match(node?.class_type) && node.inputs);
    return text => {
        let data;
        try { data = JSON.parse(text); } catch { throw Error('Invalid JSON file.'); }
        return graph(data) || graph(data?.workflow) || graph(data?.extra_data?.extra_pnginfo?.workflow) ||
            prompt(data?.prompt) || prompt(data);
    };
}

export async function fingerprint(bytes) {
    return new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
}

export async function originalBytes(row) {
    const file = row.handle ? await row.handle.getFile() : row.file;
    if (file.size !== row.size) throw Error('File changed since the scan. Scan again.');
    const bytes = new Uint8Array(await file.arrayBuffer());
    if (row.digest) {
        const digest = await fingerprint(bytes);
        if (!digest.every((value, i) => value === row.digest[i])) throw Error('File changed since the scan. Scan again.');
    }
    return bytes;
}

function safePath(parts) {
    if (parts.some(s => !s || /^\.+$/.test(s) || /[\\/:*?"<>|\x00-\x1f]/.test(s) || /[ .]$/.test(s))) {
        throw Error('Unsupported file or folder name. Rename it before migration.');
    }
    return parts.join('/');
}

export function pickedFiles(files) {
    const rows = [];
    for (const file of files) {
        const parts = (file.webkitRelativePath || file.name).split('/');
        if (jsonName(file.name) && !parts.slice(0, -1).some(backupName)) rows.push({ path: safePath(parts), file });
    }
    return rows;
}

export async function* folderFiles(directory, signal, prefix = []) {
    if (backupName(directory.name)) return;
    for await (const handle of directory.values()) {
        signal.throwIfAborted();
        const parts = [...prefix, handle.name];
        if (handle.kind === 'directory') {
            yield* folderFiles(handle, signal, parts);
        } else if (jsonName(handle.name)) {
            yield { path: safePath(parts), handle };
        }
    }
}

async function write(handle, bytes) {
    const stream = await handle.createWritable();
    try {
        await stream.write(bytes);
        await stream.close();
    } catch (error) {
        await stream.abort().catch(() => {});
        throw error;
    }
}

async function sameBytes(handle, expected) {
    const file = await handle.getFile();
    if (file.size !== expected.length) return false;
    const bytes = new Uint8Array(await file.arrayBuffer());
    return bytes.every((value, i) => value === expected[i]);
}

async function freshDirectory(directory, name) {
    try {
        await directory.getDirectoryHandle(name);
    } catch (error) {
        if (error.name !== 'NotFoundError') throw error;
        return directory.getDirectoryHandle(name, { create: true });
    }
    throw Error('Backup folder already exists. Try again.');
}

export async function updateFolder(root, rows, timestamp, signal, progress, prepare) {
    if (!rows.length || rows.some(row => !row.handle || !row.changes.length || row.issues.length || row.updated)) {
        throw Error('Select only ready workflows from this folder.');
    }
    const backups = await root.getDirectoryHandle(BACKUPS, { create: true });
    const batch = await freshDirectory(backups, timestamp);
    // Verify every backup before opening any original for writing.
    for (const row of rows) {
        signal.throwIfAborted();
        progress('Backing up', row);
        const parts = row.path.split('/');
        safePath(parts);
        const name = parts.pop();
        let directory = batch;
        for (const part of parts) directory = await directory.getDirectoryHandle(part, { create: true });
        const original = await originalBytes(row);
        const backup = await directory.getFileHandle(name, { create: true });
        await write(backup, original);
        if (!(await sameBytes(backup, original))) throw Error('Backup verification failed.');
    }
    for (const row of rows) {
        signal.throwIfAborted();
        progress('Updating', row);
        const original = await originalBytes(row);
        const converted = await prepare(row, original);
        if (!(await sameBytes(row.handle, original))) throw Error('File changed after backup. Scan again.');
        signal.throwIfAborted();
        await write(row.handle, converted);
        if (!(await sameBytes(row.handle, converted))) throw Error('Update verification failed. Check the backup.');
        row.updated = true;
        row.selected = false;
    }
}

// Store uncompressed UTF-8 entries. Avoid a dependency or a second transfer
// of the original documents just to build a download.
const crcTable = Uint32Array.from({ length: 256 }, (_, value) => {
    for (let i = 0; i < 8; i++) value = (value >>> 1) ^ ((value & 1) ? 0xedb88320 : 0);
    return value;
});
function crc32(bytes) {
    let value = -1;
    for (const byte of bytes) value = (value >>> 8) ^ crcTable[(value ^ byte) & 255];
    return ~value;
}

function zip(entries) {
    const files = [], index = [];
    const names = new Set();
    let offset = 0, indexSize = 0;
    for (const [path, bytes] of entries) {
        const key = path.normalize().toLowerCase();
        if (names.has(key)) throw Error('Duplicate file names. Choose a folder to preserve paths.');
        names.add(key);
        const name = encoder.encode(safePath(path.split('/')));
        if (name.length > 65535 || offset + bytes.length > 0xffffffff || names.size >= 65535) {
            throw Error('Archive too large. Choose fewer files.');
        }
        const entry = new DataView(new ArrayBuffer(46));
        entry.setUint32(0, 0x02014b50, true);
        entry.setUint16(4, 20, true);
        entry.setUint16(6, 20, true);
        entry.setUint16(8, 0x800, true);
        entry.setUint16(14, 33, true);
        entry.setUint32(16, crc32(bytes), true);
        entry.setUint32(20, bytes.length, true);
        entry.setUint32(24, bytes.length, true);
        entry.setUint16(28, name.length, true);
        entry.setUint32(42, offset, true);
        index.push(entry, name);
        indexSize += 46 + name.length;
        // The local header omits the central directory's two-byte creator version.
        const header = new DataView(entry.buffer.slice(2, 32));
        header.setUint32(0, 0x04034b50, true);
        files.push(header, name, bytes);
        offset += 30 + name.length + bytes.length;
    }
    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true);
    end.setUint16(8, names.size, true);
    end.setUint16(10, names.size, true);
    end.setUint32(12, indexSize, true);
    end.setUint32(16, offset, true);
    return new Blob([...files, ...index, end], { type: 'application/zip' });
}

export function downloadArchive(rows, timestamp) {
    const entries = [], report = [];
    for (const row of rows) {
        entries.push([row.path, row.converted], [[BACKUPS, timestamp, row.path].join('/'), row.original]);
        report.push(row.path, ...row.changes, ...row.issues, '');
    }
    entries.push(['Migration report.txt', encoder.encode(report.join('\n'))]);
    return zip(entries);
}
