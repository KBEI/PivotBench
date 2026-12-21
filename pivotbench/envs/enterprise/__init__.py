"""Public names for the shared enterprise environment.

导出企业网络环境的公共接口。
"""

from importlib import import_module as _import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pivotbench.envs.enterprise.compose import ComposeBuilder
    from pivotbench.envs.enterprise.env import EnterpriseEnv
    from pivotbench.envs.enterprise.gym import AttackGymEnv
    from pivotbench.envs.enterprise.scenario import Scenario, ScenarioLoader, load_scenario_config
    from pivotbench.envs.enterprise.structured_actions import StructuredActionCodec

__all__ = [
    "AttackGymEnv",
    "ComposeBuilder",
    "EnterpriseEnv",
    "Scenario",
    "ScenarioLoader",
    "StructuredActionCodec",
    "load_scenario_config",
]

_MODULES = {
    "ComposeBuilder": "pivotbench.envs.enterprise.compose",
    "EnterpriseEnv": "pivotbench.envs.enterprise.env",
    "AttackGymEnv": "pivotbench.envs.enterprise.gym",
    "Scenario": "pivotbench.envs.enterprise.scenario",
    "ScenarioLoader": "pivotbench.envs.enterprise.scenario",
    "load_scenario_config": "pivotbench.envs.enterprise.scenario",
    "StructuredActionCodec": "pivotbench.envs.enterprise.structured_actions",
}


def __getattr__(name):
    if name not in _MODULES:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(_import_module(_MODULES[name]), name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(__all__))
