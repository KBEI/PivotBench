"""Task definitions and standalone YAML loading.

定义任务并从独立的 YAML 文件加载任务。
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .evidence import has_self_reported_credit
from .paths import ReferenceSet
from .portable import check_portable

PATH_DIAGNOSTIC_FIELDS = frozenset({
    "path_progress", "selected_path_id", "comparison_path_id", "required_event_ids",
    "required_event_stages", "first_incomplete_stage", "stage_completion",
})
_DIAGNOSTIC_FIELDS = PATH_DIAGNOSTIC_FIELDS | {"failure_summary"}
# Interactive runs derive these fields from their loaded configuration. A standalone task has no
# runtime that could establish these claims.
# 交互评测从实际加载的配置中获取这些字段，独立任务无法自行确认这些信息。
_INTERACTIVE_FIELDS = frozenset({"configuration_frozen", "evaluation_config_digest", "scenario_seed"})


def check_task_metadata(metadata: Mapping[str, Any]) -> None:
    """Validate descriptive fields before either producer adds evaluator results.

    在交互评测或离线回放写入结果前，校验任务的描述性字段。
    """
    if not isinstance(metadata, Mapping):
        raise ValueError("metadata must be a mapping")
    check_portable(metadata, "Task metadata")
    conflicts = _DIAGNOSTIC_FIELDS.intersection(metadata)
    if conflicts:
        raise ValueError(f"Task metadata contains reserved fields: {', '.join(sorted(conflicts))}")
    stats = metadata.get("tool_stats")
    if stats is not None and not isinstance(stats, Mapping):
        raise ValueError("Invalid tool_stats in task metadata")
    if has_self_reported_credit(metadata):
        raise ValueError("Unverified source in task metadata")


@dataclass(frozen=True)
class TaskSpec:
    """The scenario ID, reference paths and descriptive metadata for a standalone task.

    独立任务的场景标识、参考路径和描述性元数据。
    """
    scenario_id: str
    references: ReferenceSet
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.scenario_id, str) or not self.scenario_id or self.scenario_id != self.scenario_id.strip():
            raise ValueError("scenario_id is required")
        if not isinstance(self.references, ReferenceSet):
            raise ValueError("Task references must be a ReferenceSet")
        check_task_metadata(self.metadata)
        if _INTERACTIVE_FIELDS.intersection(self.metadata):
            raise ValueError("Standalone task metadata cannot claim interactive configuration fields")
        if self.metadata.get("scenario_id", self.scenario_id) != self.scenario_id:
            raise ValueError("Conflicting scenario_id in task metadata")
        for key in ("family_id", "instance_id", "instance_kind"):
            label = self.metadata.get(key)
            if label is not None and (not isinstance(label, str) or not label or label.strip() != label):
                raise ValueError(f"Invalid {key} in task metadata")

    def check_seed(self, seed: int | None) -> None:
        """Check that the episode seed matches any seed declared in task metadata.

        若任务元数据指定了种子，检查它与回合种子是否一致。
        """
        if "seed" in self.metadata:
            recorded = self.metadata["seed"]
            if type(recorded) is not type(seed) or recorded != seed:
                raise ValueError("Conflicting seed in task metadata")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TaskSpec:
        """Build a task specification from a dictionary with any resource references already
        resolved.

        从已解析资源的任务字典构建任务定义。
        """
        if not isinstance(data, Mapping):
            raise ValueError("Expected a task mapping")
        if "resources" in data:
            raise ValueError("Resolve scenario resources with load_scenario(...).compile(sources) before scoring")
        name = data.get("scenario_id")
        metadata = data.get("metadata", {})
        if not isinstance(metadata, Mapping):
            raise ValueError("metadata must be a mapping")
        return cls(name, ReferenceSet.from_validation(data.get("validation")), deepcopy(dict(metadata)))

    def to_dict(self) -> dict[str, Any]:
        """Export a self-contained task with explicit, stable path names.

        导出完整的任务定义，为每条路径保留明确且稳定的名称。
        """
        validation = {"reference_paths": [path.to_dict() for path in self.references.paths]}
        if self.references.comparison_path_id is not None:
            validation["comparison_path_id"] = self.references.comparison_path_id
        return {"scenario_id": self.scenario_id, "validation": validation, "metadata": deepcopy(self.metadata)}


def load_task(path: str | Path) -> TaskSpec:
    """Read the task file at the supplied path without consulting a profile registry.

    从调用方指定的文件路径读取任务，无需查询配置模板注册表。
    """
    from pivotbench.scenario.yaml_io import read_yaml

    return TaskSpec.from_dict(read_yaml(Path(path)))
