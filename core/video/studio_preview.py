"""Short-lived playback while the queue is still busy sampling later parts."""
from pathlib import Path
from tempfile import NamedTemporaryFile

import folder_paths
from comfy_api.latest import InputImpl

from .frame_timeline import FrameTimeline
from .video_helpers import TemporaryVideo, preview_video_file
from .video_stream import video_frame_source
from .video_timing import _rgb_array, encode_timed_video


def progress_clip(source, start, end, fps, soundtrack):
    """Encode the retained prefix once on resume, then just the newest part at monitor size."""
    import cv2

    if isinstance(source, FrameTimeline):
        source = source.slice(start, end - start)
    else:
        source = InputImpl.VideoFromList(source.videos[-1:] if start else source.videos)
    media = video_frame_source(source)
    if soundtrack is not None:
        step = soundtrack["sample_rate"] / fps
        audio = {**soundtrack, "waveform": soundtrack["waveform"][..., round(start * step):round(end * step)]}
    else:
        audio = media.audio()
    scale = min(1., 640 / max(media.width, media.height))
    size = tuple(max(2, 2 * round(n * scale / 2)) for n in (media.width, media.height))

    def frames():
        for frame in media.frames():
            pixels = _rgb_array(frame.float() if hasattr(frame, "float") else frame)
            yield cv2.resize(pixels, size, interpolation=cv2.INTER_AREA) if pixels.shape[1::-1] != size else pixels

    with NamedTemporaryFile(prefix="RvToolsStudio_", suffix=".mp4", dir=folder_paths.get_temp_directory(),
                            delete=False) as temp:
        path = Path(temp.name)
    try:
        encode_timed_video(frames(), media.timing, audio, path, width=size[0], height=size[1],
                           preset="veryfast", crf=22)
        owner, descriptor = preview_video_file(TemporaryVideo(str(path)))
        return owner, {"file": descriptor, "start": start, "end": end}
    except BaseException:
        path.unlink(missing_ok=True)
        raise
