"""Split validated YuE2 JSON into the native generators' text inputs."""

# ruff: noqa: N999 - preserve the repository's node module naming convention

from comfy_api.latest import io  # type: ignore

from ...core import CATEGORY
from ...core.llm.panel_configuration import LanguagePanel
from ...core.llm.yue2 import parse_song_json


class ConversionSplitYuE2(LanguagePanel, io.ComfyNode):
    PANEL_KIND = "yue2"

    @classmethod
    def _engine_schema(cls):
        return io.Schema(
            node_id="Split YuE2 [RvTools]",
            display_name="Split YuE2",
            category=CATEGORY.MAIN.value + CATEGORY.TEXT.value,
            description="Split YuE2 song JSON into style and lyrics for the native generators.",
            inputs=[
                io.String.Input(
                    "song_json",
                    multiline=True,
                    dynamic_prompts=False,
                    tooltip="Connect Smart LM Loader's result or paste style/lyrics JSON.",
                ),
            ],
            outputs=[io.String.Output("style"), io.String.Output("lyrics")],
        )

    @classmethod
    def _execute_engine(cls, song_json):
        song = parse_song_json(song_json)
        return io.NodeOutput(song["style"], song["lyrics"])
