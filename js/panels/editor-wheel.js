function canScroll(delta, position, limit) {
    return delta < 0 ? position > 0 : delta > 0 && position < limit - 1;
}

export function captureEditorWheel(panel) {
    // Nodes 2.0 can forward a wheel in ancestor capture before the row gets
    // focus. Only intercept gestures that can actually move the hovered view.
    const doc = panel.ownerDocument;
    let hover, middle = false;
    // Chromium can send the first wheel tick with buttons=0 before canvas
    // pointer capture has moved the pointer out of the panel.
    const buttons = event => { middle = !!(event.buttons & 4); };
    const wheel = event => {
        if (!panel.isConnected) return stop();
        if (event.defaultPrevented || !panel.contains(event.target)) return;
        if (middle || (event.buttons & 4) || event.ctrlKey || event.metaKey) return;
        const { deltaMode, deltaX, deltaY } = event;
        const horizontal = Math.abs(deltaX) > Math.abs(deltaY);
        const row = event.target.closest('.ct-slots, .ct-scroll, .ml-strip');
        // A short editor can have more lanes than fit below the pinned shots.
        // Keep Shift+wheel available for moving along the time axis.
        if (row && !horizontal && !event.shiftKey && row.closest('.ct-timeline') &&
            canScroll(deltaY, row.scrollTop, row.scrollHeight - row.clientHeight)) {
            event.stopPropagation();
            return;
        }
        if (row && row.scrollWidth > row.clientWidth) {
            if (!canScroll(horizontal ? deltaX : deltaY, row.scrollLeft, row.scrollWidth - row.clientWidth)) return;
            event.stopPropagation();
            if (horizontal) return; // Native horizontal trackpad gesture.
            event.preventDefault();
            const unit = deltaMode === WheelEvent.DOM_DELTA_PAGE ? row.clientWidth
                : deltaMode === WheelEvent.DOM_DELTA_LINE ? 16 : 1;
            row.scrollLeft += deltaY * unit;
            return;
        }
        if (horizontal) return;
        const field = event.target.closest('textarea, .ct-saved, .ct-status');
        const view = field && field.scrollHeight > field.clientHeight ? field : event.target.closest('.ct-body, .ml-form, .ml-overlay');
        if (view && canScroll(deltaY, view.scrollTop, view.scrollHeight - view.clientHeight)) event.stopPropagation();
    };
    const start = () => {
        if (hover) return;
        hover = new AbortController();
        const options = { capture: true, signal: hover.signal };
        doc.addEventListener('wheel', wheel, { ...options, passive: false });
        for (const type of ['pointerdown', 'pointerup', 'pointercancel']) doc.addEventListener(type, buttons, options);
        doc.defaultView.addEventListener('blur', buttons, { signal: hover.signal });
    };
    const stop = () => { hover?.abort(); hover = null; middle = false; };
    panel.addEventListener('pointerenter', start);
    panel.addEventListener('pointerleave', stop);
    if (panel.matches(':hover')) start();
    return () => {
        stop();
        panel.removeEventListener('pointerenter', start);
        panel.removeEventListener('pointerleave', stop);
    };
}
