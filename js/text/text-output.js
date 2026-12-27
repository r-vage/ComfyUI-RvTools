/** Shared single-socket output selector. */
import { button } from '../panels/panel-controls.js';

export const textOutputLabel = asList => asList ? 'String List' : 'String';

export function textOutputButton(controller) {
    const asList = !!controller.state.config.as_list, label = textOutputLabel(asList);
    const control = button(label, label, () => controller.edit(state => state.toggleOutput()));
    control.setAttribute('aria-pressed', String(asList));
    control.title = asList
        ? 'One item per nonblank line. Switch to String for the entire text.'
        : 'One complete text with line breaks. Switch to String List for individual lines.';
    return control;
}
