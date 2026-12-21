"""Common environment contract and wrappers with shared enterprise exports.

提供通用环境接口、包装器和企业网络环境的公共入口。
"""

from typing import TYPE_CHECKING

from pivotbench.core.base_env import BaseEnv
from pivotbench.envs.wrappers import ActionWrapper, ObservationWrapper, RewardWrapper

if TYPE_CHECKING:
    from pivotbench.envs.enterprise import (
        AttackGymEnv,
        ComposeBuilder,
        EnterpriseEnv,
        Scenario,
        ScenarioLoader,
        StructuredActionCodec,
        load_scenario_config,
    )

__all__ = [
    "ActionWrapper",
    "AttackGymEnv",
    "ComposeBuilder",
    "EnterpriseEnv",
    "ObservationWrapper",
    "RewardWrapper",
    "Scenario",
    "ScenarioLoader",
    "StructuredActionCodec",
    "load_scenario_config",
    "BaseEnv",
]


def __getattr__(name):
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from pivotbench.envs import enterprise

    value = getattr(enterprise, name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(__all__))
