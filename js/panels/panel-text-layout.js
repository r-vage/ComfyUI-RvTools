/** Persist native text-field resize handles without watching canvas geometry. */
const savedHeight = (value, minimum) => Number.isFinite(value) && value >= minimum ? value : minimum + 1;
const inlineHeight = input => input.style.height.endsWith('px') ? parseFloat(input.style.height) : NaN;

// Browser preferences use fixed field names, never node, run or shot IDs.
const browserHeights = new Map();
const pending = new Set();
let timer;
function browserHeight(key) {
    if (!browserHeights.has(key)) {
        let value;
        try { value = Number(localStorage.getItem(key)); } catch { /* Storage can be disabled. */ }
        browserHeights.set(key, Number.isInteger(value) && value > 0 && value <= 4096 ? value : 0);
    }
    return browserHeights.get(key);
}
function flushHeights() {
    clearTimeout(timer);
    window.removeEventListener('pagehide', flushHeights);
    try {
        for (const key of pending) localStorage.setItem(key, String(browserHeights.get(key)));
    } catch { /* Keep the in-memory preference when storage is unavailable. */ }
    pending.clear();
}
function rememberHeight(key, height) {
    const value = Math.min(4096, Math.round(height));
    if (value === browserHeight(key)) return;
    browserHeights.set(key, value);
    if (!pending.size) window.addEventListener('pagehide', flushHeights);
    pending.add(key);
    clearTimeout(timer);
    timer = setTimeout(flushHeights, 150);
}

// Keep presentation-only changes out of graph history and render submissions.
export class BrowserTextSizes {
    constructor(editor) {
        this.prefix = `RvTools.${editor}.TextHeight.`;
        this.observer = new MutationObserver(records => {
            for (const { target } of records) {
                const height = inlineHeight(target);
                if (Number.isFinite(height) && height > 0) rememberHeight(this.prefix + target.dataset.field, height);
            }
        });
    }
    attach(input, field) {
        input.dataset.field = field;
        const height = browserHeight(this.prefix + field);
        if (height) input.style.height = `${height}px`;
        this.observer.observe(input, { attributes: true, attributeFilter: ['style'] });
    }
    disconnect() { this.observer.disconnect(); }
}

export class TextFieldSizes {
    constructor(controller, { bounded = false, minHeight = 64 } = {}) {
        this.controller = controller;
        this.minHeight = minHeight;
        this.bounded = bounded; this.fields = new Map();
        if (bounded) {
            controller.root.classList.add('rv-panel-text-bounded');
            controller.root.style.setProperty('--rv-text-min-height', `${minHeight}px`);
        }
        this.observer = new MutationObserver(records => {
            if (controller.disposed || controller.invalid) return;
            const heights = {};
            for (const { target } of records) {
                const height = inlineHeight(target);
                const field = target.dataset.field;
                if (bounded) {
                    if (Number.isFinite(height) && height > 0) this.resize(target, height);
                    continue;
                }
                if (Number.isFinite(height) && height > 0 && height !== controller.state.editor.textHeights?.[field]) heights[field] = height;
            }
            if (Object.keys(heights).length) controller.edit(state => {
                state.editor.textHeights = { ...state.editor.textHeights, ...heights };
            }, false);
        });
    }
    attach(input, field) {
        input.dataset.field = field;
        const height = this.controller.state.editor.textHeights?.[field];
        input.style.height = !this.bounded && Number.isFinite(height) && height > 0 ? `${height}px` : '';
        if (this.bounded) this.fields.set(input, field);
        this.observer.observe(input, { attributes: true, attributeFilter: ['style'] });
    }
    layout(content) {
        const minimum = this.minHeight;
        content.dataset.textCount = String(this.fields.size);
        const grows = [...this.fields.values()].map(field => savedHeight(this.controller.state.editor.textHeights?.[field], minimum) - minimum);
        const hasSpace = grows.some(grow => grow > 0);
        for (const [input, field] of this.fields) {
            const section = input.closest('[data-text-section]');
            // Pixel heights are preferences for the split, never minimum node sizes.
            section.style.setProperty('--rv-text-grow', hasSpace ? savedHeight(this.controller.state.editor.textHeights?.[field], minimum) - minimum : 1);
        }
    }
    resize(input, requested) {
        const minimum = this.minHeight;
        input.style.height = '';
        const inputs = [...this.fields.keys()].filter(field => field.isConnected);
        if (inputs.length < 2 || !inputs.includes(input)) return;
        const heights = inputs.map(field => field.offsetHeight);
        const total = heights.reduce((sum, height) => sum + height, 0), spare = total - minimum * inputs.length;
        if (spare <= 0) return;
        const target = inputs.indexOf(input), wanted = Math.max(minimum, Math.min(requested, minimum + spare));
        const remaining = total - wanted - minimum * (inputs.length - 1);
        const others = heights.reduce((sum, height, i) => sum + (i === target ? 0 : Math.max(0, height - minimum)), 0);
        const next = Object.fromEntries(inputs.map((field, i) => [this.fields.get(field), i === target ? wanted
            : minimum + remaining * (others ? Math.max(0, heights[i] - minimum) / others : 1 / (inputs.length - 1))]));
        this.controller.edit(state => { state.editor.textHeights = { ...state.editor.textHeights, ...next }; }, false);
        this.layout(input.closest('.rv-panel-text-layout'));
    }
    disconnect() { this.observer.disconnect(); this.fields.clear(); }
}
