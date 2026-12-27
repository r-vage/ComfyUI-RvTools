import {
    app
} from '../comfy/index.js';
import {
    setupAnyTypeHandling
} from './any-type-handler.js';
app.registerExtension({
    name: 'RvTools.RouterAnyPasserPurge',
    async beforeRegisterNodeDef(e, n, p) {
        if ('Any Passer Purge [RvTools]' === n.name) {
            const n = e.prototype.onNodeCreated;
            e.prototype.onNodeCreated = function () {
                (n && n.apply(this, arguments), setupAnyTypeHandling(this, 0, 0));
            };
        }
    },
});
