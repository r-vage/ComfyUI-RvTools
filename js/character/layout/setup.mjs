import { button } from '../../video/creator-help.js';
import { box, section, text } from './controls.mjs';

export function project(body) {
    const c = this.config, m = this.gallery;
    body.append(box('stats', ...[[c.revision,'Revision'],[m.numbers.length,'Takes'],[m.all.length,'Images'],
        [m.output.size,'Picked']].map(([value,label]) => box('stat',text(value),text(label,'muted')))));
    const save = this.action('Save', 'save', 'Save edits and refresh the source, approval and take folders. Face previews stay temporary.');
    save.className = 'accent';
    const controls = section('Project',this.text(c, 'name', 'Project name', 'New Run uses this name for the project folder. Renaming a saved project keeps its original path.'),
        this.line(this.action('New Run', 'new', 'Start a new project with connected references. Preserve existing saved runs.'),
            this.action('Load Run', 'list', 'Browse editable checkpoints without running the model.'),save));
    if (this.runs?.length) {
        const row = this.selectedRun;
        const projects = this.runs.map(r => [r.run, r.name + ' · ' + r.run]);
        controls.append(this.choice({run:row.run}, 'run', 'Saved run', projects, 'Select a run under the output directory.', value => {
            this.selectedRun = this.runs.find(r => r.run === value); this.revision = 0;
        }), this.number(this, 'revision', 'Revision · 0 opens latest (' + row.revision + ')', 0, row.revision),
        button('Open revision', 'Open the project without resampling. Saving an earlier revision creates a new head.',
            () => this.run('load', {run:row.run, revision:this.revision})));
    }
    if (!c.run) controls.append(this.note('Choose New Run or upload a reference to start a project.'));
    const resolution = section('Resolution');
    this.resolution(resolution);
    body.append(controls, resolution);
    if (c.run) body.append(section('Project folder',text(c.run,'path muted'),
        this.note('Connect refined_path from Studio Outputs to Generation Data → output_path to save finished images beside the takes in refined/.')));
    if (m.all.some(t => t.old_number)) body.append(this.note('Earlier takes were recovered from revisions. Save organizes unedited exports into numbered take folders.'));
    if (c.model.model_name) body.append(this.note('Last render · ' + c.model.model_name + ' · ' + c.model.vae_name));
    const recipe = c.model.loader;
    if (recipe) body.append(this.note('Text encoder · ' + recipe.clip.join(', ') + (recipe.loras?.length ? ' · LoRA ' + recipe.loras.join(', ') : '')));
}

export function scene(body) {
    const c = this.config;
    body.append(this.choice(c, 'scene_mode', 'Scene source', this.spec.choices.scene_mode,
        'Use a written setting, describe an image or composite onto the cropped original.', value => {
            this.drawing = value === 'masked';
            this.showReference = value !== 'prompt' && !!c.sources.scene;
            this.current = c.sources.scene;
        }));
    if (c.scene_mode === 'describe') {
        const describe = this.action('Describe scene', 'describe', 'Use Smart LM to draft an environment description for review.', 'draft');
        describe.className = 'accent';
        describe.disabled = !c.sources.scene;
        body.append(box('pair', this.source('scene'), this.language('scene')), describe, this.inspectButton('scene'));
        if (c.scene_draft != null) {
            body.append(section('Scene draft',this.text(c,'scene_draft','Description','Review the draft before replacing your environment.',4),
                button('Use description','Use the reviewed Smart LM text as the environment.', () => this.edit(() => {
                    c.scene = c.scene_draft;
                    delete c.scene_draft;
                }))));
        }
    }
    if (c.scene_mode === 'masked') body.append(box('pair', this.source('scene'),
        box('stack', text('Scene placement','heading'),this.inspectButton('scene'),
            button('Edit framing', 'Show the source crop and draw directly on it.', () => this.inspect(c.sources.scene, true)))));
    body.append(section('Scene', this.text(c, 'scene', 'Environment', c.scene_mode === 'masked'
        ? 'Describe the lighting and perspective of the original scene.'
        : 'Set the background for every shot. Named props stay in this setting. Try “plain white background” for a studio backdrop.', 5)));
    if (c.scene_mode === 'masked') this.placement(body);
}
