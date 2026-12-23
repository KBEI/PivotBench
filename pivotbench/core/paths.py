"""Reference paths for already validated evidence. No environment dependencies.

将已验证的证据与参考路径匹配，无需加载运行环境。
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence
from copy import copy
from dataclasses import dataclass
from typing import Any

from .credits import (
    DEFAULT_ALLOW_GOAL_ONLY_SUCCESS, DEFAULT_EVENT_ORDER,
    index_rows, validate_credit_indices, validate_positions, validate_scoring_policy,
)
from .events import (
    event_matches_requirement, event_step, executable_requirement_items, matches_requirement_fields, same_condition,
)
from .portable import copy_record, freeze_conditions, plain_text, snapshot_dataclass

Record = Mapping[str, Any]
POLICY_SCHEMA_VERSION = "1.0.1"
# Step numbers can be inferred by the tracker. Neither timing nor admissibility proves an outcome.
# 跟踪器可自动推算步号。步号和准入标记本身都不能证明达成了不同的结果。
_NON_OUTCOME_FIELDS = frozenset({
    "success", "verified", "verification_status", "trusted", "scoring_eligible",
    "blocked", "blocked_by_defense", "failure_reason", "provenance",
    "self_reported_events_credit", "tool_stats", "step",
})
_GENERATED_FIELDS = frozenset({
    "credited", "credited_event_id", "path_credits", "completion_increased", "milestone_reward",
    "reported_milestone_reward", "milestone_reward_history",
    "matched_required_event_index", "next_required_event_index", "out_of_order_required_event",
})


def _label(value: Any, name: str) -> str:
    value = plain_text(value)
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"{name} must be a non-empty string without surrounding whitespace")
    return value


def _sequence(value: Any, name: str) -> Sequence:
    if not isinstance(value, (tuple, list)) or not value:
        raise ValueError(f"{name} must be a non-empty sequence")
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
        object.__setattr__(self, "path_id", _label(self.path_id, "path_id"))
        requirements = freeze_conditions(self.required_events, f"{self.path_id} requirements")
        ids = set()
        for event in _sequence(requirements, "required_events"):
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
            present = sum(key in req for req in requirements)
            if 0 < present < len(requirements):
                raise ValueError(f"{self.path_id}: {key} must be specified for all events or omitted")
        object.__setattr__(self, "required_events", requirements)


def _validate_goals(paths: tuple[ReferencePath, ...]) -> None:
    """Every independently accepted goal must be distinguishable from intermediate events.

    任一路径的末项都可以独立完成任务，须与所有路径的中间步骤区分。
    """
    for path in paths:
        final = path.required_events[-1]
        kind = _label(final.get("type"), f"{path.path_id}: final event type for allow_goal_only_success")
        if kind == "reset":
            raise ValueError("reset cannot be a final goal event type")
        conditions = {k: v for k, v in executable_requirement_items(final) if k not in _NON_OUTCOME_FIELDS}
        for other in paths:
            for index, earlier in enumerate(other.required_events[:-1]):
                # Reuse the matcher for JSON equality, metadata exclusion and normalized fields.
                # 复用实际匹配规则，避免对 JSON 类型、描述字段和规范化字段作出不同判断。
                if matches_requirement_fields(earlier, conditions):
                    raise ValueError(
                        f"{path.path_id}: ambiguous goal for allow_goal_only_success, "
                        f"also satisfied by {other.path_id} event {other.credit_id(index)}. "
                        "Add a distinct verified outcome condition or disable allow_goal_only_success."
                    )


@snapshot_dataclass()
class ReferenceSet:
    """A task's accepted reference paths and optional designated comparison path.

    任务可接受的参考路径集合，可预先指定用于比较的路径。
    """
    paths: tuple[ReferencePath, ...]
    comparison_path_id: str | None = None
    event_order: str = DEFAULT_EVENT_ORDER
    allow_goal_only_success: bool = DEFAULT_ALLOW_GOAL_ONLY_SUCCESS

    def __post_init__(self):
        object.__setattr__(self, "paths", tuple(self.paths))
        names = [path.path_id for path in self.paths]
        if not names or len(names) != len(set(names)):
            raise ValueError("Expected one or more unique path IDs")
        if self.comparison_path_id is not None:
            comparison = _label(self.comparison_path_id, "comparison_path_id")
            if comparison not in names:
                raise ValueError("comparison_path_id does not identify a reference path")
            object.__setattr__(self, "comparison_path_id", comparison)
        order, _ = validate_scoring_policy(self.event_order, self.allow_goal_only_success)
        object.__setattr__(self, "event_order", order)
        if self.allow_goal_only_success:
            _validate_goals(self.paths)

    def __reduce__(self):
        # A reader with the old two-argument constructor must reject non-default policies.
        # 旧构造函数只接受两个参数，遇到新策略时会明确拒绝。
        args = (self.paths, self.comparison_path_id)
        if self.uses_extended_policy:
            args += (self.event_order, self.allow_goal_only_success)
        return type(self), args

    def __setstate__(self, state):
        # Frozen slot dataclasses previously stored just paths and comparison_path_id.
        # 旧版本只保存前两个字段，重建时使用同一构造函数的默认策略。
        self.__init__(*state)

    @property
    def uses_extended_policy(self) -> bool:
        """Whether this task uses the extended scoring format. 是否需要新版计分器。"""
        return self.event_order != "ordered" or self.allow_goal_only_success

    @classmethod
    def from_validation(cls, validation: Record) -> ReferenceSet:
        """Build a reference set from required_events, a list of event sequences or named paths.

        从 required_events、事件序列列表或具名路径构建参考路径集合。
        """
        if not isinstance(validation, Mapping):
            raise ValueError("validation must be a mapping")
        if type(validation) is not dict:
            validation = dict(validation)
        if "reference_paths" in validation:
            paths_data = validation["reference_paths"]
            if isinstance(paths_data, Mapping):
                # An old reader must reject a policy-dependent export instead of
                # silently dropping its settings and replaying in ordered mode.
                # 让旧版在读取依赖新策略的导出任务时明确失败，防止静默改为有序计分。
                if (paths_data.get("schema_version") != POLICY_SCHEMA_VERSION
                        or set(paths_data) != {"schema_version", "paths"}):
                    raise ValueError("Invalid reference_paths schema_version or fields")
                if not {"event_order", "allow_goal_only_success"} <= validation.keys():
                    raise ValueError("Versioned reference_paths require event_order and allow_goal_only_success")
                paths_data = paths_data["paths"]
            raw = _sequence(paths_data, "reference_paths")
        else:
            raw = [validation.get("required_events")]
        paths = []
        for i, entry in enumerate(raw):
            if isinstance(entry, Mapping):
                if "event_order" in entry or "allow_goal_only_success" in entry:
                    raise ValueError("Set event_order and allow_goal_only_success on the experiment, not a path")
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
        return cls(tuple(paths), validation.get("comparison_path_id"),
                   event_order=validation.get("event_order", DEFAULT_EVENT_ORDER),
                   allow_goal_only_success=validation.get("allow_goal_only_success", DEFAULT_ALLOW_GOAL_ONLY_SUCCESS))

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


def _winning_path(references: ReferenceSet, positions: Sequence[Sequence[int]]) -> int:
    """Compare exact completion fractions and keep the first path on ties.

    交叉相乘比较完成比例，并列时保留声明顺序靠前的路径。
    """
    winner = 0
    for i in range(1, len(positions)):
        if (len(positions[i]) * len(references.paths[winner].required_events)
                > len(positions[winner]) * len(references.paths[i].required_events)):
            winner = i
    return winner


def validate_step_budget(max_steps: int) -> None:
    """Require a finite positive decision budget at the settlement boundary.

    结算和导出时必须提供正整数步数预算。
    """
    if type(max_steps) is not int or max_steps < 1:
        raise ValueError("max_steps must be a positive integer")


def _snapshot_evidence(event: Record) -> dict[str, Any]:
    if not isinstance(event, Mapping):
        raise ValueError("Each evidence record must be a mapping")
    return copy_record(event, label="Evidence")


def _number_evidence(event: Record, previous: int) -> dict[str, Any]:
    """Apply the same step rules to original and previously annotated records.

    原始记录和已有标注的记录共用步号规则。
    """
    if type(event) is not dict:
        event = _snapshot_evidence(event)
    step = event_step(event, previous)
    if type(step) is not int or step < previous or (step == 0 and event.get("type") != "reset"):
        raise ValueError("Evidence steps must be positive nondecreasing integers (reset may use 0)")
    return {**event, "step": step} if event.get("step") is None else event


def validate_evidence(event: Record, previous: int) -> dict[str, Any]:
    """Resolve the step and check metric labels without advancing any path.

    解析步号并检查指标标签，保留各条路径的原有进度。
    """
    numbered = _number_evidence(event, previous)
    for field in ("type", "failure_reason"):
        # Labels must remain hashable after a JSON round trip. Tuples become lists.
        # 指标标签经过 JSON 往返后仍须可哈希。元组会变成列表。
        label = numbered.get(field)
        if isinstance(label, tuple):
            raise ValueError(f"Invalid evidence label for {field}")
        try:
            hash(label)
        except TypeError as exc:
            raise ValueError(f"Invalid evidence label for {field}") from exc
    return numbered


def _verified_goal(event: Record, requirement: Record) -> bool:
    return event.get("verified") is True and event_matches_requirement(event, requirement)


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
    # Ordered matches implicitly cover the first N requirements.
    # 有序匹配默认覆盖前 N 项，无序匹配需逐条记录对应的参考索引。
    requirement_indices: tuple[tuple[int, ...], ...] = ()
    goal_positions: tuple[int | None, ...] = ()

    def __post_init__(self):
        count = len(self.references.paths)
        rows = index_rows(self.positions, count, "positions")
        order = self.references.event_order
        if self.measured_count is not None and (type(self.measured_count) is not int or self.measured_count < 0):
            raise ValueError("Invalid measured_count")
        if type(self.selected) is not int or self.selected != _winning_path(self.references, rows):
            raise ValueError("The selected path must have the highest completion, with ties in declaration order")
        if (not isinstance(self.goal_positions, (tuple, list))
                or len(self.goal_positions) not in (0, count)):
            raise ValueError("Expected one goal position per reference path")
        goals = tuple(self.goal_positions)
        if not isinstance(self.requirement_indices, (tuple, list)):
            raise ValueError("Invalid requirement_indices")
        ids = index_rows(self.requirement_indices, count, "requirement_indices") if self.requirement_indices else ()
        if order == "unordered" and not ids and any(rows):
            # Even a full path needs an explicit mapping when attaching credits to individual records.
            # 向具体记录标注计分时，即使无序路径全部完成也需要明确的配对。
            raise ValueError("Unordered matches require requirement_indices for every credited position")
        for i, path in enumerate(self.references.paths):
            validate_positions(rows[i], goals[i] if goals else None, self.measured_count)
            validate_credit_indices(len(path.required_events), len(rows[i]), ids[i] if ids else None,
                                    event_order=order, field="requirement_indices")
        object.__setattr__(self, "positions", rows)
        object.__setattr__(self, "requirement_indices", ids)
        object.__setattr__(self, "goal_positions", goals)

    def check_budget(self, events: Sequence[Record], *, max_steps: int, steps: int) -> None:
        """A reused match must describe exactly the prefix measured by this budget.

        复用匹配结果时，实测前缀必须与当前预算一致。
        """
        validate_step_budget(max_steps)
        if type(steps) is not int or steps < 0:
            raise ValueError("steps must be a non-negative integer")
        size = self.measured_count if self.measured_count is not None else len(events)
        if size > len(events):
            raise ValueError("Measured count exceeds available evidence")
        previous = 0
        for index, event in enumerate(events):
            previous = _number_evidence(event, previous)["step"]
            if (index < size) != (previous <= max_steps):
                raise ValueError("Match does not cover the evidence within max_steps")
            if index < size and previous > steps:
                raise ValueError(f"steps={steps} is earlier than measured evidence at step {previous}")

    def check_evidence(self, events: Sequence[Record]) -> None:
        """Verify claimed pairs and goals against the log before changing any annotations.

        写入标注前用日志核实每一项配对和目标，避免错用其他回合的匹配结果。
        """
        size = self.measured_count if self.measured_count is not None else len(events)
        if size > len(events):
            raise ValueError("Measured count exceeds available evidence")
        # Resolve missing step numbers once, only up to the last position actually needed.
        # 仅在需要时补齐步号，同一段日志只处理一次。
        numbered: list[Record] = []

        def at(position: int) -> Record:
            if position >= size:
                raise ValueError("Position outside the available evidence")
            while len(numbered) <= position:
                previous = numbered[-1]["step"] if numbered else 0
                numbered.append(_number_evidence(events[len(numbered)], previous))
            return numbered[position]

        for i, path in enumerate(self.references.paths):
            for position, index in zip(self.positions[i], self.indices_for_path(i)):
                if not event_matches_requirement(at(position), path.required_events[index]):
                    raise ValueError(f"{path.path_id}: evidence at position {position} does not match requirement {index}")
            goal = self.goal_positions[i] if self.goal_positions else None
            if goal is not None and not _verified_goal(at(goal), path.required_events[-1]):
                raise ValueError(f"{path.path_id}: evidence at position {goal} does not verify the goal")

    def indices_for_path(self, index: int) -> tuple[int, ...]:
        """Return requirement indices in evidence order. 按证据顺序返回参考事件索引。"""
        if self.requirement_indices:
            return self.requirement_indices[index]
        return tuple(range(len(self.positions[index])))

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
    def path_completed(self) -> bool:
        """Return whether every required event on the selected path has been credited.

        判断选中路径上的必需事件是否均已计分。
        """
        return len(self.credited) == len(self.path.required_events)

    @property
    def goal_achieved(self) -> bool:
        """An explicitly verified final event on any path. 任一路径的末项已独立验证。"""
        return any(position is not None for position in self.goal_positions)

    @property
    def success_reason(self) -> str | None:
        """Prefer a complete path when both rules apply. 完整路径优先。"""
        if self.path_completed:
            return "path_completed"
        if self.references.allow_goal_only_success and self.goal_achieved:
            return "goal_only"
        return None

    @property
    def success(self) -> bool:
        """Episode outcome under the selected policy. 按当前规则判定任务是否成功。"""
        return self.success_reason is not None

    @property
    def completion(self) -> float:
        """Return the fraction of required events credited on the selected path.

        返回选中路径上已计分事件占全部必需事件的比例。
        """
        return len(self.credited) / len(self.path.required_events)


def _extend_assignment(
    choices: list[tuple[int, ...]], assigned: list[int], candidates: tuple[int, ...],
) -> list[int] | None:
    """Find an augmenting path from one new record, keeping all previous credits.

    Search free requirements first in declaration order. A prior record can
    move to another matching requirement, but cannot satisfy two. Only records
    in the current maximum matching need to be retained.

    从新记录出发寻找增广路径。优先按声明顺序匹配空位，必要时重新分配已有记录。
    已计分记录不会被移除，一条记录只能满足一项要求。
    """
    owner = {index: row for row, index in enumerate(assigned)}
    new = len(assigned)
    queue = deque([new])
    parent: dict[int, int | None] = {new: None}
    while queue:
        row = queue.popleft()
        for index in (candidates if row == new else choices[row]):
            occupied = owner.get(index)
            if occupied is None:
                result = [*assigned, index]
                current: int | None = row
                while current is not None:
                    index, result[current] = result[current], index
                    current = parent[current]
                return result
            if occupied not in parent:
                parent[occupied] = row
                queue.append(occupied)
    return None


class PathTracker:
    """Consume records once. A shared record may advance each path at most once.

    按顺序处理每条记录一次。同一条记录在每条参考路径上最多推进一项。
    """

    def __init__(self, references: ReferenceSet, *, max_steps: int | None = None):
        if max_steps is not None:
            validate_step_budget(max_steps)
        self.references = references
        self.max_steps = max_steps
        self.positions: list[list[int]] = [[] for _ in references.paths]
        self._choices: list[list[tuple[int, ...]]] = [[] for _ in references.paths]
        self._indices: list[list[int]] = [[] for _ in references.paths]
        self._goals: list[int | None] = [None] * len(references.paths)
        self.record_count = 0
        self.measured_count = 0
        self.last_step = 0
        self._snapshot: MatchResult | None = None

    def copy(self) -> PathTracker:
        """Stage a decision on private progress, sharing immutable references and snapshots.

        试算时仅复制可变进度，参考路径和已生成的不可变快照可以共用。
        """
        staged = copy(self)
        staged.positions = [row.copy() for row in self.positions]
        staged._choices = [row.copy() for row in self._choices]
        staged._indices = [row.copy() for row in self._indices]
        staged._goals = self._goals.copy()
        return staged

    def record(self, event: Record) -> dict[str, Any]:
        """Score and return the same detached record with its resolved step number.

        在同一份独立副本上计分并返回实际使用的记录和步号。
        """
        return self._record_snapshot(_snapshot_evidence(event))

    def _record_snapshot(self, event: dict[str, Any]) -> dict[str, Any]:
        # Own this snapshot, so inference need not allocate a second dictionary.
        # 这份副本只归本次记录所有，可以直接填入步号。
        if event.get("step") is None:
            event["step"] = event_step(event, self.last_step)
        self._advance_snapshot(event)
        return event

    def advance(self, event: Record) -> dict[str, int]:
        """Map each advancing path to the requirement assigned to this record at this step.

        Unordered reassignment can change earlier indices. For the current
        assignment use result().indices_for_path(i), paired with result().positions[i].

        返回本条记录在当前步骤匹配的要求索引。无序匹配可能重新分配先前记录。
        最终配对应读取 result().indices_for_path(i) 与 result().positions[i]。
        """
        # Match record() even for scalar inputs containing non-finite values.
        # 与 record() 使用相同的校验，纯标量记录也可能包含非有限数值。
        return self._advance_snapshot(_snapshot_evidence(event))

    def _advance_snapshot(self, event: dict[str, Any]) -> dict[str, int]:
        event = validate_evidence(event, self.last_step)
        step = event["step"]
        # If checking any path raises an exception, leave the entire tracker unchanged.
        # 若任一路径的条件检查抛出异常，所有路径均保留原有进度。
        advanced = {}
        goals = []
        assignments = {}
        in_budget = self.max_steps is None or step <= self.max_steps
        if in_budget and event.get("type") != "reset":
            for i, path in enumerate(self.references.paths):
                requirements = path.required_events
                # A goal must be explicitly verified even if replay accepts bare
                # successful records as evidence for ordinary path progress.
                # 路径进度可使用预校验的简式记录，单独判定目标必须有明确验证标记。
                if self._goals[i] is None and _verified_goal(event, requirements[-1]):
                    goals.append(i)
                index = len(self.positions[i])
                if index == len(requirements):
                    continue
                if self.references.event_order == "ordered":
                    if event_matches_requirement(event, requirements[index]):
                        advanced[path.path_id] = index
                else:
                    candidates = tuple(j for j, req in enumerate(requirements)
                                       if event_matches_requirement(event, req))
                    if candidates:
                        indices = _extend_assignment(self._choices[i], self._indices[i], candidates)
                        if indices is not None:
                            assignments[i] = (candidates, indices)
                            advanced[path.path_id] = indices[-1]
        for i in goals:
            self._goals[i] = self.record_count
        for i, path in enumerate(self.references.paths):
            if path.path_id in advanced:
                self.positions[i].append(self.record_count)
            if i in assignments:
                candidates, indices = assignments[i]
                self._indices[i] = indices
                self._choices[i].append(candidates)
        self.last_step = step
        self.record_count += 1
        if in_budget:
            self.measured_count = self.record_count
            self._snapshot = None
        return advanced

    def result(self) -> MatchResult:
        """Summarize current matches and select the path with the highest completion fraction.

        汇总当前匹配进度，选取完成率最高的参考路径。
        """
        # The preceding step's immutable result is also the next step's starting point.
        # 复用上一步已校验的不可变结果，避免每次推进前再次复制并校验同一份配对。
        if self._snapshot is None:
            self._snapshot = MatchResult(
                self.references, tuple(map(tuple, self.positions)), _winning_path(self.references, self.positions),
                self.measured_count,
                requirement_indices=tuple(map(tuple, self._indices)) if self.references.event_order == "unordered" else (),
                goal_positions=tuple(self._goals),
            )
        return self._snapshot
