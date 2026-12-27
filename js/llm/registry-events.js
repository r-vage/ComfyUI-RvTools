export const RVTOOLS_REGISTRY_CHANGED_EVENT = 'rvtools.llm.registry-changed';

export function emitLanguageRegistryChanged() {
    window.dispatchEvent(new CustomEvent(RVTOOLS_REGISTRY_CHANGED_EVENT));
}

export function onLanguageRegistryChanged(listener) {
    window.addEventListener(RVTOOLS_REGISTRY_CHANGED_EVENT, listener);
    return () => window.removeEventListener(RVTOOLS_REGISTRY_CHANGED_EVENT, listener);
}
