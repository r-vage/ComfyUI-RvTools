# Ordered native VIDEO loading with optional pipe overrides.

import json

from comfy_api.latest import io

from ...core import CATEGORY
from ...core.storage.cache_artifacts import artifact_fingerprint, record_artifacts
from ...core.image.image_blending import BLEND_MODES, BLEND_TOOLTIPS
from ...core.image.image_effects import STYLE_MODES, STYLE_TOOLTIP
from ...core.video.video_helpers import preview_video_file
from ...core.video.video_loader import file_version, load_playlist, resolve_video_file
from ...core.video.video_overlays import (
    OVERLAY_DEFAULTS,
    OVERLAY_MODES,
    is_overlay,
    overlay_settings,
)
from ...core.video.video_panel_configuration import (
    EFFECT_DEFAULTS,
    LOAD_WIDGET,
    default_load,
    playlist_value,
    resolve_load,
    validate_load,
)


def _fingerprint_file(reference):
    path = resolve_video_file(reference)
    try:
        return file_version(path)
    except OSError as error:
        # Linked duration ranges are unresolved here. Execution opens contributing files.
        return "unavailable", error.errno


class VideoLoadPipe(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="Load Video (Pipe) [RvTools]",
            display_name="Load Video (Pipe)",
            category=CATEGORY.MAIN.value + CATEGORY.VIDEO.value,
            description="Trim and join sequence clips with synchronized audio. Overlays follow a selected clip without "
                        "extending the playlist or adding sound. Use Source timing to retain frame durations. "
                        "Load Video Inputs can override size and fixed FPS. Load Video Outputs exposes the finished video.",
            inputs=[
                io.Custom("PIPE").Input("pipe", optional=True),
                io.String.Input(
                    "configuration",
                    socketless=True,
                    default=json.dumps(default_load()),
                    extra_dict={
                        "widgetType": LOAD_WIDGET,
                        "editorSpec": {
                            "kind": "load",
                            "effect_defaults": EFFECT_DEFAULTS,
                            "overlay_defaults": OVERLAY_DEFAULTS,
                            "overlay_modes": OVERLAY_MODES,
                            "blend_modes": ["cut", *BLEND_MODES],
                            "blend_tooltips": BLEND_TOOLTIPS,
                            "style_modes": list(STYLE_MODES),
                            "style_tooltip": STYLE_TOOLTIP,
                        },
                    },
                ),
            ],
            outputs=[io.Custom("PIPE").Output("pipe")],
        )

    @classmethod
    def validate_inputs(cls, configuration):
        try:
            config = validate_load(configuration)
            if not any(row["enabled"] and row["file"] is not None for row in config["clips"]):
                return "Add and enable at least one video."
        except (TypeError, ValueError, OSError) as error:
            return str(error)
        return True

    @classmethod
    def fingerprint_inputs(cls, configuration, **_inputs):
        config = validate_load(configuration)
        versions = []
        for row in config["clips"]:
            if not row["enabled"] or row["file"] is None:
                continue
            versions.append((row["id"], "video", _fingerprint_file(row["file"])))
            settings = overlay_settings(row)
            if is_overlay(row) and settings["mode"] == "mask" and settings["mask"]:
                versions.append((row["id"], "mask", _fingerprint_file(settings["mask"])))
        return artifact_fingerprint(tuple(versions))

    @classmethod
    def execute(cls, configuration, pipe=None):
        pipe = dict(pipe or {})
        width, height, fps = (pipe.get(k) for k in ("width", "height", "fps"))
        reference_range = pipe.get("reference_range")
        config = validate_load(configuration)
        video, generation_data, duration, report = load_playlist(
            playlist_value(config), reference_range=reference_range, **resolve_load(config, width, height, fps)
        )
        record_artifacts(video, (video.get_stream_source(),))
        pipe.update(video=video, generation_data=generation_data, duration=duration, report=report)
        return io.NodeOutput(pipe, ui={
            "rvtools_video": [preview_video_file(video)[1]],
            "rvtools_report": [report],
            "rvtools_load_inputs": [{"width": width, "height": height, "fps": fps,
                                     "reference_range": reference_range is not None}],
        })
