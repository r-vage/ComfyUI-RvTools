from .resolution_scale import ToolsResolutionScale
from .fast_mode_toggle import ToolsFastModeToggle
from .fast_mode_toggle_native import ToolsFastModeToggleNative
from .fast_mode_switcher import ToolsFastModeSwitcher
from .node_mode_repeater import ToolsNodeModeRepeater
from .mode_relay import ToolsModeRelay
from .mode_bridge_set import ToolsModeBridgeSet
from .mode_bridge_get import ToolsModeBridgeGet
from .show_any import ToolsShowAny
from .show_any_stop import ToolsShowAnyStop
from .stop import ToolsStop
from .workflow_migrator import ToolsWorkflowMigrator

NODES = (
    ToolsResolutionScale,
    ToolsFastModeToggle,
    ToolsFastModeToggleNative,
    ToolsFastModeSwitcher,
    ToolsNodeModeRepeater,
    ToolsModeRelay,
    ToolsModeBridgeSet,
    ToolsModeBridgeGet,
    ToolsShowAny,
    ToolsShowAnyStop,
    ToolsStop,
    ToolsWorkflowMigrator,
)
