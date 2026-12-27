export const VUE_NODE_SETTING_DEFINITIONS = Object.freeze({
    compactCollapsedNodes: Object.freeze({
        nativeId: 'Comfy.VueNodes.CompactCollapsedNodes',
        id: 'RvTools.VueSizeFix',
        category: ['RvTools', 'Nodes 2.0', 'CompactCollapsedNodes'],
        name: 'Compact collapsed nodes',
        type: 'boolean',
        tooltip: 'Size collapsed nodes to their titles and hide header badges while collapsed.',
        defaultValue: false,
        sortOrder: 85,
        experimental: true,
    }),
    hideStatusBadges: Object.freeze({
        nativeId: 'Comfy.VueNodes.HideStatusBadges',
        id: 'RvTools.HideNodeStateBadges',
        category: ['RvTools', 'Nodes 2.0', 'HideStatusBadges'],
        name: 'Hide node status badges',
        type: 'boolean',
        tooltip: 'Hide Muted and Bypassed badges on Nodes 2.0.',
        defaultValue: false,
        sortOrder: 80,
        experimental: true,
    }),

});


export function hasNativeVueNodeSetting(appRef, definition) {
    const settings = appRef.ui?.settings;
    return Boolean(settings?.settingsLookup?.[definition.nativeId] ??
        settings?.settingsParamLookup?.[definition.nativeId]);
}

export function readVueNodeSetting(appRef, definition) {
    const id = hasNativeVueNodeSetting(appRef, definition) ? definition.nativeId : definition.id;
    const value = appRef.ui?.settings?.settingsValues?.[id];
    return typeof value === 'boolean' ? value : definition.defaultValue;
}

export function createCanonicalVueNodeSetting(definition, onChange) {
    const { nativeId, ...setting } = definition;
    return { ...setting, category: [...setting.category], onChange };
}
