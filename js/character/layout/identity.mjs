import { element as el } from '../../panels/panel-controls.js';
import { button } from '../../video/creator-help.js';
import { action, box, section, seedRow, text, num, image } from './controls.mjs';

export function identity(body) {
    const c = this.config;
    const shared = this.text(c, 'identity', 'Shared identity', 'Features to keep in portraits, character views and every pose.', 2);
    const move = button('Move to portrait', 'Move shared text to portrait instructions. Changing shared identity requires fresh character views.', () => this.edit(() => {
        c.portrait_prompt = [c.portrait_prompt, c.identity].filter(Boolean).join('\n');
        c.identity = '';
    }));
    const sync = () => { move.disabled = !c.identity.trim(); };
    shared.addEventListener('input', sync);
    sync();
    const draw = button('Draw crop', 'Frame one head from the top of the hair to the chin.', () => this.inspect(c.sources.face, true));
    const detect = this.action('Detect face', 'detect', 'Detect and crop from the original portrait.');
    const crop = this.action('Crop', 'crop', 'Crop the original. Enable Remove background for a head cutout.');
    draw.disabled = detect.disabled = crop.disabled = !c.sources.face;
    const restore = this.action('Restore', 'restore', 'Restore the current crop of the original photo, keeping the pose and expression.');
    restore.disabled = !c.sources.face && !c.candidates.face;
    body.append(box('pair', this.source('face'), box('stack', text('Identity reference','heading'),
        draw, this.inspectButton('face'), this.approval('face'))),
        section('Face crop',
            this.choice(c, 'detector', 'Face detector', this.spec.detectors, 'Use an installed YOLO face detector. The most confident face is cropped.'),
            this.line(this.number(c, 'padding', 'Crop factor', 1, 5, .05),
                this.toggle(c, 'remove_background', 'Remove background',
                    'Use a local face parser or HeadHair model to isolate the head on white. Run Detect face or Crop again to preview the change.')),
            this.coordinates('crop'),
            this.line(detect, crop, restore, this.action('Generate face', 'portrait', c.sources.face
                ? 'Create a new frontal portrait using the current crop of the original photo for identity. Show only the head.'
                : 'Create a frontal portrait from your notes. Add a face photo to use it as the identity reference.')),
            this.note('Face previews are temporary. Approve a face to keep it with this project.')),
        seedRow(this));
    if (c.run && !c.face_history) {
        body.append(button('Show approved faces', 'Read approvals from earlier revisions and keep your current edits.',
            () => this.run('load', {run:c.run, target:'face_history'})));
    }
    if (c.face_history?.length) {
        const faces = box('references approvals');
        c.face_history.forEach((key, index) => {
            const active = key === c.approved.face;
            const tile = this.action('', 'use_face', 'Use this approved face and keep the current shot list.', key);
            tile.className = 'thumb';
            tile.setAttribute('aria-label', (active ? 'Active face ' : 'Use face ') + (index + 1));
            tile.setAttribute('aria-pressed', active);
            tile.disabled = active && key === c.candidates.face;
            const img = image(this.url(key, true));
            img.loading = 'lazy';
            tile.append(img, text(num(index + 1)));
            faces.append(tile);
        });
        body.append(section('Approved faces · ' + c.face_history.length, faces));
    }
    body.append(section('Portrait', shared, move, this.text(c, 'portrait_prompt', 'Portrait instructions',
        'Only Restore and Generate face use these instructions. Put portrait lighting and framing here.', 3)));
}

export function wardrobe(body) {
    const c = this.config;
    const source = c.sources.outfit ?? c.candidates.outfit;
    const editing = !!c.candidates.outfit && this.editOutfit === source;
    const choose = edit => {
        this.editOutfit = edit ? source : null;
        this.render();
    };
    const edit = action('Edit flat lay', () => choose(true), '', 'Edit flat lay', editing);
    edit.disabled = !c.candidates.outfit;
    const mode = box('switch', action('From source', () => choose(false), '', 'From source', !editing), edit);
    const render = editing
        ? this.action('Render edit', 'extract', 'Run Qwen on the current outfit candidate with the flat lay changes.', 'edit')
        : this.action('Extract outfit', 'extract', 'Run Qwen on the original outfit photo to create a new flat lay.');
    render.className = 'accent';
    const include = this.text(c, 'wardrobe_include', 'Include', 'Keep or add these items in the flat lay.', 2);
    const exclude = this.text(c, 'wardrobe_exclude', 'Exclude', 'Omit these items from the flat lay.', 2);
    include.querySelector('textarea').placeholder = 'Both shoes, silver pendant, belt';
    exclude.querySelector('textarea').placeholder = 'Loose hair, handbag and chain strap';

    const instructions = el('details');
    instructions.open = !!this.wardrobeInstructionsOpen;
    instructions.ontoggle = () => { this.wardrobeInstructionsOpen = instructions.open; };
    const summary = el('summary');
    const custom = key => c[key]?.trim() && c[key].trim() !== this.spec[key];
    const sync = () => {
        const changed = custom('wardrobe_edit_prompt');
        render.disabled = editing ? !(c.wardrobe_include?.trim() || c.wardrobe_exclude?.trim() || changed) : !c.sources.outfit;
        summary.textContent = 'Wardrobe instructions' + (changed || custom('wardrobe_extract_prompt') ? ' · Custom' : '');
    };
    const instruction = (key, title, tip) => {
        const field = this.text(c, key, title + ' instructions', tip, 6);
        const area = field.querySelector('textarea');
        if (!c[key]?.trim()) area.value = this.spec[key];
        area.placeholder = 'Leave blank to use the default instructions.';
        const reset = button('Reset ' + title.toLowerCase() + ' instructions', 'Restore the default text for this action.', () => {
            this.edit(() => { delete c[key]; }, false);
            area.value = this.spec[key];
            sync();
        });
        return box('stack', field, reset);
    };
    instructions.append(summary, box('stack',
        instruction('wardrobe_extract_prompt', 'Extraction',
            'Image 1 is the white canvas. Image 2 is the source photo. Studio appends Outfit details, Include and Exclude.'),
        instruction('wardrobe_edit_prompt', 'Edit',
            'Image 1 is the current flat lay. With Include, a separate source photo becomes image 2. Studio appends Include and Exclude.')));
    const flatLay = section('Flat lay', this.note(editing
        ? 'Render edit applies these changes to the current flat lay in a separate render.'
        : 'Extract outfit uses Include and Exclude in the first render. Edit flat lay is optional.'),
        include, exclude, instructions);
    flatLay.addEventListener('input', sync);
    sync();
    const outfit = this.text(c, 'wardrobe', 'Outfit details',
        'Clothing, accessories and footwear to keep during extraction, dressed views and shots.', 3);
    outfit.querySelector('textarea').placeholder = 'Optional · also used for character views and shots';
    body.append(seedRow(this),
        box('pair',this.source('outfit'),box('stack', text('Outfit reference','heading'),
            this.inspectButton('outfit'), mode, render, this.approval('outfit'))),
        section('Wardrobe', outfit), flatLay);
    if (c.mode !== 'simple') body.append(this.note('A new outfit keeps your proportions, guides and takes. Generate and approve new dressed views in Views.'));
}

export function views(body) {
    const c = this.config;
    body.append(seedRow(this));
    if (c.mode === 'simple') {
        body.append(section('Simple preparation', this.note('Shots use the approved face and outfit directly. Choose Manual description or Proportions for full-body views.'),
            button('Choose preparation', 'Open the body settings.', () => this.open('Proportions'))));
        return;
    }
    if (c.mode === 'description') body.append(this.note(c.body_description?.trim()
        ? 'Body description · ' + c.body_description.trim() : 'Enter a body description in Proportions to generate a view.'));
    if (/head[ -]and[ -]shoulders|headshot|close[ -]up portrait/i.test(c.identity)) {
        body.append(this.note('Shared identity includes portrait framing. In Identity, use Move to portrait before generating new full-body views.'));
    }
    for (const role of ['front','rear']) {
        const gen = this.action('Generate ' + role, role, c.mode === 'description'
            ? 'Use the written body description and approved references for this view.'
            : 'Use the silhouette guide and approved references for this view.');
        gen.className = 'accent';
        gen.disabled = role === 'rear' && !this.reference('approved','front');
        const approve = this.approval(role);
        approve.disabled ||= gen.disabled;
        const controls = box('stack', el('h3','',role === 'front' ? 'Front view' : 'Rear view'), gen,
            this.line(this.inspectButton(role, 'Preview'), approve));
        if (gen.disabled) controls.append(this.note('Approve the front first.'));
        body.append(box('pair',this.source(role),controls));
        const current = this.reference('candidates', role);
        if (c.mode !== 'proportions' || !(current || c.prepared['base_' + role])) continue;
        const edits = this.line();
        if (c.prepared['raw_' + role]) {
            edits.append(this.action('Undo ' + role + ' fit', 'unfit', 'Return to the candidate before width adjustment. Your approval stays in effect.', role));
        } else {
            const match = this.action('Match ' + role + ' with Qwen', 'match',
                'Edit the original dressed render against the matching guide. Change Base seed to try another edit.', role);
            match.disabled = gen.disabled;
            match.textContent = 'Match with Qwen';
            edits.append(match);
            if ('before_' + role in c.view_keys) {
                edits.append(this.action('Undo ' + role + ' edit', 'unmatch', 'Return to the view before the Qwen edit. Your approval stays in effect.', role));
            }
            if (current) {
                const fit = this.action('Fit ' + role + ' to guide', 'fit',
                    'Adjust visible torso widths on this candidate without sampling. Use a straight view on a light background.', role);
                fit.textContent = 'Fit to guide';
                edits.append(fit);
            }
        }
        controls.append(edits);
    }
    body.append(this.note('Replacing the approved front requires a new rear review.'));
    if (c.mode === 'proportions') body.append(this.note('Match with Qwen edits a dressed render using its guide. Fit to guide adjusts widths without sampling. Compare the result before approving.'));
}
