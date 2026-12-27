import {
    app
} from '../comfy/index.js';
import {
    setupAnyTypeHandling
} from './any-type-handler.js';
app.registerExtension({
    name: 'RvTools.RouterAnyPasser',
    async beforeRegisterNodeDef(e, n, p) {
        if ('Any Passer [RvTools]' === n.name) {
            const n = e.prototype.onNodeCreated;
            e.prototype.onNodeCreated = function () {
                (n && n.apply(this, arguments), setupAnyTypeHandling(this, 0, 0));
            };
        }
    },
});
