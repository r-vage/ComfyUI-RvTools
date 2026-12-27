from .scene_analysis import VideoSceneDetector
from .scene_analysis import VideoSceneAnalysisPlan
from .scene_analysis import VideoSceneFrameSampler
from .scene_analysis import VideoSceneDescriptionCollector
from .scene_analysis import VideoLoadSceneAnalysis
from .scene_analysis import VideoSceneAnalysisToH3

NODES = (
    VideoSceneDetector,
    VideoSceneAnalysisPlan,
    VideoSceneFrameSampler,
    VideoSceneDescriptionCollector,
    VideoLoadSceneAnalysis,
    VideoSceneAnalysisToH3,
)
