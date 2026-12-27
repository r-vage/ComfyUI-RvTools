/** RvTools sampler state. No dependency on the legacy widget helpers. */
import { SeedState, validSeed, randomSeed } from '../panels/panel-seed.js';
export { MAX_SEED, validSeed, randomSeed, nextSeed } from '../panels/panel-seed.js';
export const SETTINGS_ID = 'Smart Sampler Settings [RvTools]';
export const INTEGRATED_DETAILER_ID = 'Detailer (Advanced) [RvTools]';
export const ADVANCED_ID = 'KSampler Advanced [RvTools]';
export const NODE_IDS = new Set([SETTINGS_ID, INTEGRATED_DETAILER_ID, ADVANCED_ID]);
export const WIDGET_TYPE = 'RVTOOLS_SAMPLER_CONFIGURATION';
export const EDITOR_KEY = 'rvtoolsSampler';
export const clone = value => JSON.parse(JSON.stringify(value));
export const FEATURES = [
    ['sampler_name', 'Sampler'], ['scheduler', 'Scheduler'], ['steps', 'Steps'], ['cfg', 'CFG'],
    ['denoise', 'Denoise'], ['guidance', 'Guidance'], ['seed', 'Seed'],
    ['noise', 'Noise injection'], ['upscale_value', 'Upscale'], ['allow_overwrite', 'Overwrite'],
];
const keysFor = key => key === 'noise' ? ['sigmas_denoise', 'noise_strength'] : [key];

export function usesPipeSeed(config) {
    if (config.profile === 'advanced' && config.seed?.source !== undefined) return config.seed.source === 'pipe';
    return config.profile !== 'settings' && config.parameters.allow_overwrite === true;
}

export function parseConfiguration(raw) {
    const config = typeof raw === 'string' ? JSON.parse(raw) : clone(raw);
    if (config?.version !== 1 || !['settings', 'detailer_auto', 'advanced'].includes(config.profile)
        || !config.parameters || Array.isArray(config.parameters) || typeof config.parameters !== 'object'
        || Object.keys(config).some(key => !['version', 'profile', 'parameters', 'seed'].includes(key))) {
        throw Error('Unsupported sampler configuration. Expected version 1.');
    }
    return config;
}

export class SamplerState extends SeedState {
    constructor(raw, spec, editor = {}) {
        super();
        this.config = parseConfiguration(raw); this.spec = spec; this.editor = clone(editor);
        for (const [key, field] of Object.entries(spec.fields)) {
            if (field.optional && !Object.hasOwn(this.config.parameters, key)) this.config.parameters[key] = clone(field.default);
        }
        if (this.config.profile !== spec.profile
            || Object.keys(this.config.parameters).some(key => !Object.hasOwn(spec.fields, key))) {
            throw Error('Configuration does not match this node.');
        }
    }
    value() { return JSON.stringify(this.config); }
    preset() {
        if (this.spec.profile !== 'advanced' || !Array.isArray(this.spec.presetFields)) throw Error('Presets are unavailable for this sampler.');
        return { version: 1, profile: 'advanced', parameters: Object.fromEntries(
            this.spec.presetFields.map(key => [key, clone(this.config.parameters[key])])) };
    }
    withPreset(raw, name) {
        const preset = parseConfiguration(raw), keys = this.spec.presetFields;
        if (this.spec.profile !== 'advanced' || preset.profile !== 'advanced' || !Array.isArray(keys)
            || Object.hasOwn(preset, 'seed') || Object.keys(preset.parameters).some(key => !keys.includes(key))
            || keys.some(key => !Object.hasOwn(preset.parameters, key))) throw Error('Preset does not match this sampler.');
        const config = clone(this.config);
        Object.assign(config.parameters, preset.parameters);
        return new SamplerState(config, this.spec, { ...this.editor, presetName: name });
    }
    sectionOpen(key) { return this.editor.sections?.[key] ?? key === 'sampler'; }
    toggleSection(key) {
        this.editor.sections ??= {};
        const open = !this.sectionOpen(key);
        if (open) for (const other of ['detection', 'selection', 'sam', 'refinement', 'regions', 'detection_preview', 'segmentation_preview', 'sampler', 'stage2', 'upscale', 'qwen', 'dit', 'detail', 'sizing', 'mask', 'color_match', 'seed']) {
            if (other !== key && !this.editor.pins?.[other]) this.editor.sections[other] = false;
        }
        this.editor.sections[key] = open;
    }
    togglePin(key) {
        this.editor.pins ??= {};
        this.editor.pins[key] = !this.editor.pins[key];
        if (this.editor.pins[key]) { this.editor.sections ??= {}; this.editor.sections[key] = true; }
    }
    enabled(key) {
        if (key === 'allow_overwrite') return this.config.parameters.allow_overwrite === true;
        return key === 'seed' ? Object.hasOwn(this.config, 'seed') : Object.hasOwn(this.config.parameters, keysFor(key)[0]);
    }
    toggle(key) {
        if (key === 'allow_overwrite') {
            if (this.enabled(key)) delete this.config.parameters.allow_overwrite;
            else this.config.parameters.allow_overwrite = true;
            return;
        }
        this.editor.drafts ??= {};
        if (key === 'seed') {
            if (this.enabled(key)) { this.editor.drafts.seed = this.config.seed; delete this.config.seed; }
            else this.config.seed = this.editor.drafts.seed ?? { value: this.spec.seedDefault, policy: 'fixed' };
        } else for (const field of keysFor(key)) {
            if (Object.hasOwn(this.config.parameters, field)) {
                this.editor.drafts[field] = this.config.parameters[field]; delete this.config.parameters[field];
            } else this.config.parameters[field] = this.editor.drafts[field] ?? this.spec.fields[field].default;
        }
    }
}

export function queueConfiguration(raw, random = randomSeed) {
    const config = parseConfiguration(raw);
    if (config.seed) {
        if (!validSeed(config.seed.value) || !['fixed', 'random', 'increment', 'decrement'].includes(config.seed.policy)) {
            throw Error('Seed must be an unsigned 64-bit decimal value or -1, -2, -3.');
        }
        if (config.seed.policy === 'random') config.seed.value = random();
    }
    return config;
}
