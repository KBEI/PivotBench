"""Scenario inputs are resolved outside the evaluator and its scoring model.

场景输入在评测器和计分逻辑之外独立解析。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from pivotbench.core.task import TaskSpec

from .sets import ScenarioSet, resolve_scenario_reference
from .profiles import prepare_document
from .resources import ResourceRef, ResourceSource, _mapping
from .yaml_io import read_yaml


@dataclass(frozen=True, slots=True)
class ScenarioSpec:
    """A standalone scenario containing a task definition and unresolved resource references.

    由任务定义和待解析的资源引用组成的独立场景。
    """
    task: TaskSpec
    resources: Mapping[str, ResourceRef] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.task, TaskSpec):
            raise ValueError("scenario requires a TaskSpec")
        _mapping(self.resources, "resources")
        if not all(isinstance(ref, ResourceRef) for ref in self.resources.values()):
            raise ValueError("resources must contain ResourceRef values")
        if "resource_bindings" in self.task.metadata:
            raise ValueError("resource_bindings is reserved for resolved provenance")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ScenarioSpec:
        """Build a scenario by reading its task definition and resource references separately.

        从映射中分别读取任务定义和资源引用，构建场景。
        """
        raw = dict(_mapping(data, "scenario"))
        resources = _mapping(raw.pop("resources", {}), "resources")
        return cls(TaskSpec.from_dict(raw), {k: ResourceRef.from_dict(v) for k, v in resources.items()})

    def compile(self, sources: Mapping[str, ResourceSource] | None = None) -> TaskSpec:
        """Resolve names and versions. The matcher receives no provider objects or catalog
        metadata.

        解析资源名称和版本。匹配器无需接收资源提供方对象或目录元数据。
        """
        if not self.resources:
            return self.task
        bindings = {key: ref.resolve(sources or {}) for key, ref in self.resources.items()}
        return replace(self.task, metadata={**self.task.metadata, "resource_bindings": bindings})


def load_scenario(
    path: str | Path, *, scenario_set_root: str | Path | ScenarioSet | None = None,
) -> ScenarioSpec:
    """Load a standalone task from a local file or by its logical name in a scenario set.

    从本地文件或按场景集中的逻辑名称读取独立任务。
    """
    file = resolve_scenario_reference(path, scenario_set_root=scenario_set_root)
    data, _ = prepare_document(read_yaml(file), file, scenario_set_root)
    return ScenarioSpec.from_dict(data)
