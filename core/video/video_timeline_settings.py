"""Read family presets recorded in older saved-run reports and retain the settings socket ID."""
from .video_source_guidance import H3_VIDEO, LTX_VIDEO, SCAIL, VACE
from .video_timeline import MODELS, NATIVE_SOURCE_AUDIO

SETTINGS_ID = "Video Timeline Settings [RvTools]"
SETTINGS_TYPE = "RVTOOLS_VIDEO_TIMELINE_SETTINGS"
LOADER_PANEL = "(inherit)"
PRESET_FIELDS = {
    MODELS[0]: "preset_native",
    NATIVE_SOURCE_AUDIO: "preset_source_audio",
    MODELS[1]: "preset_lipsync",
    MODELS[2]: "preset_infinitetalk",
    H3_VIDEO: "preset_h3_video",
    LTX_VIDEO: "preset_ltx",
    VACE: "preset_vace",
    SCAIL: "preset_scail",
}


def selected_preset(family, values):
    return values.get(PRESET_FIELDS.get(family), LOADER_PANEL)
