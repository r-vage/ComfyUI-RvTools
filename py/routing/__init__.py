from .any_dual_switch import RouterAnyDualSwitch
from .any_multi_switch import RouterAnyMultiSwitch
from .any_multi_switch_mixed import RouterAnyMultiSwitchMixed
from .any_multi_switch_lazy import RouterAnyMultiSwitchLazy
from .any_passer import RouterAnyPasser
from .any_passer_purge import RouterAnyPasserPurge
from .typed_passers import TYPED_PASSERS

NODES = (
    RouterAnyDualSwitch,
    RouterAnyMultiSwitch,
    RouterAnyMultiSwitchMixed,
    RouterAnyMultiSwitchLazy,
    RouterAnyPasser,
    RouterAnyPasserPurge,
    *TYPED_PASSERS,
)
