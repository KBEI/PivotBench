"""Stage changes to an append-only event log before publishing a decision.

在提交决策前暂存追加日志及其计分变化。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pivotbench.core.credits import validate_scoring_policy
from pivotbench.core.events import same_condition
from pivotbench.core.paths import PathTracker, ReferenceSet, validate_step_budget
from pivotbench.core.portable import copy_record


def has_reference_path(validation: Mapping[str, Any] | None) -> bool:
    """Only a path declaration enables requirement-based settlement.

    仅在声明参考路径时按路径要求结算。空路径声明仍需交给路径校验器。
    """
    if validation is None:
        return False
    if not isinstance(validation, Mapping):
        raise ValueError("validation must be a mapping")
    if "required_events" in validation or "reference_paths" in validation:
        return True
    validate_scoring_policy(validation.get("event_order", "ordered"),
                            validation.get("allow_goal_only_success", False))
    return False


@dataclass(frozen=True, slots=True, eq=False)
class _Scalar:
    """Keep True distinct from 1 and False distinct from 0 in container equality.

    在容器比较中区分布尔值与等值的数字。
    """

    value: bool | int | float

    def __eq__(self, other: object) -> bool:
        if other is self.value:
            return True
        if isinstance(other, _Scalar):
            other = other.value
        return type(other) is type(self.value) and other == self.value


def _snapshot(row: dict[str, Any]) -> dict[str, Any]:
    # Copy once on entry. Later comparisons use built-in container equality.
    # 进入历史时仅复制一次，后续通过容器自身的比较来检查前缀。
    seen: dict[int, Any] = {}

    def mark(value: Any) -> Any:
        if type(value) in (int, float, bool):
            return _Scalar(value) if value in (0, 1) else value
        if not isinstance(value, (dict, list, tuple)):
            return value
        key = id(value)
        if key not in seen:
            # Input has already been checked for cycles. Preserve shared subtrees.
            # 输入已排除循环引用，保留重复出现的共享子树。
            if isinstance(value, dict):
                result = {}
                for name, child in value.items():
                    result[name] = mark(child)
                seen[key] = result
            else:
                items = list(map(mark, value))
                seen[key] = tuple(items) if isinstance(value, tuple) else items
        return seen[key]

    saved = mark(row)
    if type(saved.get("step")) is int:
        saved["step"] = _Scalar(saved["step"])
    return saved


def _contains(row: dict[str, Any], target: dict[str, Any]) -> bool:
    """A caller may submit a nested payload as a new top-level record.

    调用方可以将历史记录的内嵌数据作为下一条记录提交。
    """
    pending = [row]
    seen = set()
    while pending:
        value = pending.pop()
        if value is target:
            return True
        if id(value) in seen:
            continue
        seen.add(id(value))
        nested = value.values() if isinstance(value, dict) else value
        pending.extend(v for v in nested if isinstance(v, (dict, list, tuple)))
    return False


@dataclass(frozen=True)
class _Checkpoint:
    """Detached evidence for validating a reused prefix, including pathless logs.

    保存独立的已校验前缀，无参考路径时也能识别历史变更。
    """

    rules: dict[str, Any]
    rows: list[dict[str, Any]]
    last_step: int
    nested: frozenset[int] = frozenset()

    def check_prefix(self, events: list[dict[str, Any]], *, tail_only: bool = False) -> None:
        end = len(self.rows)
        if tail_only and end and len(events) == end:
            unchanged = self.rows[-1] == events[-1]
        else:
            unchanged = self.rows == (events if len(events) == end else events[:end])
        if not unchanged:
            raise ValueError("Previously tracked evidence changed. Replay the complete log")


def _has_credit_or_goal(tracker: PathTracker) -> bool:
    result = tracker.result()
    return any(result.positions) or any(pos is not None for pos in result.goal_positions)


class ProgressBatch:
    """Stage tracker updates and detach old annotations only on reassignment.

    暂存跟踪器更新，仅在重新配对时分离已有标注。
    """

    def __init__(
        self, state: dict[str, Any] | None, events: list[dict[str, Any]],
        validation: dict[str, Any], max_steps: int | None, *, direct: bool = False,
    ) -> None:
        if max_steps is not None:
            validate_step_budget(max_steps)
        self._state = state
        self._events = events
        self._deferred = False
        self.progress = dict(state or {})
        self.history = events.copy()
        self._changed: set[int] = set()
        tracker: PathTracker | None = self.progress.get("tracker")
        if (self.progress.get("max_steps", max_steps) != max_steps
                or (tracker is not None and tracker.max_steps != max_steps)):
            raise ValueError("max_steps cannot change during a tracked episode")
        self.progress["max_steps"] = max_steps
        self.has_path = has_reference_path(validation)
        keys = ("required_events", "reference_paths", "comparison_path_id",
                "event_order", "allow_goal_only_success")
        rules = {k: validation[k] for k in keys if k in validation}
        if not isinstance(rules.get("reference_paths"), Mapping):
            # Compare effective defaults for ordinary declarations. A versioned
            # export must still carry both explicit fields on every step.
            # 普通声明比较生效值。带版本的导出每一步都必须保留两项显式配置。
            rules.setdefault("event_order", "ordered")
            rules.setdefault("allow_goal_only_success", False)
        checkpoint: _Checkpoint | None = self.progress.get("_checkpoint")
        if checkpoint is not None:
            if not same_condition(rules, checkpoint.rules):
                raise ValueError("Scoring rules cannot change during a tracked episode")
            # When direct annotation has never credited anything, repeated misses
            # need only the tail. Check every row before the first gain or settlement.
            # 直接标注首次计分前，连续未命中仅核对末行。首次推进或结算前核对完整前缀。
            self._deferred = (direct and tracker is not None and not checkpoint.nested
                              and len(checkpoint.rows) == len(events)
                              and not _has_credit_or_goal(tracker))
            checkpoint.check_prefix(events, tail_only=self._deferred)
            self._saved = checkpoint
        else:
            self._saved = _Checkpoint(copy_record(rules), [], 0)
        self.first_unseen = len(self._saved.rows)
        self.last_step = self._saved.last_step
        if tracker is not None:
            if not self.has_path or tracker.record_count != self.first_unseen:
                raise ValueError("Tracker and previously tracked evidence disagree")
            self.progress["tracker"] = tracker.copy()
        elif self.has_path:
            if self.first_unseen:
                raise ValueError("Missing tracker for previously tracked evidence")
            self.progress["tracker"] = PathTracker(ReferenceSet.from_validation(self._saved.rules),
                                                   max_steps=max_steps)
        for i in range(self.first_unseen, len(events)):
            if not isinstance(events[i], Mapping):
                raise ValueError("Each evidence record must be a mapping")
            self.history[i] = copy_record(events[i], label="Evidence")

    def writable(self, position: int) -> dict[str, Any]:
        """Only annotation fields and the credits map can change in an old row.

        已计入历史的记录只会改动顶层标注和计分映射。
        """
        row = self.history[position]
        if position < self.first_unseen and position not in self._changed:
            row = self.history[position] = {**row, "path_credits": dict(row.get("path_credits", {}))}
            self._changed.add(position)
        return row

    def commit(self, *, current: dict[str, Any] | None = None) -> None:
        """Direct annotation leaves appending the final row to its caller.

        直接标注时，最后一行由调用方追加。
        """
        if current is not None:
            reuse = ("path_credits" in current or "next_required_event_index" in current
                     or not isinstance(current.get("type"), str))
            if self._deferred:
                tracker = self.progress["tracker"]
                if (reuse or _has_credit_or_goal(tracker)
                        or (tracker.max_steps is not None and tracker.last_step >= tracker.max_steps)):
                    self._saved.check_prefix(self._events)
            # A fresh typed row cannot be a previously annotated row or a map of indices.
            # 之前标注的行带有标记，计分映射则只含整数，普通新记录只需排查嵌套引用。
            candidates = range(self.first_unseen) if reuse else self._saved.nested
            for i in candidates:
                row = self.history[i]
                if (row is current or row.get("path_credits") is current
                        or (i in self._saved.nested and _contains(row, current))):
                    self.history[i] = copy_record(row)
                    self._changed.add(i)
        if self._state is not None:
            saved = self._saved.rows.copy()
            for i in self._changed:
                saved[i] = _snapshot(self.history[i])
            nested = set(self._saved.nested)
            for i in range(self.first_unseen, len(self.history)):
                row = self.history[i]
                saved.append(_snapshot(row))
                # Imported rows can carry arbitrary payloads even in annotation fields.
                # 外部补入的记录即使在标注字段中也可能包含嵌套数据。
                if (i < len(self._events)
                        or ("path_credits" not in row and "next_required_event_index" not in row)
                        or any(isinstance(v, (dict, list, tuple)) and (not self.has_path or k != "path_credits")
                               for k, v in row.items())):
                    nested.add(i)
            last = self.progress["tracker"].last_step if self.has_path else self.last_step
            self.progress["_checkpoint"] = _Checkpoint(self._saved.rules, saved, last, frozenset(nested))
        if current is not None:
            annotated = self.history.pop()
            current.clear()
            for key, value in annotated.items():
                current[key] = value
        if current is None or self._changed or self.first_unseen != len(self.history):
            self._events[:] = self.history
        if self._state is not None:
            self._state.clear()
            self._state.update(self.progress)
