import { app, api } from '../comfy/index.js';
import { showRvToolsToast } from '../shared/notifications.js';

const SETTINGS_CATEGORY = ['RvTools', 'Configuration'];
const TOKEN_MASK = '••••••••';

async function updateConfig(values) {
    const response = await api.fetchApi('/rvtools/llm/config/update', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(values),
    });
    const data = await response.json();
    if (!response.ok || !data.success) throw new Error(data.error || 'Configuration update failed');
    return data;
}

async function registerConfigSetting(setting) {
    let hydrating = true;
    const onChange = setting.onChange;
    app.ui.settings.addSetting({
        ...setting,
        onChange(value) {
            if (!hydrating) return onChange?.call(this, value);
        },
    });
    try {
        if (app.ui.settings.setSettingValueAsync) {
            await app.ui.settings.setSettingValueAsync(setting.id, setting.defaultValue);
        } else {
            app.ui.settings.setSettingValue(setting.id, setting.defaultValue);
        }
    } finally {
        hydrating = false;
    }
}

async function registerCredentialSetting({ id, name, key, configured, tooltip, sortOrder }) {
    await registerConfigSetting({
        id,
        category: [...SETTINGS_CATEGORY, key],
        name,
        tooltip,
        defaultValue: configured ? TOKEN_MASK : '',
        sortOrder,
        // ComfyUI persists a normal text widget even when its save callback fails.
        // Keep the draft in this DOM control and persist only the configured marker.
        type() {
            const row = document.createElement('div');
            row.style.display = 'flex';
            row.style.gap = '0.5rem';
            const input = document.createElement('input');
            input.type = 'password';
            input.autocomplete = 'new-password';
            input.setAttribute('aria-label', name);
            input.style.minWidth = '0';
            input.placeholder = configured ? TOKEN_MASK : 'Enter token';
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
                    await updateConfig({ [key]: value });
                    configured = Boolean(value);
                    input.placeholder = configured ? TOKEN_MASK : 'Enter token';
                    await app.ui.settings.setSettingValueAsync(id, configured ? TOKEN_MASK : '');
                    showRvToolsToast('Credential updated', value ? 'Token saved.' : 'Local token cleared.', 'success');
                } catch {
                    showRvToolsToast('Credential update failed', `${name} could not be saved. Check the server log.`);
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
    name: 'RvTools.LM.Settings',
    async init() {
        let config = {
            log_level: 'info',
            llm_models_path: 'LLM',
            retry_download_attempts: 2,
            hf_token_configured: false,
            modelscope_token_configured: false,
        };
        try {
            const response = await api.fetchApi('/rvtools/llm/config/all');
            if (!response.ok) throw new Error(`Configuration request failed (HTTP ${response.status}).`);
            config = { ...config, ...(await response.json()) };
        } catch (error) {
            showRvToolsToast('Could not read settings', error, 'warn');
        }

        await registerConfigSetting({
            id: 'RvTools.LM.ModelsPath',
            category: [...SETTINGS_CATEGORY, 'ModelsPath'],
            name: '📁 LLM Models Path',
            type: 'text',
            tooltip: 'Path to the LLM model folder, relative to ComfyUI models or absolute.',
            defaultValue: config.llm_models_path || 'LLM',
            sortOrder: 400,
            onChange: async (value) => {
                try { await updateConfig({ llm_models_path: value }); }
                catch (error) { showRvToolsToast('Model path update failed', error); }
            },
        });
        await registerConfigSetting({
            id: 'RvTools.LM.RetryDownloadAttempts',
            category: [...SETTINGS_CATEGORY, 'RetryDownloadAttempts'],
            name: '🔄 Retry Download Attempts',
            type: 'number',
            tooltip: 'Retries after a failed integrity verification (0-20).',
            defaultValue: config.retry_download_attempts ?? 2,
            sortOrder: 300,
            onChange: async (value) => {
                const attempts = Number.parseInt(value, 10);
                if (!Number.isInteger(attempts) || attempts < 0 || attempts > 20) {
                    showRvToolsToast('Invalid retry count', 'Choose a value from 0 through 20.', 'warn');
                    return;
                }
                try { await updateConfig({ retry_download_attempts: attempts }); }
                catch (error) { showRvToolsToast('Retry setting update failed', error); }
            },
        });
        await registerCredentialSetting({
            id: 'RvTools.LM.HFToken',
            name: '🔑 Hugging Face Token',
            key: 'hf_token',
            configured: config.hf_token_configured === true,
            tooltip: 'Write-only Hugging Face credential. The server never returns token bytes.',
            sortOrder: 100,
        });
        await registerCredentialSetting({
            id: 'RvTools.LM.ModelScopeToken',
            name: '🔑 ModelScope Token',
            key: 'modelscope_token',
            configured: config.modelscope_token_configured === true,
            tooltip: 'Write-only ModelScope credential. The server never returns token bytes.',
            sortOrder: 90,
        });
    },
});
