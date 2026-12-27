from .smart_settings import ConfigSmartDetectionSettings
from .smart_model_loader_settings import ConfigSmartModelLoaderSettings
from .smart_sampler_settings import SettingsSmartSamplerSettings
from .smart_settings import ConfigSmartLmSettings
from .resolution_pipe import SettingsResolutionPipe

NODES = (
    ConfigSmartDetectionSettings,
    ConfigSmartModelLoaderSettings,
    SettingsSmartSamplerSettings,
    ConfigSmartLmSettings,
    SettingsResolutionPipe,
)
