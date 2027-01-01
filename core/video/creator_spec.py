"""Shared timeline editor controls for Creator and Studio."""
from ..image.image_blending import BLEND_MODES
from ..image.resolution_sizing import VIDEO_SIZING
from ..llm.settings_controls import LM_LIMITS
from ..scene.scene_images import IMAGE_ASSIGNMENTS, IN_ORDER
from .creator_preprocessing import preprocessing_spec
from .creator_settings import planning_spec
from .creator_writer import WRITER_DEFAULTS, matching_task


def editor_spec(*, studio=False):
    planning = planning_spec(studio=studio)
    return {"blends": ["cut", *BLEND_MODES], "planning": planning, "lmLimits": LM_LIMITS,
            "writerDefaults": WRITER_DEFAULTS, "sizing": VIDEO_SIZING,
            "referenceFit": {"crop": "Crop to fill", "fit": "Fit with padding", "legacy": "Original scaling"},
            "vocalGuide": True,
            "imageAssignments": [IN_ORDER, *(mode for mode in IMAGE_ASSIGNMENTS if mode != IN_ORDER)],
            "preprocessing": preprocessing_spec(),
            "draftTasks": {model: matching_task(model) for model in planning["fps"]}}
