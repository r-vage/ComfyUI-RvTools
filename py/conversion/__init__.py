from .concat_multi import ConversionConcatMulti
from .convert_primitive import ConversionConvertPrimitive
from .to_batch import ConversionToBatch
from .to_list import ConversionToList
from .image_convert import ConversionImageConvert
from .indices_to_list import ConversionIndicesToList
from .join import ConversionJoin
from .merge_strings import ConversionMergeStrings
from .string_from_list import ConversionStringFromList
from .detection_to_bboxes import ConversionDetectionToBboxes
from .split_mini_max_music3 import ConversionSplitMiniMaxMusic3
from .split_yu_e2 import ConversionSplitYuE2

NODES = (
    ConversionConcatMulti,
    ConversionConvertPrimitive,
    ConversionToBatch,
    ConversionToList,
    ConversionImageConvert,
    ConversionIndicesToList,
    ConversionJoin,
    ConversionMergeStrings,
    ConversionStringFromList,
    ConversionDetectionToBboxes,
    ConversionSplitMiniMaxMusic3,
    ConversionSplitYuE2,
)
