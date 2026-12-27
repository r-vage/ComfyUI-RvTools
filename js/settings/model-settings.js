import { app, api } from '../comfy/index.js';
import { showRvToolsToast } from '../shared/notifications.js';

const PREFIX = '/rvtools/models/config';
const TOKEN_MASK = '••••••••';
const CATEGORY = ['RvTools', 'General'];

async function update(values) {
    const response = await api.fetchApi(`${PREFIX}/update`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(values),
    });
    const payload = await response.json();
    if (!response.ok || !payload.success) throw new Error(payload.error || 'Update failed');
}

// ComfyUI calls onChange during registration and while restoring a setting.
// The server owns the initial value and the last successfully saved edit.
async function registerSetting(settings, definition, key) {
    const { id, defaultValue } = definition;
    let saved = defaultValue, syncing = true, pending = Promise.resolve(), revision = 0;
    async function sync() {
        syncing = true;
        try {
            await settings.setSettingValueAsync(id, saved);
        } catch {
            showRvToolsToast('Settings synchronization failed', `Could not refresh ${definition.name}.`);
        } finally { syncing = false; }
    }
    settings.addSetting({
        ...definition,
        onChange(value) {
            if (syncing || !key) return;
            const request = ++revision;
            pending = pending.then(async () => {
                try {
                    await update({ [key]: value });
                    saved = value;
                } catch (error) {
                    if (request === revision) await sync();
                    showRvToolsToast('Setting update failed', error);
                }
            });
            return pending;
        },
    });
    await sync();
}

async function registerCredential(settings, key, label, configured, sortOrder) {
    const id = `RvTools.Models.${key}`;
    const marker = () => configured ? TOKEN_MASK : '';
    await registerSetting(settings, {
        id, category: [...CATEGORY, key], name: `🔑 ${label}`, sortOrder,
        defaultValue: marker(),
        tooltip: 'Save stores this credential in the private server configuration. Clear removes the local value.',
        // A normal text setting persists even a rejected draft in comfy.settings.json.
        // Keep drafts in this control only. Replace any stale saved text with a marker.
        type() {
            const row = document.createElement('div');
            row.style.cssText = 'display:flex;gap:0.5rem;min-width:0';
            const input = document.createElement('input');
            input.type = 'password';
            input.autocomplete = 'new-password';
            input.setAttribute('aria-label', label);
            input.style.minWidth = '0';
            input.placeholder = marker() || 'Enter credential';
            const save = document.createElement('button'), clear = document.createElement('button');
            for (const button of [save, clear]) {
                button.type = 'button';
                button.className = 'rv-settings-action';
            }
            save.textContent = 'Save';
            clear.textContent = 'Clear';
            async function submit(value) {
                if (input.disabled || value === TOKEN_MASK) return;
                input.value = '';
                input.disabled = save.disabled = clear.disabled = true;
                try {
                    try {
                        await update({ [key]: value });
                    } catch {
                        showRvToolsToast('Credential update failed', `${label} could not be saved. Check the server log.`);
                        return;
                    }
                    configured = Boolean(value);
                    input.placeholder = marker() || 'Enter credential';
                    await settings.setSettingValueAsync(id, marker());
                    showRvToolsToast('Credential updated', value ? 'Credential saved.' : 'Local credential cleared.', 'success');
                } catch {
                    showRvToolsToast('Credential updated', 'Reload settings to refresh the saved status.', 'warn');
                } finally {
                    input.disabled = save.disabled = clear.disabled = false;
                }
            }
            save.onclick = () => input.value.trim() && submit(input.value.trim());
            clear.onclick = () => submit('');
            input.onkeydown = event => {
                if (event.key === 'Escape') input.value = '';
                if (event.key === 'Enter') { event.preventDefault(); save.click(); }
            };
            row.append(input, save, clear);
            return row;
        },
    });
}

app.registerExtension({
    name: 'RvTools.Models.Settings',
    async init(appRef) {
        let config = {};
        try {
            const response = await api.fetchApi(`${PREFIX}/all`);
            if (!response.ok) throw new Error(`Settings request failed (HTTP ${response.status}).`);
            config = await response.json();
        } catch (error) {
            showRvToolsToast('Could not read settings', error, 'warn');
        }
        const settings = appRef.ui.settings;
        await registerSetting(settings, {
            id: 'RvTools.Models.AllowLegacyModelFormats', category: [...CATEGORY, 'AllowLegacyModelFormats'], name: '⚠️ Allow Legacy Model Formats',
            type: 'boolean', defaultValue: config.allow_legacy_model_formats === true,
            tooltip: 'Local administrator override for pickle-capable .ckpt, .pt, .pth, and .bin artifacts.', sortOrder: 400,
        }, 'allow_legacy_model_formats');
        await registerCredential(settings, 'civitai_api_key', 'CivitAI API Key', config.civitai_api_key_configured, 200);
    },
});
