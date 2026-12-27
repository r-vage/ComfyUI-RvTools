from .clip_text_encode_advanced import CondClipTextEncodeAdvanced
from .conditioning_zero_out import CondConditioningZeroOut
from .text_encode_mini_max_music3 import CondTextEncodeMiniMaxMusic3

NODES = (
    CondClipTextEncodeAdvanced,
    CondConditioningZeroOut,
    CondTextEncodeMiniMaxMusic3,
)
