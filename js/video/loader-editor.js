/** Shared workspace for the two ordered media loaders. All views use one live configuration. */
import { button, element as el } from '../panels/panel-controls.js';
import { markRvToolsContextMenuOwner } from '../canvas/context-menu-ownership.js';
import { onVueModeChange } from '../widgets/widget-utils.js';

export function loaderStyle() {
    if (document.getElementById('rvtools-loader-editor')) return;
    const link = el('link');
    link.id = 'rvtools-loader-editor';
    link.rel = 'stylesheet';
    link.href = new URL('./loader-editor.css', import.meta.url).href;
    document.head.append(link);
}

export function block(cls, ...children) {
    const node = el('div', cls);
    node.append(...children.filter(Boolean));
    return node;
}

export const note = text => el('p', 'hint', text);
export const numberLabel = index => String(index + 1).padStart(2, '0');
export const title = value => value.charAt(0).toUpperCase() + value.slice(1).replaceAll('_', ' ');
export function group(name, ...children) {
    const box = block('group', el('h3', '', name), ...children);
    box.setAttribute('role', 'group');
    box.setAttribute('aria-label', name);
    return box;
}

export function toggle(label, selected, action, enabled = true) {
    const b = button(label, label, action);
    b.setAttribute('aria-pressed', String(selected));
    b.disabled = !enabled;
    return b;
}

export function choices(options, value, change) {
    return block('switch', ...Object.entries(options).map(([key, text]) => toggle(text, key === value, () => change(key))));
}

function field(label, input) {
    const node = el('label', 'row');
    input.setAttribute('aria-label', label);
    node.append(el('span', '', label), input);
    return node;
}

export function numeric(label, value, onValue, max, step = 1, min = 0, disabled = false) {
    const input = el('input');
    Object.assign(input, { type: 'number', min, max, step, disabled, value });
    input.oninput = () => {
        if (input.value !== '' && input.checkValidity() && Number.isFinite(input.valueAsNumber)) {
            value = input.valueAsNumber;
            onValue(value, input);
        }
    };
    input.onchange = () => { input.value = value; };
    return field(label, input);
}

export function selectField(label, options, value, change, disabled = false, tips = {}) {
    const select = el('select');
    for (const [key, name] of Object.entries(options)) {
        const option = new Option(name, key);
        option.title = tips[key] ?? '';
        select.add(option);
    }
    select.disabled = disabled;
    select.value = value;
    select.title = tips[value] ?? label;
    select.onchange = () => change(select.value);
    return field(label, select);
}

export function transition(row, modes, tips, update, inherited, disabled = false) {
    const mode = row.blend_mode ?? 'inherit';
    const options = Object.fromEntries(modes.map(name => [name, title(name)]));
    if (inherited) options.inherit = inherited;
    return [
        selectField(inherited ? 'Blend to next' : 'Default blend', options, mode,
            blend_mode => update({ blend_mode }), disabled, tips),
        numeric('Blend seconds', row.blend_duration ?? 1, (blend_duration, input) => update({ blend_duration }, input),
            60, 0.1, 0, disabled || ['cut', 'inherit'].includes(mode)),
    ];
}

function moveShell(parent, shell) {
    if (parent.moveBefore && shell.isConnected && parent.isConnected) parent.moveBefore(shell, null);
    else parent.append(shell);
}

const icons = {
    left: 'M15 5l-7 7 7 7', right: 'M9 5l7 7-7 7', undo: 'M9 5l-6 6 6 6M3 11h11q7 0 7 8',
    redo: 'M15 5l6 6-6 6M21 11H10q-7 0-7 8', copy: 'M9 9h12v12H9zM5 15H3V3h12v2',
    bin: 'M4 6h16M9 6V3h6v3m-9 1 1 14h10l1-14m-8 3v7m4-7v7',
    play: 'M7 4v16l13-8Z', pause: 'M8 5v14m8-14v14', back: 'M5 5v14M19 5v14L8 12Z', forward: 'M19 5v14M5 5v14l11-7Z',
};

export function icon(name) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    const path = document.createElementNS(svg.namespaceURI, 'path');
    path.setAttribute('d', icons[name]);
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    svg.append(path);
    return svg;
}

export function iconButton(key, label, action, text = false) {
    const b = button('', label, action);
    b.append(icon(key));
    if (text) b.append(el('span', 'wide', label));
    return b;
}

export class LoaderEditor {
    constructor(controller, video, actions) {
        this.controller = controller;
        this.actions = actions;
        this.video = video;
        this.root = controller.root;
        this.root.classList.add('rv-media-loader');
        this.type = video ? 'video' : 'image';
        this.title = video ? 'Load Video' : 'Load Image Timeline';
        this.tab = 0;
        this.scroll = [];
        this.cards = new Map();
        this.past = [];
        this.future = [];
        this.resolution = el('span', 'ml-resolution medium');
        this.undo = iconButton('undo', 'Undo', () => this.travel(this.past, this.future), true);
        this.redo = iconButton('redo', 'Redo', () => this.travel(this.future, this.past), true);
        this.expand = button('⤢  Expand', 'Expand editor', () => this.dialog ? this.collapse() : this.open());
        const help = button('?', 'Loader help', () => this.help());
        help.className = this.undo.className = this.redo.className = 'quiet';
        const header = el('header');
        header.append(el('span', 'mark', video ? 'LV' : 'IT'), el('h1', '', this.title),
            el('span', 'divider wide'), this.resolution, el('span', 'grow'), this.undo, this.redo, help, this.expand);
        this.tabs = el('nav', 'ml-tabs');
        const labels = video ? ['Clip', 'Blend', 'Output', 'Metadata'] : ['Image', 'Blend', 'Canvas', 'Metadata'];
        labels.forEach((text, i) => this.tabs.append(button(text, text, () => this.show(i))));
        this.form = block('ml-form');
        const aside = el('aside');
        aside.append(this.tabs, this.form);
        this.name = el('strong');
        this.signal = el('span', 'ml-signal');
        this.views = block('switch ml-views');
        this.screen = block('ml-screen');
        this.empty = button('Choose media…', 'Choose media', () => actions.choose());
        this.empty.className = 'ml-empty';
        this.screen.append(this.empty);
        this.under = block('under');
        this.viewer = block('viewer', block('viewerbar', this.name, this.signal, el('span', 'grow'), this.views), this.screen, this.under);
        this.strip = block('ml-strip');
        this.strip.tabIndex = 0;
        this.strip.setAttribute('aria-label', 'Ordered ' + this.type + ' slots');
        this.summary = el('span', 'ml-summary');
        this.fold = button('⌄', 'Toggle filmstrip', () => {
            this.strip.hidden = !this.strip.hidden;
            this.fold.textContent = this.strip.hidden ? '⌃' : '⌄';
            this.fold.setAttribute('aria-expanded', String(!this.strip.hidden));
            if (!this.strip.hidden) this.reveal();
        });
        this.fold.className = 'quiet';
        this.fold.setAttribute('aria-expanded', 'true');
        this.earlier = iconButton('left', 'Move earlier', () => this.move(-1));
        this.later = iconButton('right', 'Move later', () => this.move(1));
        this.duplicate = video && iconButton('copy', 'Duplicate clip', () => actions.duplicate());
        this.remove = iconButton('bin', 'Remove ' + this.type, () => actions.remove());
        const moves = block('moves', this.earlier, this.later, this.duplicate, this.remove);
        const toolbar = block('striphead', this.fold, el('strong', '', video ? 'Playlist' : 'Images'),
            this.summary, el('span', 'grow'), moves);
        this.add = button(video ? '＋ Video' : '＋ Image', 'Add ' + this.type + ' slot', () => actions.add());
        this.replace = button('Replace', 'Replace ' + this.type, () => actions.choose());
        this.status = el('span', 'ml-message');
        this.status.setAttribute('role', 'status');
        this.footer = el('footer');
        this.footer.append(this.add, this.replace, this.status, el('span', 'grow'));
        this.shell = block('ml-shell ml-' + this.type, header, block('work', aside, this.viewer),
            block('sequence', toolbar, this.strip), this.footer);
        this.shell.tabIndex = -1;
        markRvToolsContextMenuOwner(this.shell);
        this.shell.onkeydown = event => {
            if (event.target.closest('input,textarea,select,[contenteditable=true]') || event.metaKey || event.ctrlKey) return;
            if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) {
                const delta = ['ArrowLeft', 'ArrowUp'].includes(event.key) ? -1 : 1;
                if (event.altKey) this.move(delta);
                else this.step(delta);
                event.preventDefault();
            } else if (video && event.key === ' ' && !event.target.closest('button')) {
                event.preventDefault();
                actions.play();
            }
        };
        this.unsubscribe = onVueModeChange(() => this.close());
    }

    mount() {
        if (!this.dialog && this.shell.parentElement !== this.root) this.root.replaceChildren(this.shell);
    }

    show(index) {
        this.scroll[this.tab] = this.form.scrollTop;
        this.tab = index;
        this.actions.render();
        this.form.scrollTop = this.scroll[index] ?? 0;
    }

    settings(...groups) {
        const top = this.form.scrollTop;
        this.form.replaceChildren(...groups.filter(Boolean));
        this.form.scrollTop = top;
        this.controller.measure();
    }

    snapshot() {
        return { config: this.controller.value(), active: this.active?.id };
    }

    remember(input) {
        // A continuous numeric edit or slider drag should undo in one step.
        if (input && input === this.editing) return;
        this.editing = input;
        if (input) input.addEventListener('change', () => { this.editing = null; }, { once: true });
        this.past.push(this.snapshot());
        if (this.past.length > 50) this.past.shift();
        this.future.length = 0;
    }

    travel(from, to) {
        if (!from.length) return;
        this.editing = null;
        to.push(this.snapshot());
        const { config, active } = from.pop();
        this.actions.restore(JSON.parse(config), active);
    }

    move(delta) {
        const dest = this.rows[this.index + delta];
        if (this.active && dest) this.actions.reorder(this.active.id, dest.id);
    }

    step(delta) {
        const dest = this.rows[this.index + delta];
        if (dest) this.actions.select(dest.id);
    }

    reveal() {
        const card = this.cards.get(this.active?.id)?.node;
        if (!card || this.strip.hidden) return;
        if (card.offsetLeft < this.strip.scrollLeft) this.strip.scrollLeft = card.offsetLeft;
        else if (card.offsetLeft + card.offsetWidth > this.strip.scrollLeft + this.strip.clientWidth)
            this.strip.scrollLeft = card.offsetLeft + card.offsetWidth - this.strip.clientWidth;
    }

    card(id) {
        const node = block('slot');
        const pick = button('', '', () => this.actions.select(id));
        pick.className = 'pick';
        pick.draggable = true;
        const thumb = el('img', 'scene');
        thumb.loading = 'lazy';
        thumb.draggable = false;
        thumb.alt = '';
        thumb.onload = () => node.classList.toggle('tall', thumb.naturalWidth <= thumb.naturalHeight);
        const num = el('span', 'num'), data = el('span', 'dataflag', 'Data');
        const caption = el('span'), detail = el('em');
        pick.append(thumb, num, data, block('desc', caption, detail));
        const include = button('', '', () => this.actions.include(id));
        include.className = 'use';
        node.append(pick, include);
        pick.ondragstart = event => {
            this.drag = id;
            event.dataTransfer.setData('text/rvtools-slot', id);
            event.stopPropagation();
        };
        pick.ondragend = () => { this.drag = null; node.classList.remove('over'); };
        node.ondragover = event => {
            if (!this.drag || !event.dataTransfer.types.includes('text/rvtools-slot')) return;
            event.stopPropagation(); event.preventDefault(); node.classList.add('over');
        };
        node.ondragleave = () => node.classList.remove('over');
        node.ondrop = event => {
            node.classList.remove('over');
            if (!this.drag || event.dataTransfer.getData('text/rvtools-slot') !== this.drag) return;
            event.stopPropagation(); event.preventDefault();
            if (this.drag !== id) this.actions.reorder(this.drag, id);
            this.drag = null;
        };
        return { node, pick, thumb, num, data, caption, detail, include };
    }

    sync(rows, active, summary, detail) {
        this.mount();
        const previous = this.active?.id, oldIndex = this.index;
        this.rows = rows;
        this.active = active;
        this.index = rows.indexOf(active);
        this.summary.textContent = summary;
        this.summary.title = summary;
        this.undo.disabled = !this.past.length;
        this.redo.disabled = !this.future.length;
        this.add.disabled = rows.length >= 128;
        this.earlier.disabled = this.index <= 0;
        this.later.disabled = !active || this.index >= rows.length - 1;
        this.replace.disabled = this.remove.disabled = !active;
        if (this.duplicate) this.duplicate.disabled = !active || this.add.disabled;
        [...this.tabs.children].forEach((b, i) => b.setAttribute('aria-pressed', String(i === this.tab)));
        const ids = new Set(rows.map(row => row.id));
        for (const [id, card] of this.cards) if (!ids.has(id)) {
            card.node.remove();
            this.cards.delete(id);
        }
        rows.forEach((row, i) => {
            if (!this.cards.has(row.id)) this.cards.set(row.id, this.card(row.id));
            const card = this.cards.get(row.id);
            if (this.strip.children[i] !== card.node) this.strip.insertBefore(card.node, this.strip.children[i] ?? null);
            const caption = row.file?.filename.split('/').pop() || 'Empty slot', num = numberLabel(i);
            const url = row.file && this.actions.thumbnail(row.file);
            if (url !== card.url) {
                card.url = url;
                card.node.classList.remove('tall');
                if (url) card.thumb.src = url;
                else card.thumb.removeAttribute('src');
                card.thumb.hidden = !url;
            }
            card.pick.setAttribute('aria-label', 'Edit ' + num + ' ' + caption);
            card.pick.setAttribute('aria-current', String(row === active));
            card.node.classList.toggle('selected', row === active);
            card.node.classList.toggle('off', !row.enabled);
            card.data.hidden = !row.use_metadata;
            card.num.textContent = num;
            card.caption.textContent = caption;
            card.detail.textContent = detail(row);
            card.pick.title = (row.file?.filename ?? caption) + ' · ' + card.detail.textContent;
            card.include.textContent = row.enabled ? '✓' : '–';
            card.include.title = 'Include in output';
            card.include.setAttribute('aria-label', 'Include ' + num);
            card.include.setAttribute('aria-pressed', String(row.enabled));
        });
        if (previous !== active?.id || oldIndex !== this.index) {
            if (previous !== active?.id) this.form.scrollTop = 0;
            this.reveal();
        }
    }

    blend(row, modes, update, video = false) {
        const next = this.rows.slice(this.index + 1).find(r => r.enabled && r.file && r.role !== 'overlay');
        const preview = r => {
            const image = el('img');
            image.src = this.actions.thumbnail(r.file);
            image.alt = r.file.filename;
            return block('', image, el('span', '', numberLabel(this.rows.indexOf(r)) + ' · ' + r.file.filename));
        };
        const target = next && row.enabled;
        return group('Blend to next', target ? block('route', preview(row), icon('right'), preview(next))
            : note(row.enabled ? 'Last included slot. Its blend is saved for reordering.' : 'Include the slot to apply its blend.'),
        ...transition(row, modes, this.controller.spec.blend_tooltips, update,
            video ? 'Use global blend' : 'Use timeline setting', !target),
        note(video ? 'Skips overlays and excluded clips.' : 'Image Timeline Video applies the blend. The images output contains framed stills.'));
    }

    open() {
        this.actions.close();
        const dialog = this.dialog = el('dialog', 'ml-expanded');
        dialog.setAttribute('aria-label', 'Expanded ' + this.title);
        this.inline = { tab: this.tab, id: this.active?.id, top: this.form.scrollTop, left: this.strip.scrollLeft };
        dialog.onclose = () => { if (this.dialog === dialog) this.collapse(); };
        dialog.onwheel = e => e.stopPropagation();
        dialog.onclick = e => { if (e.target === dialog) this.collapse(); };
        this.root.append(dialog);
        moveShell(dialog, this.shell);
        this.expand.textContent = '×  Return';
        this.expand.setAttribute('aria-label', 'Close editor');
        dialog.showModal();
        this.shell.focus({ preventScroll: true });
    }

    collapse() {
        if (!this.dialog) return;
        this.actions.close();
        const dialog = this.dialog;
        this.dialog = null;
        moveShell(this.root, this.shell);
        dialog.close();
        dialog.remove();
        this.expand.textContent = '⤢  Expand';
        this.expand.setAttribute('aria-label', 'Expand editor');
        if (this.inline.tab === this.tab && this.inline.id === this.active?.id) {
            this.form.scrollTop = this.inline.top;
            this.strip.scrollLeft = this.inline.left;
        } else this.reveal();
    }

    overlay(label, ...content) {
        const dialog = el('dialog', 'ml-overlay');
        const close = button('×', 'Close', () => dialog.close());
        dialog.setAttribute('aria-label', label);
        dialog.append(block('line', el('h3', '', label), el('span', 'grow'), close), ...content);
        dialog.onclose = () => dialog.remove();
        dialog.onwheel = e => e.stopPropagation();
        this.shell.append(dialog);
        dialog.showModal();
        return dialog;
    }

    help() {
        this.overlay(this.title, note('Drag thumbnails to reorder. Arrow keys browse. Alt + arrows moves a slot. Green checks include sources and blue marks the current edit.'),
            note(this.video ? 'Space plays the current video. Set start here applies the source position. Preview trim checks exact frame timing with its overlays. Build joined preview checks the entire playlist.'
                : 'Drag the crop guide or choose an anchor. Output shows the fitted image. Review output shows all included images. Resolve inputs runs the loader and required upstream nodes.'),
            note('Choose one included source in Metadata. Selecting another thumbnail leaves that choice alone.'));
    }

    close() {
        this.shell.querySelectorAll('dialog[open]').forEach(d => d.close());
        this.actions.close();
        this.collapse();
    }

    reset() {
        this.close();
        this.past.length = this.future.length = 0;
        this.editing = null;
    }

    destroy() {
        this.close();
        this.unsubscribe();
        this.cards.clear();
    }
}
