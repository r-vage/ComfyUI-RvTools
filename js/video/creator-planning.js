/** Render-family controls share the editor's undo history and versioned document. */
import { element as el } from '../panels/panel-controls.js';
import { openH3TemplateEditor } from './h3-guidance-template.js';
import { button, describe } from './creator-help.js';
import { videoSize } from './creator-sizing.js';

function chooseModel(form, spec) {
    const select = el('select');
    for (const model of Object.keys(spec.fps)) select.add(new Option(model, model));
    select.value = form.config.planning.model;
    select.setAttribute('aria-label', 'Render family');
    describe(select, 'Choose the planning rules and frame rate for your model. Native Wan can also load files directly in Studio.');
    select.onchange = () => form.edit(state => {
        const c = state.config;
        const defaults = form.controller.spec.shotSeconds;
        if (defaults && !c.shots.length && c.duration === defaults[c.planning.model]) {
            c.duration = defaults[select.value];
        }
        c.planning.model = select.value;
        c.video.motion = !!spec.guides[select.value];
        delete c.fps;
        delete c.parts;
    });
    return select;
}

function lockRunControls(form, container) {
    if (!form.config.run) return;
    for (const input of container.querySelectorAll('input,select,button')) {
        if (input.closest('.ct-reference-fit, .ct-opening-option, .ct-wan-models')) continue;
        input.disabled = true;
        describe(input, form.config.studio
            ? 'Locked while the cut has rendered parts. Choose Reset timeline → Clear takes only to keep the shots and unlock settings, or branch the project.'
            : 'This setting comes from the saved run. Select New run and New project to change it.');
    }
}

export function motionAudioMode(form) {
    const { planning } = form.config;
    const { audioModels, audioModes } = form.controller.spec.planning;
    if (!audioModels.includes(planning.model)) return null;
    const field = form.choice(planning.motion[planning.model], 'audio_mode', 'Audio mode', audioModes);
    // Studio places this beside the soundtrack, which can still be changed on a saved cut.
    if (form.config.studio) lockRunControls(form, field);
    return field;
}

export function h3TemplateButton(form) {
    const name = form.config.studio ? 'H3 generation template' : 'Edit H3 prompt template';
    return button(name, 'Review the shared instructions for new H3 video-to-video renders. Saved runs keep their own copy.', () => {
        if (!form.template?.open) {
            form.template = openH3TemplateEditor(form.controller.node, form.config.planning.motion['H3 video to video']);
        }
    });
}

const motionLength = (form, motion) => form.number(motion, 'part_seconds', 'Max part (s)', .05, .05,
    form.config.planning.model === 'Wan 2.2 5B Depth' ? 15 : 60);

function motionControls(form, spec, model) {
    const motion = form.config.planning.motion[model], row = el('div', 'ct-line');
    const h3 = model === 'H3 video to video';
    const reference = h3 && ['Automatic', 'Reference footage', 'Motion outlines'].includes(motion.guide);
    const studio = form.config.studio;
    row.append(form.choice(motion, 'guide', 'Guide', spec.guides[model]));
    if (studio) {
        if (model === 'WAN SCAIL Preview') {
            if (motion.guide !== 'Prepared control video' && !(form.config.prepared?.guide && !form.config.prepared.guide.key)) {
                row.append(form.choice(motion, 'scail_pose', 'Pose rendering', spec.scailPoses,
                    'NLF draws the 3D body. ViTPose can add face and hand keypoints, or align one performer to the assigned picture. Build the timeline before preparing aligned poses.'));
            }
            row.append(form.choice(motion, 'scail_vision', 'CLIP Vision', ['Disabled', ...spec.wanVision],
                'Optionally encode each shot’s starting picture with CLIP Vision H in addition to the VAE reference.'),
                form.number(motion, 'pose_start', 'Pose start', 0, .01, 1, 'Fraction of denoising when the pose begins to guide the model. Zero starts immediately.'),
                form.number(motion, 'pose_end', 'Pose end', 0, .01, 1, 'Fraction of denoising when pose control stops. One keeps it active through the last step.'),
                el('span', 'ct-hint', 'Use an NLF pose render for supplied controls. Start and end are fractions of sampling, independent of shot duration.'));
        } else if (model === 'WAN VACE') {
            row.append(form.choice(motion, 'reference_mode', 'Image guidance', spec.vaceReferences,
                'Reference only guides appearance. Frame modes anchor the start or both ends of each shot. The + reference modes also guide appearance across technical splits.'));
        } else if (model === 'Wan 2.2 5B Depth') {
            row.append(form.choice(motion, 'depth_model', 'Depth ControlNet', spec.depthModels,
                'Choose the Wan 2.2 TI2V 5B depth weights in models/controlnet. Automatic looks for one matching file.'),
                form.number(motion, 'depth_stride', 'Block interval', 1, 1, 8,
                    'Apply the depth residuals at this interval in the transformer. Start with every third block.'),
                el('span', 'ct-hint', 'Use Depth Anything V2 on footage or supply a depth map video. Requires WanVideoWrapper and the native Wan 2.2 5B model.'));
        }
        const c = form.config;
        const rates = new Set((c.original_media ?? c.media).filter(m => m.kind === 'video' && !m.missing && m.source_fps)
            .map(m => m.source_fps));
        const fps = spec.fps[model];
        const source = rates.size ? [...rates].join(' / ') + ' fps → ' : '';
        const supplied = c.prepared?.guide && !c.prepared.guide.key && c.preprocess?.prepare_guide;
        const reference = motion.guide === 'Reference footage' ||
            (motion.guide === 'Automatic' && c.prepared?.guide?.mode === 'Reference footage');
        if (c.run && c.run.source_guidance?.match_fps == null) {
            row.append(el('span', 'ct-hint', 'Saved motion · ' + fps + ' fps. Branch the project to match the original footage.'));
        } else if (motion.guide === 'Prepared control video' || (supplied && !reference)) {
            row.append(el('span', 'ct-hint', 'Use a guide at ' + fps + ' fps. Supplied controls keep their original pixels.'));
        } else {
            row.append(form.check(motion, 'match_fps', 'Match motion fps',
                'Use optical flow on RGB footage before extracting the guide. Reuse matching copies from the project or prepare them automatically before rendering. Turn off to sample whole frames.', true));
            row.append(el('span', 'ct-hint', source + fps + ' fps · ' +
                (motion.match_fps === false ? 'Use whole source frames' : 'Interpolate between source frames when needed')));
        }
    }
    if (!studio) row.append(motionLength(form, motion));
    if (!reference) row.append(form.number(motion, 'strength', 'Strength', .01, .01, 10));
    const audio = !studio && motionAudioMode(form);
    if (audio) row.append(audio);
    if (h3) {
        if (!reference) row.append(form.choice(motion, 'h3_patch', 'Control patch', spec.patches));
        if (!studio) row.append(h3TemplateButton(form));
    }
    if (model === 'LTX Union Control') row.append(form.choice(motion, 'ltx_lora', 'Control LoRA', spec.loras));
    return form.section('Source motion', row, studio
        ? 'Choose how footage guides motion. Set up processing in Guide preparation below or supply a finished guide in Media library.'
        : 'Use the trimmed footage for motion. Optional processed footage connects to Video Loop Start.');
}

function wanModels(form, spec, wan, mode) {
    const sampler = form.config.studio.sampler;
    const [connected, ...files] = spec.wanModels;
    const controls = el('div', 'ct-stack ct-wan-models');
    const prefer = part => [connected, ...files.filter(f => f.toLowerCase().includes(part)),
        ...files.filter(f => !f.toLowerCase().includes(part))];
    controls.append(form.choice(sampler, 'wan_model', wan.dual ? 'High-noise model' : 'Model 1',
        wan.dual ? prefer('high') : spec.wanModels,
        'Use model_pipe and its optional patched_model. Choosing a file here skips both connections and loads the encoder and VAE below.'));
    if (wan.dual) controls.append(form.choice(sampler, 'wan_low', 'Low-noise model', prefer('low'),
        'Use model_2_pipe and its optional patched_model_2. Choosing a file here skips both LOW connections, including their LoRAs.'));
    if (sampler.wan_model !== connected) {
        controls.append(
            form.choice(sampler, 'wan_clip', 'Text encoder', spec.wanClips,
                'Select UMT5 XXL for the internal Wan model. Both stages use this encoder.'),
            form.choice(sampler, wan.vae, 'Video VAE', spec.wanVaes,
                'Use the Wan 2.2 VAE for TI2V 5B and the Wan 2.1 VAE for 14B models.')
        );
    }
    const hint = wan.dual ? 'Use a matching ' + (mode === 'Text to video' ? 'T2V' : 'I2V') + ' pair. ' : '';
    controls.append(el('span', 'ct-hint', hint + 'Choosing a model file skips its connected loader and patches.'));
    return controls;
}

export function generation(form, page) {
    const { planning: spec } = form.controller.spec;
    const { planning, run, studio } = form.config;
    const box = el('div', 'ct-stack ct-generation'), row = el('div', 'ct-line');
    const model = planning.model, h3 = model.includes('H3'), guided = !!spec.guides[model];
    const wan = spec.wanFamilies?.[model];
    if (page === 'Settings') {
        row.className = 'ct-card';
        row.append(el('strong', 'ct-title', 'Render family'), chooseModel(form, spec));
        const size = videoSize(form);
        size.className = 'ct-card ct-size';
        box.append(row, size);
        row.append(el('span', 'ct-rate', spec.fps[model] + ' fps'));
        if (h3 && !guided) row.append(form.choice(planning, 'guidance', 'Image guidance', spec.guidance));
        if (studio && h3 && !guided && planning.guidance === 'First and last') {
            row.append(el('span', 'ct-hint', form.config.image_assignment === 'Per source clip'
                ? 'Choose In order at scene cuts under Image assignment to use a separate closing picture.'
                : 'Two pictures make one shot. Use + Last beside a start or let the next reference close the shot. Last frame in Shot prompt overrides the pair.'));
        }
        if (wan) {
            const mode = planning[wan.mode];
            row.append(form.choice(planning, wan.mode, 'Wan guidance', Object.keys(wan.schedules),
                'Generate from text or an assigned first picture. For first and last, set the destination in Shot prompt.'));
            if (wan.vision && mode !== 'Text to video') {
                row.append(form.choice(planning, 'wan_vision', 'CLIP Vision H', spec.wanVision,
                    'Wan 2.1 encodes each endpoint with this vision model from models/clip_vision.'));
            }
            row.append(wanModels(form, spec, wan, mode));
            if (mode === 'First and last') row.append(el('span', 'ct-hint',
                'Use + Last in Images for a separate end, or use the next reference. Last frame in Shot prompt overrides the pair.'));
        }
        if (model === 'Native LTX 2.5') {
            row.append(form.choice(planning, 'ltx_mode', 'LTX guidance', spec.ltxModes,
                'Generate from text, start from the assigned picture, or guide both ends of each shot.'));
            if (planning.ltx_mode === 'First and last') {
                row.append(el('span', 'ct-hint', 'Each pair uses a single pass. Use + Last in Images or the next reference. Last frame in Shot prompt overrides the pair.'));
            } else {
                row.append(form.check(planning, 'ltx_upscale', '2× spatial upscale',
                    'Start at half size and refine the upscaled video with the same audio. Disable for one full-size pass.'));
                if (planning.ltx_upscale) row.append(form.choice(planning, 'ltx_upscaler', 'Spatial model',
                    spec.ltxUpscalers, 'Select the LTX 2.5 spatial ×2 model in models/latent_upscale_models.'));
            }
            row.append(el('span', 'ct-hint', 'LTX generates sound with the video. A selected soundtrack replaces it at output.'));
        }
        if (h3 && !studio) row.append(form.choice(planning, 'shot_mode', 'H3 shots', spec.shotModes));
        if (run) row.append(el('span', 'ct-hint', 'Using saved render settings'));
        else if (!wan) row.append(el('span', 'ct-hint', 'Choose the matching preset on Smart Model Loader.'));
    } else if (page === 'Motion') {
        box.append(motionControls(form, spec, model));
    } else {
        const extra = el('div', 'ct-line');
        const warmup = studio ? el('div', 'ct-line') : extra;
        const studioH3Video = studio && model === 'H3 video to video';
        const talk = studio && model === 'WAN InfiniteTalk';
        const savedTalk = talk && run && !run.wan_overlap_in_warmup;
        // Hundredths allow every frame count at 24 and 25 fps.
        const warmupStep = studioH3Video || talk ? .01 : .1;
        if (studio && guided) extra.append(motionLength(form, planning.motion[model]));
        if (h3) {
            extra.append(form.number(planning, 'h3_capacity', 'H3 capacity', 124, 17, 362));
            if (studio) extra.append(form.choice(planning, 'shot_mode', 'H3 shots', spec.shotModes));
            warmup.append(form.number(planning, 'opening_warmup', 'Opening warmup (s)', 0, warmupStep, 10));
            const firstFrame = planning.guidance === 'First frame';
            const longest = Math.max(planning.opening_warmup, firstFrame ? planning.warmup : 0);
            if (model === 'H3 lip-sync' && Math.round(longest * spec.fps[model]) >= 3) {
                const guide = form.check(form.config, 'guide_opening', 'Guide opening early',
                    (firstFrame
                        ? 'Ask H3 to cut from the picture to the shot’s framing and pose during each fresh warmup. Continuations keep their motion. '
                        : 'Ask H3 to establish the opening pose and framing during the first warmup. ') +
                    'The cue falls one third into warmup, up to 1 s. Timed sequences and part overrides keep their own instructions. Changing this restarts a saved run at part 1.');
                guide.classList.add('ct-opening-option');
                warmup.append(guide);
            }
            if (!guided && planning.opening_warmup > 0) {
                const flash = form.check(form.config, 'remove_opening_flash', 'Remove opening flash',
                    'If the first 1–6 frames still match the input after warmup and then jump, hold the first settled frame over them. Audio and shot times stay fixed. Changing this restarts a saved run at part 1.', true);
                flash.classList.add('ct-opening-option');
                warmup.append(flash);
            }
            if (planning.shot_mode === 'Group timed shots') {
                extra.append(form.number(planning, 'max_group_seconds', 'Max group (s)', .05, .01, 15));
            }
        }
        const nativeClip = model === 'Native LTX 2.5' || wan;
        const groupClips = nativeClip && planning[wan?.mode ?? 'ltx_mode'] !== 'First and last';
        if (nativeClip) {
            const limit = form.number(planning, wan ? 'wan_seconds' : 'ltx_seconds', 'Max part (s)', 1, 1, 15);
            describe(limit.querySelector('input'), 'Set 1–15 seconds per render. This also limits automatic shots built from video. Longer shots split into balanced parts. Each image continuation starts from the preceding part’s final frame.');
            extra.append(limit);
            if (groupClips) {
                extra.append(form.choice(planning, 'shot_mode', wan ? 'Wan shots' : 'LTX shots', spec.shotModes,
                    'Group timed prompts up to the part limit. A different first picture or a picture transition starts a new part.'));
            }
        }
        if (model.startsWith('WAN')) extra.append(form.number(planning, 'wan_context', 'WAN context', 5, 4, 4097));
        if (model === 'WAN InfiniteTalk') {
            const overlap = form.number(planning, 'wan_overlap', 'WAN overlap', 1, 1, 33);
            if (talk) describe(overlap.querySelector('input'),
                'Frames reserved inside WAN context. Continue motion and splits within a shot use the last visible frames. A fresh shot uses its assigned picture. Short histories can reduce the overlap.');
            extra.append(overlap);
        }
        if (h3 || model === 'WAN InfiniteTalk') {
            const later = form.number(planning, 'warmup', 'Later warmup (s)', 0, warmupStep, 10);
            if (studioH3Video) describe(later.querySelector('input'),
                'H3 rounds warmup plus visible frames up to a supported render length. At 24 fps, 10 visible seconds and 2.25 s of warmup fit 294 frames exactly. Check Render → Part timings → Render summary for end padding.');
            if (talk) describe(later.querySelector('input'),
                'Fresh shots at 25 fps count overlap toward warmup. With 1 s and 9 overlap frames, Studio generates 16 extra hidden frames. Zero keeps only the overlap. Continue motion always uses just the rendered overlap.');
            warmup.append(later);
            if (studio && h3 && !studioH3Video && planning.guidance !== 'First and last') {
                warmup.append(form.check(planning, 'h3_anti_drift', 'H3 anti-drift',
                    'Anchor Protection and Keystone Attention help keep lighting and appearance stable over many parts. Each protected join uses 39 hidden frames instead of the usual guide. Adds compute and project storage. A change of pose may jump.'));
                if (planning.h3_anti_drift) warmup.append(el('span', 'ct-hint',
                    'Applies to splits and continued motion with the same reference. New shot resets the anchor. Parts shorter than 39 frames supply the usual guide.'));
            }
            if (talk) warmup.append(el('span', 'ct-hint', savedTalk
                ? 'This run keeps its original overlap and warmup. Branch the project to use the new timing and Continue motion.'
                : 'WAN context includes overlap and warmup. Continue motion uses only the rendered overlap. After Calculate parts, check Render → Part timings for frame counts.'));
        }
        if (studioH3Video && (!run || run.source_guidance?.source_warmup != null)) {
            warmup.append(form.check(planning.motion[model], 'source_warmup', 'Use preceding source motion',
                'At automatic splits, follow source motion and guide the end of warmup with the last 1, 5 or 22 visible frames of the selected take. The assigned image stays active. Cuts and reference changes reset motion. Turn off to hold the incoming pose.', true));
        }
        if (studio && (h3 || groupClips) && planning.shot_mode === 'Group timed shots' && form.config.transition?.motion === 'new') {
            extra.append(el('span', 'ct-hint',
                'New shot keeps cuts separate. To group compatible shots, choose Automatic under Timeline → Transitions → Motion.'));
        }
        const title = h3 || groupClips ? 'Part limits & grouping' : 'Part limits';
        box.append(form.section(studio ? title : 'Advanced planning', extra,
            wan ? 'Wan renders 4n + 1 frames at ' + spec.fps[model] + ' fps. Each part keeps its edited duration.'
                : model === 'Native LTX 2.5' ? 'LTX renders 8n + 1 frames at 24 fps. Each part keeps its exact edited duration.'
                : studio && !h3 ? 'Limit each render to fit the model. Longer shots can span several parts.'
                : 'Control render capacity, grouping and hidden warmup. These settings preserve the edited duration.'));
        if (studio && warmup.childElementCount) box.append(form.section('Warmup', warmup,
            'Generate extra frames before the visible action. Warmup uses part capacity and keeps the final cut duration unchanged.'));
    }
    lockRunControls(form, box);
    if (page === 'Motion' && !studio) box.append(form.link('Sources','Guide','Prepare motion guide →'));
    if (page === 'Settings' && guided) row.append(studio
        ? form.link('Sources', 'Motion', 'Motion control →')
        : form.link('Render', 'Motion', 'Source motion →'));
    return box;
}

export function renderSummary(form) {
    const { frames, report, fps } = form.ui;
    const parts = form.config.parts ?? [];
    const text = el('div', 'ct-saved', report);
    const summary = form.section('Render summary', text, 'Open the planning report. Calculate parts again after editing.');
    summary.classList.add('ct-summary');
    const labels = [form.config.planning.model, Number((frames / fps).toFixed(3)) + ' s',
        frames + ' frames', fps + ' fps', parts.length === 1 ? '1 part' : parts.length + ' parts'];
    const restart = form.config.run?.restart;
    if (restart) labels.push('Regenerate from part ' + restart);
    summary.firstElementChild.append(el('span', 'ct-summary-info', labels.join('  ·  ')));
    return summary;
}
