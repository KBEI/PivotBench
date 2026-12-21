"""Ordered reference paths for already validated evidence. No environment dependencies.

按顺序将已验证的证据与参考路径匹配，无需加载运行环境。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType
from typing import Any

from .events import event_matches_requirement, event_step, executable_requirement_items, same_condition
from .portable import check_portable

Record = Mapping[str, Any]
_GENERATED_FIELDS = frozenset({
    "credited", "credited_event_id", "path_credits", "completion_increased", "milestone_reward",
    "matched_required_event_index", "next_required_event_index", "out_of_order_required_event",
})


def _label(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{name} must be a non-empty string without surrounding whitespace")
    return value


def _sequence(value: Any, name: str) -> Sequence:
    if not isinstance(value, (tuple, list)) or not value:
        raise ValueError(f"{name} must be a non-empty sequence")
    return value


def _freeze(value: Any) -> Any:
    """Detach portable conditions once so every match can share them safely.

    一次性复制并冻结匹配条件，供多次匹配安全复用。
    """
    if isinstance(value, Mapping):
        return MappingProxyType({k: _freeze(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(map(_freeze, value))
    return value


def _export(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: _export(v) for k, v in value.items()}
    if isinstance(value, tuple):
        return list(map(_export, value))
    return value


@dataclass(frozen=True, slots=True)
class ReferencePath:
    """A named reference path with an ordered, read-only sequence of required events.

    一条具名参考路径，按顺序保存只读的必需事件。
    """
    path_id: str
    required_events: tuple[Record, ...]

    def credit_id(self, index: int) -> str:
        """Return a consistent event identifier for live scoring and offline replay.

        返回在线计分和离线回放共用的事件标识。
        """
        return self.required_events[index].get("event_id") or f"{self.path_id}:{index}"

    def to_dict(self) -> dict[str, Any]:
        """Export the path ID and required events as a detached dictionary.

        将路径标识和必需事件导出为可独立修改的字典。
        """
        return {"path_id": self.path_id, "required_events": _export(self.required_events)}

    def __deepcopy__(self, memo):
        return self

    def __reduce__(self):
        # Rebuild the read-only mappings through the same validated constructor.
        # 反序列化时仍通过同一构造函数校验并重建只读映射。
        return type(self), (self.path_id, _export(self.required_events))

    def __post_init__(self):
        _label(self.path_id, "path_id")
        check_portable(self.required_events, f"{self.path_id} requirements")
        ids = set()
        for event in _sequence(self.required_events, "required_events"):
            if not isinstance(event, Mapping) or not executable_requirement_items(event):
                raise ValueError(f"{self.path_id}: each requirement needs a matching condition")
            if _GENERATED_FIELDS.intersection(event):
                raise ValueError(f"{self.path_id}: generated credit fields cannot be matching conditions")
            if "event_id" in event:
                key = _label(event["event_id"], "event_id")
                if key in ids:
                    raise ValueError(f"{self.path_id}: duplicate event_id {key}")
                ids.add(key)
            if "semantic_stage" in event and _label(event["semantic_stage"], "semantic_stage") == "done":
                raise ValueError("done is reserved for a completed task")
        for key in ("event_id", "semantic_stage"):
            present = sum(key in req for req in self.required_events)
            if 0 < present < len(self.required_events):
                raise ValueError(f"{self.path_id}: {key} must be specified for all events or omitted")
        object.__setattr__(self, "required_events", _freeze(self.required_events))


@dataclass(frozen=True, slots=True)
class ReferenceSet:
    """A task's accepted reference paths and optional designated comparison path.

    任务可接受的参考路径集合，可预先指定用于比较的路径。
    """
    paths: tuple[ReferencePath, ...]
    comparison_path_id: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "paths", tuple(self.paths))
        names = [path.path_id for path in self.paths]
        if not names or len(names) != len(set(names)):
            raise ValueError("Expected one or more unique path IDs")
        if self.comparison_path_id is not None and self.comparison_path_id not in names:
            raise ValueError("comparison_path_id does not identify a reference path")

    @classmethod
    def from_validation(cls, validation: Record) -> ReferenceSet:
        """Build a reference set from required_events, a list of event sequences or named paths.

        从 required_events、事件序列列表或具名路径构建参考路径集合。
        """
        if not isinstance(validation, Mapping):
            raise ValueError("validation must be a mapping")
        if "reference_paths" in validation:
            raw = _sequence(validation["reference_paths"], "reference_paths")
        else:
            raw = [validation.get("required_events")]
        paths = []
        for i, entry in enumerate(raw):
            if isinstance(entry, Mapping):
                name = _label(entry.get("path_id"), "path_id")
                events = entry.get("required_events")
            else:
                name = "default" if len(raw) == 1 else f"path_{i}"
                events = entry
            path = ReferencePath(name, tuple(_sequence(events, "required_events")))
            paths.append(path)
        if "reference_paths" in validation and "required_events" in validation:
            legacy = tuple(_sequence(validation["required_events"], "required_events"))
            if not any(same_condition(path.required_events, legacy) for path in paths):
                raise ValueError("Legacy required_events must match a declared reference path")
        return cls(tuple(paths), validation.get("comparison_path_id"))

    def replay(self, events: Sequence[Record], *, max_steps: int | None = None) -> MatchResult:
        """Replay evidence in order and return the match for each reference path within the step
        budget.

        按顺序回放证据，返回步数预算内各参考路径的匹配结果。
        """
        tracker = PathTracker(self, max_steps=max_steps)
        for event in events:
            tracker.advance(event)
        return tracker.result()

    def match_records(
        self, events: Sequence[Record], *, max_steps: int | None = None,
    ) -> tuple[list[dict[str, Any]], MatchResult]:
        """Retain the exact step numbers used by the matcher for metrics and export.

        保留匹配时实际使用的步号，供指标计算和记录导出使用。
        """
        tracker = PathTracker(self, max_steps=max_steps)
        records = [tracker.record(event) for event in events]
        return records, tracker.result()


@dataclass(frozen=True)
class MatchResult:
    """Capture credited positions per path, the selected path and the range of measured records.

    记录各参考路径的计分位置、选中路径和参与统计的记录范围。
    """
    references: ReferenceSet
    positions: tuple[tuple[int, ...], ...]
    selected: int
    # Length of the evidence prefix used for both credit and diagnostics.
    # 计分和诊断共用的预算内记录数。
    measured_count: int | None = None

    @property
    def path(self) -> ReferencePath:
        """Return the path with the highest completion fraction, breaking ties by declaration
        order.

        返回完成率最高的参考路径，完成率相同时按声明顺序选择。
        """
        return self.references.paths[self.selected]

    @property
    def credited(self) -> tuple[int, ...]:
        """Return the positions of credited records on the selected path in the original sequence.

        返回选中路径上已计分记录在原始序列中的位置。
        """
        return self.positions[self.selected]

    @property
    def success(self) -> bool:
        """Return whether every required event on the selected path has been credited.

        判断选中路径上的必需事件是否均已计分。
        """
        return len(self.credited) == len(self.path.required_events)

    @property
    def completion(self) -> float:
        """Return the fraction of required events credited on the selected path.

        返回选中路径上已计分事件占全部必需事件的比例。
        """
        return len(self.credited) / len(self.path.required_events)


class PathTracker:
    """Consume records once. A shared record may advance each path at most once.

    按顺序处理每条记录一次。同一条记录在每条参考路径上最多推进一项。
    """

    def __init__(self, references: ReferenceSet, *, max_steps: int | None = None):
        if max_steps is not None and (type(max_steps) is not int or max_steps < 1):
            raise ValueError("max_steps must be a positive integer")
        self.references = references
        self.max_steps = max_steps
        self.positions: list[list[int]] = [[] for _ in references.paths]
        self.record_count = 0
        self.measured_count = 0
        self.last_step = 0

    def record(self, event: Record) -> dict[str, Any]:
        """Process one record and return a shallow copy with the resolved step number.

        处理一条记录，复制其顶层字段并填入实际使用的步号。
        """
        self.advance(event)
        return {**event, "step": self.last_step}

    def advance(self, event: Record) -> dict[str, int]:
        """Advance matching paths and map each affected path ID to its newly credited event index.

        更新各路径的匹配进度，返回本条记录推进的路径标识和对应的必需事件索引。
        """
        if not isinstance(event, Mapping):
            raise ValueError("Each evidence record must be a mapping")
        step = event_step(event, self.last_step)
        if event.get("step") is None:
            event = {**event, "step": step}
        if type(step) is not int or step < self.last_step or (step == 0 and event.get("type") != "reset"):
            raise ValueError("Evidence steps must be positive nondecreasing integers (reset may use 0)")
        for field in ("type", "failure_reason"):
            # Downstream metric sets require hashable labels. Keep numeric labels valid.
            # 后续指标计算会将标签放入集合，标签必须可哈希。数值标签也有效。
            try:
                hash(event.get(field))
            except TypeError as exc:
                raise ValueError(f"Invalid evidence label for {field}") from exc
        # If checking any path raises an exception, leave the entire tracker unchanged.
        # 若任一路径的条件检查抛出异常，所有路径均保留原有进度。
        advanced = {}
        pending = []
        in_budget = self.max_steps is None or step <= self.max_steps
        if in_budget and event.get("type") != "reset":
            for path, positions in zip(self.references.paths, self.positions):
                index = len(positions)
                if index < len(path.required_events) and event_matches_requirement(event, path.required_events[index]):
                    pending.append(positions)
                    advanced[path.path_id] = index
        for positions in pending:
            positions.append(self.record_count)
        self.last_step = step
        self.record_count += 1
        if in_budget:
            self.measured_count = self.record_count
        return advanced

    def result(self) -> MatchResult:
        """Summarize current matches and select the path with the highest completion fraction.

        汇总当前匹配进度，选取完成率最高的参考路径。
        """
        # Exact rational ordering, with declaration order breaking ties.
        # 按精确分数比较完成率，相同时按路径声明顺序选择。
        selected = max(range(len(self.positions)), key=lambda i: Fraction(
            len(self.positions[i]), len(self.references.paths[i].required_events)
        ))
        return MatchResult(self.references, tuple(map(tuple, self.positions)), selected, self.measured_count)
