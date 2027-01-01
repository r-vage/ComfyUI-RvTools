/** Install one dispatcher per ComfyUI method. Each submission keeps its own
 * middleware chain even when a panel is disposed during an async request. */
const methods = new WeakMap();

export function intercept(target, key, wrap, { beforeScope = false } = {}) {
    if (!methods.has(target)) methods.set(target, new Map());
    const registry = methods.get(target);
    if (!registry.has(key)) {
        const original = target[key];
        const slot = { original, invoke: original, handlers: new Map() };
        slot.dispatch = function (...args) { return slot.invoke.apply(this, args); };
        registry.set(key, slot);
        target[key] = slot.dispatch;
    }
    const slot = registry.get(key);
    const rebuild = () => {
        let next = slot.original;
        // The last wrapper runs first. Resolve optional links and execution
        // targets before any hook takes a snapshot of its dependencies.
        for (const phase of [false, true]) {
            for (const [handler, early] of slot.handlers) if (early === phase) next = handler(next);
        }
        slot.invoke = next;
    };
    slot.handlers.set(wrap, beforeScope);
    rebuild();
    return () => {
        if (!slot.handlers.delete(wrap)) return;
        rebuild();
        if (!slot.handlers.size && target[key] === slot.dispatch) {
            target[key] = slot.original;
            registry.delete(key);
        }
    };
}
