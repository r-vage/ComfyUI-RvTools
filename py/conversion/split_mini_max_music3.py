"""Split validated Music 3 JSON into the native encoder's text inputs."""

# ruff: noqa: N999 - preserve the repository's node module naming convention

from comfy_api.latest import io  # type: ignore

from ...core import CATEGORY
from ...core.llm.music3 import parse_song_json
from ...core.llm.panel_configuration import LanguagePanel


class ConversionSplitMiniMaxMusic3(LanguagePanel, io.ComfyNode):
    PANEL_KIND = "music3"

    @classmethod
    def _engine_schema(cls):
        return io.Schema(
            node_id="Split MiniMax Music 3 [RvTools]",
            display_name="Split MiniMax Music 3",
            category=CATEGORY.MAIN.value + CATEGORY.TEXT.value,
            description="Split Music 3 song JSON into caption and lyrics for the native encoder.",
            inputs=[
                io.String.Input(
                    "song_json",
                    multiline=True,
                    dynamic_prompts=False,
                    tooltip="Connect Smart LM Loader's result or paste caption/lyrics JSON.",
                ),
            ],
            outputs=[io.String.Output("caption"), io.String.Output("lyrics")],
        )

    @classmethod
    def _execute_engine(cls, song_json):
        song = parse_song_json(song_json)
        return io.NodeOutput(song["caption"], song["lyrics"])
