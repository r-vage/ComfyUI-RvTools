from .add_folder import FolderAddFolder
from .filename_prefix import FolderFilenamePrefix
from .smart_folder import FolderSmartFolder
from .out_smart_folder import PipeOutSmartFolder

NODES = (
    FolderAddFolder,
    FolderFilenamePrefix,
    FolderSmartFolder,
    PipeOutSmartFolder,
)
