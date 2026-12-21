"""Public entry point for standalone evaluation and validated evidence replay.

独立评测与已验证证据回放的公共入口。
"""

from __future__ import annotations

from pivotbench.core.base_env import BaseEnv
from pivotbench.core.episode import Episode, replay
from pivotbench.core.paths import MatchResult, PathTracker, Record, ReferencePath, ReferenceSet
from pivotbench.core.task import TaskSpec, load_task
from pivotbench.core.trace import EpisodeTrace
from pivotbench.scenario import (
    ResourceCatalog, ResourceDescriptor, ResourceRef, ResourceSource, ScenarioSpec,
    load_catalog, load_compose_catalog, load_scenario,
)
from pivotbench.scenario.sets import ScenarioSet, load_scenario_set
from pivotbench.suite.core import BenchmarkScenario, BenchmarkSuite, CatalogSuite, load_suite, load_suite_file
from pivotbench.suite.evaluation import evaluate_stream, evaluate_suite
from pivotbench.suite.tasks import TaskLoader, iter_tasks

_RESOURCE_EXPORTS = {
    "DEFAULT_RESOURCE_SOURCE", "NodeTemplate", "ResourceAdapter",
    "available_resource_sources", "register_resource_source", "template_source",
}


def __getattr__(name):
    """Expose resource-adapter helpers lazily so offline core imports stay independent.

    按需加载资源适配器，避免离线核心模块依赖具体适配器。
    """
    if name in _RESOURCE_EXPORTS:
        from pivotbench import resources
        value = getattr(resources, name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "ScenarioSet", "load_scenario_set", "BaseEnv", "BenchmarkScenario", "BenchmarkSuite", "Episode", "EpisodeTrace", "MatchResult",
    "DEFAULT_RESOURCE_SOURCE", "NodeTemplate", "ResourceAdapter",
    "PathTracker", "Record", "ReferencePath", "ReferenceSet", "TaskLoader", "TaskSpec",
    "CatalogSuite", "ResourceCatalog", "ResourceDescriptor", "ResourceRef", "ResourceSource", "ScenarioSpec",
    "evaluate_stream", "evaluate_suite", "iter_tasks", "load_catalog", "load_compose_catalog",
    "available_resource_sources", "load_scenario", "load_suite", "load_suite_file", "load_task",
    "register_resource_source", "replay", "template_source",
]
