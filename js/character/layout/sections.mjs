/** One live editor, moved into the browser's top layer only while expanded. */
import { element } from '../../panels/panel-controls.js';
import { action, box, text } from './controls.mjs';
import { Gallery } from './model.mjs';
import { gallery, review } from './preview.mjs';
import { poses, generation } from '../studio-shots.js';
import { identity, wardrobe, views } from './identity.mjs';
import { project, scene } from './setup.mjs';

const tabs = ['Project', 'Character', 'Scene', 'Poses', 'Generation'];
const subtabs = ['Identity', 'Wardrobe', 'Proportions', 'Views'];

function keyboard(form, event) {
    event.stopPropagation();
    if (event.defaultPrevented || event.isComposing || event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === 'Escape' && (form.review || form.compare || form.drawing || form.showReference && form.gallery.current)) {
        event.preventDefault();
        form.back();
        return;
    }
    if (form.busy || form.review || form.showReference || form.drawing || event.target.matches('input, textarea, select')) return;
    const key = {ArrowLeft:['shot',-1], ArrowRight:['shot',1], ArrowUp:['take',-1], ArrowDown:['take',1]}[event.key];
    if (key && form.gallery.current) {
        event.preventDefault();
        form.gallery.move(...key);
    }
}

export function expand(form) {
    if (form.dialog || form.controller.disposed) return;
    form.sizes?.dispose();
    const dialog = element('dialog', 'rv-studio-layout');
    dialog.setAttribute('aria-label', 'Expanded Character Studio');
    form.dialog = dialog;
    form.root.append(dialog);
    dialog.append(form.host);
    dialog.addEventListener('close', () => collapse(form), {once:true});
    dialog.addEventListener('wheel', event => event.stopPropagation(), {passive:true});
    dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
    dialog.showModal();
    form.render();
    form.shell.focus({preventScroll:true});
}

export function collapse(form, dispose = false) {
    const dialog = form.dialog;
    if (!dialog) return;
    form.dialog = null;
    form.sizes?.dispose();
    form.root.append(form.host);
    dialog.close();
    dialog.remove();
    if (!dispose) {
        form.render();
        form.shell.querySelector('.expand')?.focus({preventScroll:true});
    }
}

export function renderStudio(form) {
    if (!form.host) {
        form.shell = box('shell');
        form.shell.tabIndex = -1;
        form.shell.onkeydown = event => keyboard(form, event);
        form.host = box('rv-studio-lab', form.shell);
    }
    if (!form.dialog && form.host.parentElement !== form.root) form.root.replaceChildren(form.host);
    const {shell, config:c, focus} = form;
    const within = shell.contains(document.activeElement);
    const focused = within && document.activeElement.getAttribute('aria-label');
    const scroll = shell.querySelector('.settings')?.scrollTop ?? form.settingsScroll ?? 0;
    const reviewScroll = shell.querySelector('.review')?.scrollTop ?? 0;
    const galleryState = form.gallery = new Gallery(form);
    form.title = text(c.name, 'project');
    form.sizeLabel = text(form.dimensions().join(' × '), 'dimensions');
    form.status = text(form.dirty && !form.busy && !form.runs && /^(Opened|Saved|Choose a project)/.test(form.message)
        ? 'Unsaved changes' : form.message, 'status ct-status');
    form.status.setAttribute('role','status');
    const top = box('top row', text('CS', 'mark'), text('Character Studio', 'brand'),
        text(c.run ? 'Revision ' + c.revision : 'New project', 'tag'), form.title, form.sizeLabel, box('grow'),
        form.dialog ? action('×', () => form.dialog.close(), 'close', 'Close editor')
            : action('⤢  Expand', () => expand(form), 'expand', 'Expand editor'));
    const workspace = box('workspace ct-body');
    if (form.review) {
        form.settingsScroll = scroll;
        workspace.append(review(form));
    } else {
        const active = subtabs.includes(focus) ? 'Character' : focus;
        const primary = box('tabs', ...tabs.map(name => action(name, () => form.open(name),
            'tab', name, name === active)));
        const secondary = active === 'Character' && box('subtabs', ...subtabs.map(name =>
            action(name, () => form.open(name), '', name, name === focus)));
        const content = box('stack');
        const methods = {Project:project, Identity:identity, Wardrobe:wardrobe, Proportions:form.proportions,
            Views:views, Scene:scene, Poses:poses, Generation:generation};
        (methods[focus] ?? project).call(form, content);
        workspace.append(box('editor', primary, secondary, box('settings ct-body', content)), gallery(form));
    }
    workspace.inert = !!form.busy;
    const selected = c.shots.filter(s => s.selected).length;
    shell.replaceChildren(top, workspace, form.actions(selected, galleryState.output.size));
    form.controller.numbers.sync();
    if (within) {
        const control = focused && shell.querySelector('button[aria-label="' + CSS.escape(focused) + '"]:enabled');
        (control || shell).focus({preventScroll:true});
    }
    if (form.review) shell.querySelector('.review').scrollTop = reviewScroll;
    else {
        if (form.previousFocus === focus) shell.querySelector('.settings').scrollTop = scroll;
        form.previousFocus = focus;
        for (const tile of shell.querySelectorAll('.film .active,.takes [aria-pressed=true],.cs-film [aria-pressed=true],.compare [aria-pressed=true]')) {
            const strip = tile.parentElement;
            strip.scrollLeft = tile.offsetLeft - (strip.clientWidth - tile.clientWidth) / 2;
        }
    }
}
