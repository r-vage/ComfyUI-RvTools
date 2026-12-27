import { intercept } from '../shared/submission.js';
/** Observe KJNodes setters without registering or replacing either KJ node. */
import { app } from '../comfy/index.js';
import { batchedRefreshVueWidgetOptions, isVueMode } from '../widgets/widget-utils.js';
import {
    findRootGraph, getGraphDescendants, findSetterByName, subgraphOpState,
    _pasteRenameMap, clearPasteRenameMap, pasteRenameScheduler, multiGetterLifecycle,
    invalidateSetGetIndex, patchSetGetIndexInvalidation, patchSubgraphOps,
} from './set-get-utils.js';

const getters = new Set(['GetFirstNode [RvTools]', 'GetAllActiveNode [RvTools]']);
const wrapped = Symbol('RvTools.KJSet');
let pending = false;
let pasteRoot;

function refresh(graph, before, after, setter) {
    invalidateSetGetIndex(graph);
    const root = findRootGraph(graph);
    if (!root || app.configuringGraph || subgraphOpState.active) return;
    const renamed = before && after && before !== after &&
        !app.extensionManager?.workflow?.activeWorkflow?.changeTracker?._restoringState;
    if (renamed) multiGetterLifecycle.renameChains?.(root, before, after);
    for (const scope of [root, ...getGraphDescendants(root)]) {
        for (const node of scope._nodes || []) {
            if (!getters.has(node.type)) continue;
            if (renamed && findSetterByName(scope, after)?.node === setter &&
                !findSetterByName(scope, before)) node.renameVar?.(before, after);
            node.invalidateCache?.();
            node.refreshVarWidgets?.();
            node.updateOutputType?.();
            node.updateOutputTypes?.();
            if (isVueMode()) batchedRefreshVueWidgetOptions(node);
        }
    }
}

// KJ validates duplicate names during onConfigure. Defer until every node in
// this paste has been configured, including getters placed before their setter.
function flushPaste() {
    pending = false;
    const root = findRootGraph(app.graph);
    try {
        if (!root || app.configuringGraph || subgraphOpState.active) return;
        for (const graph of [root, ...getGraphDescendants(root)]) {
            for (const node of graph._nodes || []) {
                if (!getters.has(node.type) || !node._justAdded) continue;
                node._justAdded = false;
                if (pasteRoot === root) node._handlePasteRename?.();
                node.refreshVarWidgets?.();
                if (isVueMode()) batchedRefreshVueWidgetOptions(node);
            }
        }
    } finally {
        clearPasteRenameMap();
        pasteRoot = undefined;
    }
}

function schedulePaste() {
    if (pending) return;
    pending = true;
    queueMicrotask(flushPaste);
}

function observeSetters() {
    const proto = LiteGraph.registered_node_types?.SetNode?.prototype;
    if (!proto || proto[wrapped]) return;
    proto[wrapped] = true;
    const { update, onConfigure, onAdded, onRemoved } = proto;
    proto.update = function (...args) {
        const previous = this.properties?.previousName;
        const result = update?.apply(this, args);
        if (this.graph) refresh(this.graph, previous, this.widgets?.[0]?.value, this);
        return result;
    };
    proto.onConfigure = function (...args) {
        const name = this.widgets?.[0]?.value;
        const pasted = this._justAdded && !app.configuringGraph && !subgraphOpState.active;
        const result = onConfigure?.apply(this, args);
        const current = this.widgets?.[0]?.value;
        if (pasted && name && current && name !== current) {
            pasteRoot = findRootGraph(this.graph);
            _pasteRenameMap.set(name, current);
            this.properties.previousName = current;
            schedulePaste();
        }
        if (this.graph) refresh(this.graph);
        return result;
    };
    for (const [hook, original] of [['onAdded', onAdded], ['onRemoved', onRemoved]]) {
        proto[hook] = function (...args) {
            const graph = this.graph ?? args[0];
            const result = original?.apply(this, args);
            if (graph && !app.configuringGraph) queueMicrotask(() => refresh(graph));
            return result;
        };
    }
}

app.registerExtension({
    name: 'RvTools.KJVariables',
    setup() {
        patchSetGetIndexInvalidation();
        patchSubgraphOps();
        pasteRenameScheduler.schedule = schedulePaste;
        observeSetters();
    },
    nodeCreated(node) {
        if (node.type === 'SetNode') observeSetters();
    },
});
app.registerExtension({
    name: 'RvTools.CrossGraphSetGet',
    setup() {
        let patched = false;
        intercept(app, 'graphToPrompt', originalGraphToPrompt => async function (...args) {
            if (!patched) {
                try {
                    const subgraphNode = app.graph._nodes.find(n => typeof n.getInnerNodes === 'function');
                    if (subgraphNode) {
                        const tempMap = new Map();
                        const dtos = subgraphNode.getInnerNodes(tempMap, []);
                        if (dtos.length > 0) {
                            const proto = Object.getPrototypeOf(dtos[0]);
                            const nativeSource = proto.resolveOutput.toString();
                            const hasNativeSupport = nativeSource.includes('resolveVirtualOutput');
                            if (!hasNativeSupport) {
                                const DtoClass = proto.constructor;
                                const origResolveOutput = proto.resolveOutput;
                                proto.resolveOutput = function (slot, type, visited) {
                                    if (typeof this.node?.resolveVirtualOutput === 'function') {
                                        const virtualSource = this.node.resolveVirtualOutput(slot);
                                        if (virtualSource) {
                                            const inputNodeDto = [...this.nodesByExecutionId.values()].find(dto => dto instanceof DtoClass && dto.node === virtualSource.node);
                                            if (inputNodeDto) {
                                                return inputNodeDto.resolveOutput(virtualSource.slot, type, visited);
                                            }
                                            throw new Error(`[RvTools] No DTO found for cross-graph source node [${virtualSource.node.id}]`);
                                        }
                                    }
                                    return origResolveOutput.call(this, slot, type, visited);
                                };
                            }
                            patched = true;
                        }
                    }
                } catch (e) {
                    console.warn('[RvTools] Failed to probe ExecutableNodeDTO for cross-graph patch:', e);
                }
            }
            return originalGraphToPrompt.apply(app, args);
        });
    },
});
