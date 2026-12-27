/** The gallery and output review are two views of the same selection. */
import { element } from '../../panels/panel-controls.js';
import { action, box, image, num, text } from './controls.mjs';
import { preview } from '../studio-preview.js';

const count = n => n + (n === 1 ? ' image' : ' images');

function photo(form, item, thumb = false) {
    const img = image(form.url(item.image, thumb), 'Take ' + item.number + ', shot ' + item.slot);
    if (thumb) img.loading = 'lazy';
    return img;
}

export function shotTile(form, item, checked, toggle, purpose) {
    const m = form.gallery;
    const view = action('', () => m.view(item), 'thumb', 'View shot ' + item.slot);
    view.append(photo(form, item, true), text(num(item.slot)));
    const mark = action(checked ? '✓' : '', () => toggle(item), 'check', purpose + ' shot ' + item.slot, checked);
    mark.disabled = purpose === 'Regenerate' && !item.row;
    return box('tile' + (item === m.current ? ' active' : ''), view, mark);
}

export function gallery(form) {
    const m = form.gallery, current = m.current;
    if (form.showReference || form.drawing || !current) return preview(form);
    const frame = box('gallery'), tabs = box('takes ct-scroll');
    for (const n of m.numbers) {
        const rows = m.takes.get(n);
        const tab = action('Take ' + num(n), () => m.view(rows.find(t => t.slot === current.slot) ?? rows[0]),
            'take', 'Take ' + n, n === m.number);
        tab.append(text(rows.length, 'badge'));
        tabs.append(tab);
    }
    const compare = action('Compare', () => { form.compare = !form.compare; form.render(); },
        '', 'Compare takes', !!form.compare);
    const variants = m.variants;
    compare.disabled = variants.length < 2;
    frame.append(box('row', text('Gallery', 'heading'), tabs, compare));
    const stage = box('stage');
    if (form.compare && variants.length > 1) {
        const group = box('compare ct-scroll');
        for (const item of variants) {
            const view = action('', () => m.view(item), 'variant', 'View take ' + item.number, item === current);
            view.append(photo(form, item), text('Take ' + num(item.number)));
            group.append(view);
        }
        stage.append(group);
    } else {
        stage.append(photo(form, current));
        if (m.rows.length > 1) stage.append(
            action('‹', () => m.move('shot',-1), 'arrow prev', 'Previous shot'),
            action('›', () => m.move('shot',1), 'arrow next', 'Next shot'));
    }
    const toggle = item => m.choose([item], !m.picked(item));
    const bar = box('row caption', text('Shot ' + num(current.slot), 'heading'),
        text('Seed ' + current.seed, 'muted mono'), box('grow'), text('← → Shots     ↑ ↓ Takes', 'keys'));
    const full = m.rows.every(item => m.picked(item));
    const picked = m.picked(current);
    const actions = box('row output', text('Output', 'heading'),
        action(picked ? '✓ Picked' : 'Pick image', () => toggle(current), '', 'Pick current image', picked),
        action(full ? 'Remove take' : 'Pick take', () => m.choose(m.rows, !full)),
        action('All takes · ' + m.all.length, () => m.choose(m.all,true), '', 'Pick all takes'),
        action('Clear', () => m.choose(m.all,false), 'quiet', 'Clear output'));
    frame.append(stage, bar);
    if (!m.imagesOnLeft) frame.append(box('film ct-scroll', ...m.rows.map(item =>
        shotTile(form, item, m.picked(item), toggle, 'Output'))));
    frame.append(actions);
    return frame;
}

export function review(form) {
    const m = form.gallery, sheet = box('review ct-body');
    sheet.append(box('row', text('Output review', 'heading'), text(count(m.output.size), 'tag'),
        text(form.config.output_picks ? 'Ordered by take, then shot. Multiple takes of one shot can be included.'
            : 'In shot order. Choose images in the gallery to include multiple takes.', 'muted')));
    for (const [number, chosen] of m.groups) {
        if (!chosen.length) continue;
        const grid = box('contact');
        for (const item of chosen) {
            const open = action('', () => m.view(item), 'thumb', 'View take ' + number + ' shot ' + item.slot);
            open.append(photo(form,item,true), text('Shot ' + num(item.slot)));
            const remove = action('×', () => m.choose([item], false), 'check', 'Remove take ' + number + ' shot ' + item.slot);
            grid.append(box('tile', open, remove));
        }
        sheet.append(element('h3', '', 'Take ' + num(number) + '   /   ' + count(chosen.length)), grid);
    }
    return sheet;
}
