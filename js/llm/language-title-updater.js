import { app, api } from '../comfy/index.js';

app.registerExtension({
    name: 'RvTools.LM.NodeTitleUpdater',
    async setup(appRef) {
        api.addEventListener('rvtools.llm.update_node_title', (event) => {
            const detail = event.detail;
            if (!detail) return;
            const node = appRef.graph.getNodeById(detail.node_id);
            if (node) {
                node.title = detail.title;
                appRef.canvas.draw(true, true);
            }
        });
    },
});
