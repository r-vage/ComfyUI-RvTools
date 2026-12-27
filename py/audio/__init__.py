from .load_audio import AudioLoadAudio
from .system_audio_recorder import AudioSystemAudioRecorder
from .transcribe_audio import AudioTranscribeAudio
from .loop_calc import AudioLoopCalc
from .loop_align_silence import AudioLoopAlignSilence

NODES = (
    AudioLoadAudio,
    AudioSystemAudioRecorder,
    AudioTranscribeAudio,
    AudioLoopCalc,
    AudioLoopAlignSilence,
)
