/** Install one dispatcher per ComfyUI method. Each submission keeps its own
 * middleware chain even when a panel is disposed during an async request. */
const methods = new WeakMap();

export function intercept(target, key, wrap) {
    if (!methods.has(target)) methods.set(target, new Map());
    const registry = methods.get(target);
    if (!registry.has(key)) {
        const original = target[key];
        const slot = { original, invoke: original, handlers: new Set() };
        slot.dispatch = function (...args) { return slot.invoke.apply(this, args); };
        registry.set(key, slot);
        target[key] = slot.dispatch;
    }
    const slot = registry.get(key);
    const rebuild = () => {
        let next = slot.original;
        for (const handler of slot.handlers) next = handler(next);
        slot.invoke = next;
    };
    slot.handlers.add(wrap);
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
