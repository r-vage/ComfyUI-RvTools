/** Left-button canvas navigation from unused space in embedded editors. */
import { app } from '../comfy/index.js';

function hitTarget({ target, clientX, clientY }) {
    // A render locks the inspector or workspace with inert. The browser reports
    // its parent for every hit, including disabled fields. Resolve only on press.
    const locked = target.querySelector(':scope > [inert]');
    if (!locked) return target;
    const contains = element => {
        const r = element.getBoundingClientRect();
        return clientX >= r.left && clientX < r.right && clientY >= r.top && clientY < r.bottom;
    };
    if (!contains(locked)) return target;
    let hit = locked;
    while (true) {
        const child = Array.from(hit.children).findLast(contains);
        if (!child) return hit;
        hit = child;
    }
}

export function enableCanvasPan(form, signal, isArea) {
    const { shell } = form;
    let last, capture;
    const grab = event => {
        capture = shell;
        shell.setPointerCapture(event.pointerId);
        shell.classList.add('rv-canvas-panning');
    };
    const start = event => {
        if (form.dialog || event.defaultPrevented || event.pointerType !== 'mouse' || event.button !== 0) return;
        if (event.ctrlKey || event.shiftKey || event.altKey || event.metaKey) return;
        if (!app.canvas?.allow_dragcanvas || !app.canvas.ds?.mouseDrag) return;
        const hit = hitTarget(event);
        const toggle = hit.closest('summary, .task-row[aria-expanded]');
        if (toggle) {
            // A click still belongs to the disclosure. Transfer capture only after a real drag.
            if (toggle.closest('[inert]')) return;
            capture = toggle;
            capture.setPointerCapture(event.pointerId);
        } else {
            if (hit.closest('button, a, input, textarea, select, label, [contenteditable=true]')) return;
            if (!isArea(hit, event) || hit.scrollWidth > hit.clientWidth || hit.scrollHeight > hit.clientHeight) return;
            event.preventDefault();
            grab(event);
        }
        event.stopPropagation();
        last = event;
    };
    const move = event => {
        if (last?.pointerId !== event.pointerId || !(event.buttons & 1) || !capture.hasPointerCapture(event.pointerId)) return;
        const dx = event.clientX - last.clientX, dy = event.clientY - last.clientY;
        if (capture !== shell) {
            if (Math.hypot(dx, dy) < 4) return;
            grab(event);
        }
        // LiteGraph converts screen pixels to graph units at the current zoom.
        app.canvas.ds.mouseDrag(dx, dy);
        app.canvas.setDirty(true, true);
        last = event;
    };
    const end = event => {
        if (!last) return;
        if (event.type === 'lostpointercapture' && (event.target !== capture || event.pointerId !== last.pointerId)) return;
        if (capture.hasPointerCapture(last.pointerId)) capture.releasePointerCapture(last.pointerId);
        capture = last = null;
        shell.classList.remove('rv-canvas-panning');
    };
    shell.addEventListener('pointerdown', start, { signal });
    shell.addEventListener('pointermove', move, { signal });
    shell.addEventListener('lostpointercapture', end, { signal });
    signal.addEventListener('abort', end, { once: true });
}
