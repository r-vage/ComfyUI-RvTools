from .preview_segs_simple import ImagePreviewSegsSimple
from .to_segs import MaskToSegs
from .detailer_integrated import SamplerDetailerIntegrated
from .smart_detection import LoaderDetectionPipe
from .smart_detection_prompt import PipeSmartDetectionPrompt
from .io_smart_detection import PipeIoSmartDetection

NODES = (
    ImagePreviewSegsSimple,
    MaskToSegs,
    SamplerDetailerIntegrated,
    LoaderDetectionPipe,
    PipeSmartDetectionPrompt,
    PipeIoSmartDetection,
)
