from .io_lyric_captions import PipeIoLyricCaptions
from .render_lyric_captions_pipe import VideoRenderLyricCaptionsPipe
from .apply_reviewed_lyric_captions import VideoApplyReviewedLyricCaptions

NODES = (
    PipeIoLyricCaptions,
    VideoRenderLyricCaptionsPipe,
    VideoApplyReviewedLyricCaptions,
)
