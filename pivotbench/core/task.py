"""Task definitions and standalone YAML loading.

定义任务并从独立的 YAML 文件加载任务。
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
import sys
from types import MemberDescriptorType
from typing import Any

from .credits import DEFAULT_ALLOW_GOAL_ONLY_SUCCESS, DEFAULT_EVENT_ORDER, scoring_overrides, validate_scoring_policy
from .evidence import has_self_reported_credit
from .paths import POLICY_SCHEMA_VERSION, ReferenceSet
from .portable import copy_record, plain_text

_POLICY_FIELDS = frozenset({
    "event_order", "allow_goal_only_success", "path_completed", "goal_achieved", "success_reason",
})
PATH_DIAGNOSTIC_FIELDS = _POLICY_FIELDS | frozenset({
    "path_progress", "selected_path_id", "comparison_path_id", "required_event_ids",
    "required_event_stages", "first_incomplete_stage", "stage_completion",
})
_DIAGNOSTIC_FIELDS = PATH_DIAGNOSTIC_FIELDS | {"failure_summary"}
# Interactive runs derive these fields from their loaded configuration. A standalone task has no
# runtime that could establish these claims.
# 交互评测从实际加载的配置中获取这些字段，独立任务无法自行确认这些信息。
_INTERACTIVE_FIELDS = frozenset({"configuration_frozen", "evaluation_config_digest", "scenario_seed"})


def _task_references(raw: object) -> tuple[ReferenceSet, bool]:
    """Separate ordinary task definitions from serialized experiment settings.

    普通任务只定义路径。冻结实例和带版本的实验任务保留已解析的计分规则。
    """
    if not isinstance(raw, Mapping):
        raise ValueError("validation must be a mapping")
    validation = dict(raw)
    frozen = validation.get("scoring_frozen", False)
    if type(frozen) is not bool:
        raise ValueError("scoring_frozen must be a boolean")
    versioned = isinstance(validation.get("reference_paths"), Mapping)
    if frozen:
        if not {"event_order", "allow_goal_only_success"} <= validation.keys():
            raise ValueError("A frozen scoring policy requires both event_order and allow_goal_only_success")
        if "required_events" in validation or "reference_paths" not in validation:
            raise ValueError("scoring_frozen is reserved for exported instances with reference_paths")
    if not versioned:
        # Early 1.0.1 exports wrote both defaults even when the experiment set neither.
        # 兼容开发版写出的显式默认值，但不让它们覆盖实验设置。
        order, allow = validate_scoring_policy(
            validation.pop("event_order", DEFAULT_EVENT_ORDER),
            validation.pop("allow_goal_only_success", DEFAULT_ALLOW_GOAL_ONLY_SUCCESS),
        )
        if order != DEFAULT_EVENT_ORDER or allow != DEFAULT_ALLOW_GOAL_ONLY_SUCCESS:
            if frozen:
                raise ValueError("A frozen instance with non-default scoring requires versioned reference_paths")
            raise ValueError(
                "Move event_order and allow_goal_only_success from the scenario to suite validation "
                "or pass them to replay() or the CLI. Only frozen instances and versioned task "
                "exports carry experiment settings."
            )
    return ReferenceSet.from_validation(validation), frozen


def preserve_legacy_labels(metadata: Mapping[str, Any]) -> dict[str, Any]:
    """Keep descriptive labels separate from computed outcomes.

    将旧版描述标签与计算出的结果分开存放。
    """
    result = dict(metadata)
    if _POLICY_FIELDS.intersection(result):
        # Preserve a pre-existing legacy_metadata value too, even if it was a scalar.
        # 即使已有同名的标量或映射，也一并保留。已迁移的任务再次加载时不会重复嵌套。
        result["legacy_metadata"] = {
            key: result.pop(key) for key in metadata if key in _POLICY_FIELDS or key == "legacy_metadata"
        }
    return result


def check_task_metadata(metadata: Mapping[str, Any]) -> dict[str, Any]:
    """Validate task labels and preserve newly reserved names as legacy annotations.

    校验描述性字段，将与新增保留字段同名的旧注释单独存放。
    """
    if not isinstance(metadata, Mapping):
        raise ValueError("metadata must be a mapping")
    metadata = copy_record(metadata, label="Task metadata")
    result = preserve_legacy_labels(metadata)
    conflicts = _DIAGNOSTIC_FIELDS.intersection(result)
    if conflicts:
        raise ValueError(f"Task metadata contains reserved fields: {', '.join(sorted(conflicts))}")
    stats = metadata.get("tool_stats")
    if stats is not None and not isinstance(stats, Mapping):
        raise ValueError("Invalid tool_stats in task metadata")
    if has_self_reported_credit(metadata):
        raise ValueError("Unverified source in task metadata")
    return result


@dataclass(frozen=True)
class TaskSpec:
    """The scenario ID, reference paths and descriptive metadata for a standalone task.

    独立任务的场景标识、参考路径和描述性元数据。
    """
    scenario_id: str
    references: ReferenceSet
    metadata: dict[str, Any] = field(default_factory=dict)
    scoring_frozen: bool = field(default=False, kw_only=True)

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        # Put the inherited hook in the class namespace before dataclass runs.
        # 在数据类装饰器运行前显式保留继承的读取器，包括自定义实现。
        reader = cls.__setstate__
        if getattr(reader, "__module__", None) == "dataclasses":
            reader = getattr(cls, "_task_state_reader", TaskSpec.__setstate__)
        cls.__setstate__ = reader
        if sys.version_info[:2] == (3, 10):
            cls._task_state_reader = reader

    if sys.version_info[:2] == (3, 10):
        def __new__(cls, *args, **kwargs):
            # 3.10 overwrites even explicit hooks after recreating a frozen slot
            # class. Pickle calls __new__ before restoring the first instance.
            # 3.10 在创建冻结槽位类后覆盖显式读取器。首次反序列化会先调用 __new__。
            if getattr(cls.__setstate__, "__module__", None) == "dataclasses":
                cls.__setstate__ = cls._task_state_reader
            return super().__new__(cls)

    def __post_init__(self) -> None:
        object.__setattr__(self, "scenario_id", plain_text(self.scenario_id))
        if not isinstance(self.scenario_id, str) or not self.scenario_id or self.scenario_id != self.scenario_id.strip():
            raise ValueError("scenario_id is required")
        if not isinstance(self.references, ReferenceSet):
            raise ValueError("Task references must be a ReferenceSet")
        if type(self.scoring_frozen) is not bool:
            raise ValueError("scoring_frozen must be a boolean")
        object.__setattr__(self, "metadata", check_task_metadata(self.metadata))
        if _INTERACTIVE_FIELDS.intersection(self.metadata):
            raise ValueError("Standalone task metadata cannot claim interactive configuration fields")
        if self.metadata.get("scenario_id", self.scenario_id) != self.scenario_id:
            raise ValueError("Conflicting scenario_id in task metadata")
        for key in ("family_id", "instance_id", "instance_kind"):
            label = self.metadata.get(key)
            if label is not None and (not isinstance(label, str) or not label or label.strip() != label):
                raise ValueError(f"Invalid {key} in task metadata")

    def __setstate__(self, state):
        # Restore initialized state, including derived fields and optional subclass
        # slots. A subclass constructor may append requirements on every call.
        # 恢复已初始化的派生字段和槽位，避免重复执行子类初始化而追加要求。
        if isinstance(state, list):
            # Slotted dataclasses serialize by position. 1.0.0 omitted the new
            # base field, even when more fields followed in a subclass.
            # 旧版按位置保存，新增的基类字段位于所有子类字段之前。
            names = [item.name for item in fields(self)]
            if len(state) == len(names) - 1:
                names.remove("scoring_frozen")
            state = (None, dict(zip(names, state, strict=True)))
        attributes, slots = state if isinstance(state, tuple) else (state, {})
        self.__dict__.update(attributes or {})
        if "scoring_frozen" not in self.__dict__ and "scoring_frozen" not in slots:
            object.__setattr__(self, "scoring_frozen", False)
        for name, value in slots.items():
            object.__setattr__(self, name, value)
        TaskSpec.__post_init__(self)

    def _copy_for_binding(self) -> TaskSpec:
        """Copy initialized state into a fresh object, even for immutable subclasses
        that return themselves from deepcopy. Keep caches and slots in one memo.

        直接复制已初始化的状态，避免子类深拷贝返回原任务。缓存与槽位共享复制记录。
        """
        # A custom copier can recreate state such as a lock that cannot be
        # deep-copied field by field. Never write into a shared result.
        # 自定义复制器可重建锁等无法按字段复制的状态。禁止写入共享副本。
        if getattr(type(self), "__deepcopy__", None) is not None:
            result = deepcopy(self)
            if type(result) is type(self) and result is not self and vars(result) is not vars(self):
                TaskSpec.__post_init__(result)
                return result
        result = object.__new__(type(self))
        slots = {
            name: getattr(self, name)
            for base in type(self).__mro__ for name, member in vars(base).items()
            if isinstance(member, MemberDescriptorType) and hasattr(self, name)
        }
        state = deepcopy((vars(self), slots), {id(self): result})
        TaskSpec.__setstate__(result, state)
        return result

    def as_frozen(self) -> TaskSpec:
        """Pin the current policy without re-running the task constructor.

        固定当前计分策略，保留已经构造好的任务。
        """
        if self.scoring_frozen:
            return self
        result = self._copy_for_binding()
        object.__setattr__(result, "scoring_frozen", True)
        return result

    def _with_resource_bindings(self, bindings: dict[str, Any]) -> TaskSpec:
        result = self._copy_for_binding()
        result.metadata["resource_bindings"] = deepcopy(bindings)
        TaskSpec.__post_init__(result)
        return result

    def with_scoring_policy(
        self, *, event_order: str | None = None, allow_goal_only_success: bool | None = None,
    ) -> TaskSpec:
        """Resolve a run's policy without mutating a shared task or its reference paths.

        按本次回放设置计分规则，保留共享任务和参考路径的原值。
        """
        changes = scoring_overrides(event_order, allow_goal_only_success)
        if all(getattr(self.references, key) == value for key, value in changes.items()):
            return self
        if self.scoring_frozen:
            raise ValueError("Cannot change a frozen scoring policy. Freeze the original suite with the new options.")
        references = replace(self.references, **changes)
        result = self._copy_for_binding()
        object.__setattr__(result, "references", references)
        return result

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
        if "event_order" in data or "allow_goal_only_success" in data:
            raise ValueError("Move event_order and allow_goal_only_success to suite validation or the replay call")
        if "resources" in data:
            raise ValueError("Resolve scenario resources with load_scenario(...).compile(sources) before scoring")
        name = data.get("scenario_id")
        metadata = data.get("metadata", {})
        if not isinstance(metadata, Mapping):
            raise ValueError("metadata must be a mapping")
        references, frozen = _task_references(data.get("validation"))
        return cls(name, references, deepcopy(dict(metadata)), scoring_frozen=frozen)

    def to_dict(self) -> dict[str, Any]:
        """Export a self-contained task with explicit, stable path names.

        导出完整的任务定义，为每条路径保留明确且稳定的名称。
        """
        paths = [path.to_dict() for path in self.references.paths]
        validation: dict[str, Any] = {"reference_paths": paths}
        if self.scoring_frozen or self.references.uses_extended_policy:
            validation.update(event_order=self.references.event_order,
                              allow_goal_only_success=self.references.allow_goal_only_success)
        if self.scoring_frozen:
            validation["scoring_frozen"] = True
        if self.references.uses_extended_policy:
            validation["reference_paths"] = {"schema_version": POLICY_SCHEMA_VERSION, "paths": paths}
        if self.references.comparison_path_id is not None:
            validation["comparison_path_id"] = self.references.comparison_path_id
        return {"scenario_id": self.scenario_id, "validation": validation, "metadata": deepcopy(self.metadata)}


def load_task(path: str | Path) -> TaskSpec:
    """Read the task file at the supplied path without consulting a profile registry.

    从调用方指定的文件路径读取任务，无需查询配置模板注册表。
    """
    from pivotbench.scenario.yaml_io import read_yaml

    return TaskSpec.from_dict(read_yaml(Path(path)))
