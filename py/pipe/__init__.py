from .io_detailer import PipeIoDetailer
from .io_checkpoint_loader import PipeIoCheckpointLoader
from .io_k_sampler import PipeIoKSampler
from .io_sampler_settings import PipeIoSamplerSettings
from .io_12_ch_any import PipeIo12ChAny
from .io_24_ch_any import PipeIo24ChAny
from .io_slice_dice import PipeIoSliceDice
from .io_load_image import PipeIoLoadImage
from .io_generation_data import PipeIoGenerationData
from .io_generation_data_gated import PipeIoGenerationDataGated

NODES = (
    PipeIoDetailer,
    PipeIoCheckpointLoader,
    PipeIoKSampler,
    PipeIoSamplerSettings,
    PipeIo12ChAny,
    PipeIo24ChAny,
    PipeIoSliceDice,
    PipeIoLoadImage,
    PipeIoGenerationData,
    PipeIoGenerationDataGated,
)
