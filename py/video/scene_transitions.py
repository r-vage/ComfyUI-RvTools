from comfy_api.latest import io

from ...core import CATEGORY
from ...core.video.video_transitions import render_scene_transitions

_CATEGORY = CATEGORY.MAIN.value + CATEGORY.VIDEO_SCENE.value


class VideoApplySceneTransitions(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Apply Video Timeline Transitions [RvTools]", display_name="Apply Video Timeline Transitions",
            category=_CATEGORY, description="Apply the planned picture transitions to the assembled or loaded output.",
            inputs=[io.AnyType.Input("source"), io.Custom("PIPE").Input("context", optional=True,
                      tooltip="The caption_context from Video Loop End or Load Video Run includes saved picture transitions."),
                    io.Audio.Input("audio", optional=True, tooltip="Selected final soundtrack. Native video can supply its own audio.")],
            outputs=[io.AnyType.Output("source")],
        )

    @classmethod
    def execute(cls, source, context=None, audio=None):
        return io.NodeOutput(render_scene_transitions(source, context, audio))
