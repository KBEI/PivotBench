"""Core abstraction exports: expose stable core interfaces in one place.

核心抽象导出：集中暴露稳定的核心接口。
"""

from pivotbench.core.base_env import BaseEnv
from pivotbench.core.exceptions import ConfigError, EnvError, PivotBenchError
from pivotbench.core.paths import MatchResult, PathTracker, ReferencePath, ReferenceSet
from pivotbench.core.spaces import DiscreteSpace, JSONSpace, Space, TextSpace, VectorSpace
from pivotbench.core.task import TaskSpec, load_task
from pivotbench.core.types import Action, Observation, Reward, StepResult

__all__ = [
    "Action",
    "BaseEnv",
    "ConfigError",
    "DiscreteSpace",
    "EnvError",
    "JSONSpace",
    "MatchResult",
    "Observation",
    "PathTracker",
    "ReferencePath",
    "ReferenceSet",
    "Reward",
    "Space",
    "StepResult",
    "TaskSpec",
    "TextSpace",
    "PivotBenchError",
    "VectorSpace",
    "load_task",
]
