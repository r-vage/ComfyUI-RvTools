/**
 * rvtools-context-menu-ownership.js — Internal ownership marker for DOM menus.
 *
 * Copyright (c) 2026 r-vage. MIT License.
 */
const OWNER_ATTRIBUTE = 'data-rvtools-context-menu-owner';

export function markRvToolsContextMenuOwner(element) {
    element?.setAttribute?.(OWNER_ATTRIBUTE, '');
}

export function hasRvToolsContextMenuOwner(target) {
    return target?.closest?.(`[${OWNER_ATTRIBUTE}]`) != null;
}
