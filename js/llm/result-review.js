import { api } from '../comfy/index.js';
import { button, element, ensurePanelStyle } from '../panels/panel-controls.js';

const open = new Map();
api.addEventListener('rvtools.llm.close-review', ({ detail }) => open.get(detail.key)?.close());
api.addEventListener('reconnecting', () => { for (const dialog of open.values()) dialog.close(); });
api.addEventListener('rvtools.llm.result-review', async ({ detail }) => {
    const { key, reason, draft } = detail;
    if (open.has(key)) return;
    ensurePanelStyle();
    const dialog = element('dialog', 'rv-panel rv-result-review');
    dialog.setAttribute('aria-label', 'Review RvTools result');
    const heading = element('h3', '', 'Review RvTools result');
    const why = element('p', '', reason);
    why.setAttribute('role', 'status');
    const input = element('textarea');
    input.setAttribute('aria-label', 'Result draft');
    input.maxLength = 65536;
    input.value = draft;
    const hint = element('div', 'rv-panel-note', 'Ignore keeps your edits and skips quality checks for this draft. Required fields still apply.');
    const actions = element('div', 'rv-result-actions');
    dialog.append(heading, why, input, hint, actions);
    let sending = false;
    function updateButtons() {
        for (const item of actions.children) {
            item.disabled = sending || (item.dataset.action === 'ignore' && !input.value.trim());
        }
    }
    input.oninput = updateButtons;
    async function send(action) {
        if (sending) return;
        const text = action === 'correct' || action === 'ignore' ? input.value : '';
        if (action !== 'ready') {
            sending = true;
            updateButtons();
        }
        try {
            const response = await api.fetchApi('/rvtools/llm/generation/review', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ key, action, text }),
            });
            if (!response.ok) throw Error((await response.json()).error || 'Unable to send review');
            if (action !== 'ready') dialog.close();
        } catch (error) {
            why.textContent = error.message;
            sending = false;
            updateButtons();
        }
    }
    for (const [action, label] of [['correct', 'Validate and continue'], ['ignore', 'Ignore'], ['retry', 'Retry'], ['cancel', 'Cancel']]) {
        const item = button(label, label, () => send(action));
        item.dataset.action = action;
        actions.append(item);
    }
    updateButtons();
    dialog.onkeydown = event => event.stopPropagation();
    dialog.onpointerdown = event => event.stopPropagation();
    dialog.oncancel = event => { event.preventDefault(); void send('cancel'); };
    dialog.onclose = () => { open.delete(key); dialog.remove(); };
    open.set(key, dialog);
    document.body.append(dialog);
    dialog.showModal();
    await send('ready');
});
