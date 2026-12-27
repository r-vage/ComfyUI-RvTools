/** LoRA state is part of the loader's single configuration widget. */
import { api } from '../comfy/index.js';
import { element, button } from '../panels/panel-controls.js';
import { watchWidget } from '../settings/language-native-settings.js';

const pipes = new WeakMap();
export function promptLinksChanged(node) {
    for (const listener of pipes.get(node) ?? []) listener();
}
const source = (node, key) => {
    const index = node.inputs?.findIndex(slot => slot.name === key && slot.link != null);
    return index >= 0 ? node.getInputNode?.(index) : null;
};

export class LoRAEditor {
    constructor(form) {
        this.form = form;
        this.release = [];
    }
    bind() {
        this.unbind();
        const seen = new Set();
        let current = source(this.form.controller.node, 'pipe_opt');
        while (current && !seen.has(current)) {
            seen.add(current);
            const listeners = pipes.get(current) ?? new Set();
            pipes.set(current, listeners);
            const update = () => {
                if (!this.pending) {
                    this.pending = true;
                    queueMicrotask(() => {
                        this.pending = false;
                        if (!this.form.controller.disposed && !this.form.controller.invalid) this.form.render();
                    });
                }
            };
            listeners.add(update);
            this.release.push(() => listeners.delete(update));
            if (current.inputs?.some(slot => slot.name === 'lora_stack' && slot.link != null)) {
                const producer = source(current, 'lora_stack');
                this.external = true;
                this.widget = producer?.widgets?.find(w => w.name === 'configuration');
                if (this.widget) this.release.push(watchWidget(this.widget, () => this.form.syncSummaries()));
                return;
            }
            current = source(current, 'pipe_opt');
        }
    }
    unbind() {
        for (const release of this.release.splice(0)) release();
        this.external = false;
        this.widget = null;
    }
    summary() {
        if (this.external) {
            let config;
            try { config = JSON.parse(this.widget?.value); } catch { return 'External override'; }
            if (!Array.isArray(config?.entries)) return 'External override';
            const count = config.mode === 'clip'
                ? config.entries.filter(row => row.enabled && row.resource?.name && row.clipStrength).length : 0;
            return `External override · ${count} active`;
        }
        return `${this.form.params.loras.filter(row => row.enabled && row.name && row.strength).length} active`;
    }
    render(parent) {
        if (this.external) parent.append(element('div', 'rv-panel-note',
            'External stack overrides these saved rows. Only enabled CLIP split strengths apply. An empty stack applies none.'));
        const rows = this.form.params.loras;
        const edit = (fn, render = true) => this.form.edit(state => fn(state.config.parameters.loras), render);
        rows.forEach((row, index) => {
            const line = element('div', 'rv-lora-row'), number = index + 1;
            const on = element('input'); on.type = 'checkbox'; on.checked = row.enabled;
            on.setAttribute('aria-label', `Enable LoRA ${number}`);
            on.onchange = () => edit(items => { items[index].enabled = on.checked; }, false);
            const select = button(row.name?.replace(/\/$/, '').split('/').at(-1) || 'Select local file…',
                row.name || 'Select local file…', () => this.choose(row.name, file => edit(items => { items[index].name = file; })));
            select.className = 'rv-lora-name'; select.setAttribute('aria-haspopup', 'dialog');
            const strength = element('input'); strength.type = 'number';
            strength.min = -100; strength.max = 100; strength.step = 0.01; strength.value = row.strength;
            strength.title = 'CLIP strength'; strength.setAttribute('aria-label', `CLIP strength ${number}`);
            strength.oninput = () => edit(items => { items[index].strength = Number.isFinite(strength.valueAsNumber) ? strength.valueAsNumber : null; }, false);
            const move = delta => edit(items => items.splice(index + delta, 0, ...items.splice(index, 1)));
            const up = button('↑', `Move LoRA ${number} up`, () => move(-1));
            const down = button('↓', `Move LoRA ${number} down`, () => move(1));
            up.disabled = !index; down.disabled = number === rows.length;
            line.append(on, select, strength, up, down, button('×', `Remove LoRA ${number}`, () => edit(items => items.splice(index, 1))));
            parent.append(line);
        });
        parent.append(button('+ Add LoRA', 'Add LoRA', () => edit(items => items.push({ enabled: true, name: '', strength: 1 }))));
    }
    choose(selected, change) {
        this.close();
        const dialog = element('dialog', 'rv-panel rv-task-picker rv-lora-picker');
        this.dialog = dialog;
        dialog.setAttribute('aria-label', 'Select local file');
        const bar = element('div', 'rv-panel-tools');
        const count = element('span', 'rv-panel-note'); count.setAttribute('role', 'status');
        const search = element('input'); search.type = 'search'; search.placeholder = 'Search LoRAs…';
        search.setAttribute('aria-label', 'Search LoRAs');
        const list = element('div', 'rv-panel-results'); list.setAttribute('aria-label', 'Local LoRAs');
        const refresh = button('↻', 'Refresh files', () => load());
        bar.append(element('strong', '', 'Select local file…'), count, refresh, button('×', 'Close', () => this.close()));
        let files = [];
        const filter = () => {
            const query = search.value.toLowerCase().trim();
            const matches = files.filter(name => name.toLowerCase().includes(query));
            count.textContent = `${matches.length} of ${files.length} files`;
            list.replaceChildren(...matches.map(file => {
                const option = button(file, file, () => { this.close(); change(file); });
                option.setAttribute('aria-pressed', String(file === selected));
                return option;
            }));
            list.scrollTop = 0;
        };
        const load = async () => {
            refresh.disabled = true; count.textContent = 'Loading…';
            try {
                const response = await api.fetchApi('/rvtools/llm/loras', { cache: 'no-store', signal: this.request.signal });
                if (!response.ok) throw Error('Could not load local adapters.');
                files = (await response.json()).files;
                if (dialog.open) filter();
            } catch (error) {
                if (dialog.open) count.textContent = error.message;
            } finally { refresh.disabled = false; }
        };
        this.request = new AbortController();
        search.oninput = filter;
        dialog.onkeydown = event => {
            event.stopPropagation();
            if (event.key === 'Enter' && event.target === search && !event.isComposing) list.firstElementChild?.click();
        };
        dialog.oncancel = () => this.close();
        dialog.onwheel = event => event.stopPropagation();
        dialog.append(bar, search, list); document.body.append(dialog);
        dialog.showModal(); search.focus(); void load();
    }
    close() {
        this.request?.abort(); this.request = null;
        this.dialog?.close(); this.dialog?.remove(); this.dialog = null;
    }
    dispose() { this.close(); this.unbind(); }
}
