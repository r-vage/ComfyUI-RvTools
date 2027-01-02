/** Pose references build a plan. Blue checks edit it and green checks choose rendered output. */
import { element as el } from '../panels/panel-controls.js';
import { button } from '../video/creator-help.js';
import { action, box, image, num, section, seedRow, text } from './layout/controls.mjs';
import { shotTile } from './layout/preview.mjs';

function referenceGrid(form) {
    const refs = form.config.sources.poses ?? [];
    const grid = box('references');
    for (const [i,file] of refs.entries()) {
        const view = action('', () => form.inspect(file), 'thumb', 'Pose reference ' + (i + 1));
        view.append(image(form.url(file,true)),text(num(i + 1)));
        const remove = action('×', () => form.edit(() => {
            refs.splice(i,1);
            if (form.current === file) { form.current = null; form.showReference = false; }
        }), 'check', 'Remove reference ' + (i + 1));
        grid.append(box('tile',view,remove));
    }
    if (refs.length < 100) grid.append(form.source('poses'));
    return section('References · ' + refs.length, grid, form.note('Add one or several images at a time. Each image starts a separate shot.'));
}

function editPose(form, body) {
    const {config:c,shot} = form;
    if (!shot) return;
    const index = c.shots.indexOf(shot);
    const choose = form.choice({id:shot.id},'id','Edit shot', c.shots.map((s,i) =>
        [s.id,num(i + 1) + ' · ' + (s.prompt || s.draft || 'Pose reference').slice(0,65)]), 'Review a direction or attach a reference.', id => {
        form.editor.shot = id;
        form.current = form.shot.reference;
        form.showReference = !!form.current;
    });
    const move = offset => {
        const control = button(offset === 1 ? '→' : '←', 'Move the shot with its seed, reference and takes.', () => form.edit(() => {
            c.shots.splice(index, 1); c.shots.splice(index + offset, 0, shot);
        }),offset === 1 ? 'Move shot later' : 'Move shot earlier');
        control.disabled = !c.shots[index + offset];
        return control;
    };
    const input = el('input'); input.type = 'file'; input.accept = 'image/*'; input.hidden = true;
    input.setAttribute('aria-label','Shot reference file');
    input.onchange = () => form.upload([...input.files], 'shot');
    const attach = button(shot.reference ? 'Replace pose reference' : 'Attach pose reference',
        'Assign one picture to this shot. Keep the approved direction, seed and previous takes.', () => input.click());
    form.drop(attach, 'shot');
    const edit = section('Directions · ' + c.shots.length,choose,
        box('row',move(-1),move(1),form.toggle(shot,'selected','Include shot','Include this shot in the generation selection.')),
        form.text(shot,'prompt','Accepted direction','The pose and framing for this shot.',4),seedRow(form,shot),attach,input);
    if (shot.reference) {
        if (c.source !== 'references') edit.append(form.language('poses'));
        edit.append(form.line(action('View reference', () => form.inspect(shot.reference)),
            form.action('Analyze this pose', 'analyze', 'Replace this draft only. Keep the accepted direction unchanged.', shot.id)));
    }
    if (shot.draft) edit.append(button('Apply draft','Use this shot’s draft as the direction.',() => form.edit(() => {
        shot.prompt = shot.draft;
    })));
    edit.append(action('Open generation', () => form.open('Generation'),'accent'));
    body.append(edit);
}

export function poses(body) {
    const c = this.config;
    body.append(this.choice(c, 'source', 'Pose source', this.spec.choices.source,
        'Only the chosen source builds shots. Editing a reviewed direction never invokes Smart LM.'));
    const plan = section('Shot plan');
    if (['single','series'].includes(c.source)) plan.append(this.text(c, 'single', c.source === 'series' ? 'Series brief' : 'Direction',
        'Describe the action, camera angle and framing.', 4));
    if (['manual','series'].includes(c.source)) plan.append(this.text(c, 'manual', c.source === 'series' ? 'Optional ordered cues' : 'Directions',
        'One direction per nonempty line. Photo Series uses this list when supplied, otherwise the series brief.', 6));
    if (['series','planner'].includes(c.source)) plan.append(this.number(c, 'count', 'Shots', 1, 100, 1,
        c.source === 'planner' ? 'Plan 1–100 shots. The planner cycles through matching poses and expressions to fill the list.' : ''));
    if (c.source === 'planner') plan.append(
        this.choice(c, 'body', 'Body position', this.spec.choices.body, 'Choose a posture within the selected pose category.'),
        this.choice(c, 'pose_category', 'Pose category', this.spec.choices.pose_category, 'Choose a group of poses from the Shot Planner library.'),
        this.choice(c, 'distance', 'Framing', this.spec.choices.distance, 'Choose a camera distance or balance all three.'),
        this.choice(c, 'expression', 'Expression', this.spec.choices.expression,
            'Random varies expressions across shots. Choose one expression for every shot or Off to leave it unspecified.'));
    if (c.source === 'series') plan.append(this.language('series'));
    if (c.source === 'references') {
        const n = c.sources.poses?.length ?? 0;
        const describe = this.action('Describe ' + n + (n === 1 ? ' pose' : ' poses'), 'plan',
            'Build one shot per reference and run Smart LM on each image separately. Review drafts before applying them.', 'describe');
        describe.disabled = !n;
        describe.className = 'accent';
        const references = referenceGrid(this);
        const chat = this.language('poses');
        const instruction = el('details');
        instruction.append(el('summary','','Direct Chat instruction'),this.text(c,'instruction','Instruction',
            'The original I2PSave note is sent as one instruction with each picture.',6),
        button('Reset instruction','Restore the original I2PSave instructions.',() => this.edit(() => { c.instruction = this.spec.instruction; })));
        chat.append(instruction, describe);
        if (c.shots.some(s => s.reference)) chat.append(this.action('Analyze selected poses', 'analyze',
            'Run Direct Chat on each selected shot with a reference, keeping the plan.'));
        references.append(chat);
        body.append(references);
    }
    const build = this.action('Build shots','plan','Create directions without generating pictures. Earlier takes stay available by position.');
    build.className = c.source === 'references' ? '' : 'accent';
    plan.append(seedRow(this),this.choice(c,'policy','Seed policy',this.spec.choices.policy,
        'Automatic shares a seed for Single and Photo Series. Other sources use individual seeds.'),build);
    body.append(plan);
    if (c.shots.some(s => s.draft)) {
        const drafts = section('Review drafts');
        const apply = selected => this.edit(({editor}) => {
            for (const shot of c.shots) if ((!selected || shot.selected) && shot.draft.trim()) shot.prompt = shot.draft;
            editor.focus = 'Generation'; editor.plan = true;
            this.showReference = false;
        });
        drafts.append(this.line(action('Use ' + c.shots.filter(s => s.draft).length + ' directions', () => apply(false),'accent'),
            action('Apply selected drafts', () => apply(true))));
        c.shots.forEach((row,i) => {
            const field = this.text(row,'draft','Draft ' + (i+1),'Review this draft against its reference.',3);
            const view = row.reference && action(num(i+1),() => this.inspect(row.reference),'','Inspect pose ' + (i+1));
            drafts.append(box('row draft',view,field));
        });
        body.append(drafts);
    }
    editPose(this,body);
}

function selection(form,body) {
    const {config:c, gallery:m, editor} = form;
    const active = m.current && !editor.plan ? m.current : null;
    const current = active ? active.row : form.shot;
    const count = c.shots.filter(row => row.selected).length;
    const block = section(active ? 'Regenerate from take ' + num(m.number) : 'Generate shots');
    const source = row => {
        const last = row.takes.at(-1);
        return row.source_revision ?? (last?.shot_id && last.shot_id !== row.id ? null : last?.revision);
    };
    const marked = item => item.row?.selected && source(item.row) === item.revision;
    const mark = (item, value) => {
        const row = item.row;
        if (!row) return;
        if (value && !marked(item)) {
            if (source(row) !== item.revision) {
                // Older projects saved only the composed prompt. Never feed that whole prompt back as a direction.
                row.prompt = item.direction ?? row.prompt;
                row.seed = item.seed;
                if (editor.seeds) delete editor.seeds[row.id];
            }
            row.source_revision = item.revision;
        }
        row.selected = value;
    };
    const toggle = item => form.edit(() => {
        mark(item,!marked(item));
        editor.completion = item.revision;
        editor.shot = item.row.id;
        form.compare = false;
    });
    const all = value => form.edit(() => { for (const row of c.shots) row.selected = value; });
    const controls = box('row choose');
    if (active) {
        const mode = box('switch', ...['Numbers','Images'].map((name,i) => action(name,() => form.edit(() => {
            editor.images = !!i;
        }),'',name,!!editor.images === !!i)));
        controls.append(mode,box('grow'),action('Select take', () => form.edit(() => {
            for (const item of m.rows) mark(item,true);
        })),action('Clear', () => all(false),'quiet','Clear regeneration'));
    }
    const slots = box(m.imagesOnLeft ? 'redo-images' : 'slots');
    if (active) {
        for (const item of m.rows) {
            const tile = m.imagesOnLeft ? shotTile(form,item,!!marked(item),toggle,'Regenerate')
                : action(num(item.slot), () => toggle(item), item === active ? 'focused' : '',
                    'Regenerate shot ' + item.slot, !!marked(item));
            if (!item.row && !m.imagesOnLeft) tile.disabled = true;
            slots.append(tile);
        }
    } else {
        c.shots.forEach((row,i) => slots.append(action(num(i+1), () => form.edit(() => {
            editor.shot = row.id;
            row.selected = !row.selected;
        }), row === current ? 'focused' : '', 'Generate shot ' + (i+1),row.selected)));
    }
    const actions = box('row choose');
    if (m.current) actions.append(action(active ? 'Edit plan' : 'Take ' + num(m.number),() => form.edit(() => {
        editor.plan = !!active;
    }),'','Switch between the plan and the current take'));
    if (!active) actions.append(action('Select all', () => all(true)), action('Select none', () => all(false)));
    actions.append(box('grow'),form.note(count + ' of ' + c.shots.length + ' selected'));
    const chips = box('chips');
    for (const item of m.all) {
        if (!active || !marked(item) || item.number === m.number) continue;
        chips.append(action('T' + num(item.number) + ' · ' + num(item.slot) + ' ×',
            () => form.edit(() => { item.row.selected = false; }),'chip','Remove shot ' + item.slot + ' from regeneration'));
    }
    if (active) block.append(controls);
    block.append(slots,actions,form.note('Blue marks choose shots to generate. Green checks in the gallery choose output.'),chips);
    body.append(block);
    if (!current) {
        body.append(form.note('This position is outside the current plan. You can still pick the image for output.'));
        return;
    }
    const index = c.shots.indexOf(current);
    const edit = section('Shot ' + num(active ? active.slot : index+1) + (active ? ' · Take ' + num(active.number) : ''));
    if (!active && c.shots.length > 1) edit.append(form.choice({id:current.id},'id','Edit shot',
        c.shots.map((row,i) => [row.id,'Shot ' + num(i+1)]),'Open a direction without changing selection.',id => { editor.shot = id; }));
    if (active) {
        const details = el('details');
        details.append(el('summary','','Saved prompt'),form.note(active.prompt));
        edit.append(details);
        if (source(current) !== active.revision) {
            // Browsing another version must never silently replace a pending edit.
            edit.append(text(active.direction ?? current.prompt,'path'),text('Seed ' + active.seed,'muted mono'),
                form.note(active.direction != null ? 'Mark this shot to edit its saved direction and seed in the plan.'
                    : 'This older take has no separate direction. Mark it to reuse its seed with the plan’s direction.'),
                action('Mark for regeneration', () => toggle(active),'accent'));
            body.append(edit);
            return;
        }
    }
    edit.append(form.text(current,'prompt','Shot direction','Edit the direction for the next render. Saved prompts stay unchanged.',4),
        seedRow(form,current),active
            ? action(marked(active) ? '✓ Marked for regeneration' : 'Mark for regeneration',
                () => toggle(active),'accent','Mark for regeneration',!!marked(active))
            : form.toggle(current,'selected','Include shot','Include this shot in the next take.'));
    if (active) edit.append(form.action('Regenerate shot','retake',
        'Start a new take for just this shot using the direction and seed above.',current.id));
    body.append(edit);
}

export function generation(body) {
    const c = this.config, s = c.sampler;
    const remaining = Object.keys(c.pending_take ?? {}).length;
    if (remaining) body.append(this.note('Take ' + (c.pending_take_number ?? c.take_number) + ' · ' + remaining + ' unfinished. Resume to continue this take.'));
    if (c.shots.length) selection(this,body);
    else body.append(action('Build your first shots in Poses', () => this.open('Poses'),'accent'));
    const sampling = section('Sampling',this.line(
        this.toggle(s, 'inherit', 'Use loader sampler', 'Use sampler settings from Smart Model Loader when available.'),
        this.toggle(s, 'tiled', 'Tiled VAE', 'Decode the image in tiles to reduce peak memory.'),
        this.toggle(this.editor, 'livePreview', 'Live preview',
            'Show sampler frames for references and shots. Choose Latent2RGB or TAESD in ComfyUI’s Preview method setting.', true)));
    if (!s.inherit) sampling.append(this.line(this.number(s, 'steps', 'Steps', 1, 1000), this.number(s, 'cfg', 'CFG', 0, 100, .1),
        this.number(s, 'denoise', 'Denoise', .001, 1, .001)),
    this.choice(s, 'sampler_name', 'Sampler', this.spec.samplers, 'Sampler for Qwen reference and pose generation.'),
    this.choice(s, 'scheduler', 'Scheduler', this.spec.schedulers, 'Noise schedule for the current model.'));
    const params = c.model.sampler;
    if (params) {
        const values = [params.sampler_name, params.scheduler, params.steps + ' steps', 'CFG ' + params.cfg];
        if (params.denoise != null) values.push('Denoise ' + Math.round(params.denoise * 1000) / 1000);
        if (params.edit_silhouette) values.push('Edit silhouette');
        sampling.append(this.note('Last render · ' + values.join(' · ')));
    }
    if (c.mode === 'description') sampling.append(this.note(c.body_description?.trim()
        ? 'Body description · ' + c.body_description.trim() : 'Enter a body description in Proportions before generating.'));
    sampling.append(this.text(s,'negative','Negative prompt','Exclusions for all reference and pose renders.',2),
        this.note(c.mode === 'proportions' || (c.mode === 'description' && this.viewCount === 2)
            ? '1 Canvas or scene · 2 Front · 3 Face · 4 Rear' : '1 Canvas or scene · 2 Face · 3 Outfit'));
    body.append(sampling);
}
