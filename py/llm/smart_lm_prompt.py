# ruff: noqa: N999
"""Collect optional settings, prompts, media and timing for Smart LM Loader."""

from comfy_api.latest import io

from ...core import CATEGORY
from ...core.llm.settings_controls import SETTINGS_TYPES
from ...core.llm.settings_pipe import merge_lm_prompt_pipe


class PipeSmartLmPrompt(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Smart LM Prompt Pipe [RvTools]",
            display_name="Smart LM Prompt Pipe",
            category=CATEGORY.MAIN.value + CATEGORY.PIPE.value,
            description="Collect optional inputs for Smart LM Loader. Connected values override the incoming settings. Missing values use the loader panel.",
            inputs=[
                io.String.Input(
                    "user_prompt",
                    optional=True,
                    force_input=True,
                    tooltip="Text or a prompt list. Merge on the loader adds local guidance. Send lyrics as one complete sheet.",
                ),
                io.String.Input(
                    "system_prompt",
                    optional=True,
                    force_input=True,
                    tooltip="One shared instruction. Nonblank text selects Direct Chat on supported models. Empty text restores task instructions.",
                ),
                io.Custom(SETTINGS_TYPES["loader"]).Input(
                    "pipe_opt",
                    optional=True,
                    tooltip="Optional Smart LM Settings or another prompt pipe. Unconnected fields keep their incoming values.",
                ),
                io.MultiType.Input(
                    "images",
                    [io.Image, io.Video],
                    display_name="Image",
                    optional=True,
                    tooltip="Reference images, or native video. With a separate motion source, images can supply appearance.",
                ),
                io.Video.Input(
                    "video",
                    display_name="Video",
                    optional=True,
                    tooltip="Chronological motion source. Use Video or Frame Source. Audio is ignored.",
                ),
                io.Custom("RVTOOLS_FRAME_SOURCE").Input(
                    "frame_source",
                    optional=True,
                    tooltip="Lazy disk frames from the scene sampler. Only materialized during generation.",
                ),
                io.Int.Input(
                    "seed_input",
                    optional=True,
                    force_input=True,
                    min=0,
                    max=(1 << 64) - 1,
                    tooltip="Used when Local seed is off in Smart LM Loader. Disconnect to use the local seed.",
                ),
                io.String.Input(
                    "srt",
                    optional=True,
                    force_input=True,
                    tooltip="Numbered, clip-relative subtitles for lyric storyboards. Can supply words when lyrics are empty.",
                ),
                io.Float.Input(
                    "duration",
                    optional=True,
                    force_input=True,
                    min=0,
                    max=86400,
                    tooltip="Excerpt duration in seconds, including the instrumental tail.",
                ),
                io.String.Input(
                    "cut_times",
                    optional=True,
                    force_input=True,
                    tooltip="Manual cuts in seconds take priority over subtitle timing. Other tasks pass these times through.",
                ),
                io.Image.Input(
                    "face_image",
                    optional=True,
                    tooltip="Identity portrait for Photo Series, Image Story or Magic Prompt. A single portrait can be shared across scenes.",
                ),
                io.Custom("RVTOOLS_LORA_STACK").Input(
                    "lora_stack",
                    optional=True,
                    tooltip="Overrides local LoRA rows when the loader's LoRA button is on. Only CLIP split strengths apply.",
                ),
                io.Image.Input(
                    "outfit_image",
                    optional=True,
                    tooltip="Clothing photo or flat lay for Photo Series and Image Story. Image supplies the setting and face_image selects the person.",
                ),
                io.Int.Input(
                    "story_clips",
                    optional=True,
                    force_input=True,
                    min=0,
                    tooltip="Override Story clips for tasks that support it. For Photo Series and Image Story, "
                    "0 chooses automatically. Disconnect to inherit the incoming count or loader setting.",
                ),
            ],
            outputs=[io.Custom(SETTINGS_TYPES["loader"]).Output("settings")],
            is_input_list=True,
        )

    @classmethod
    def execute(
        cls,
        user_prompt=None,
        system_prompt=None,
        pipe_opt=None,
        images=None,
        video=None,
        frame_source=None,
        seed_input=None,
        srt=None,
        duration=None,
        cut_times=None,
        face_image=None,
        lora_stack=None,
        outfit_image=None,
        story_clips=None,
    ):
        # is_input_list wraps one stack in a list. A connected empty stack is [[]].
        if isinstance(lora_stack, (tuple, list)) and lora_stack and isinstance(lora_stack[0], (tuple, list)):
            if len(lora_stack) != 1:
                raise ValueError("Supply one LoRA Stack.")
            lora_stack = lora_stack[0]
        inputs = {
            "images": images,
            "video": video,
            "frame_source": frame_source,
            "seed_input": seed_input,
            "srt": srt,
            "duration": duration,
            "cut_times": cut_times,
            "face_image": face_image,
            "lora_stack": lora_stack,
            "outfit_image": outfit_image,
        }
        return io.NodeOutput(
            merge_lm_prompt_pipe(pipe_opt, user_prompt, system_prompt, story_clips=story_clips, **inputs)
        )
