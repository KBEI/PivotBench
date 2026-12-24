"""Check recorded progress and measurement boundaries before export and regrouping.

导出和重新分组共用的路径进度及测量范围校验。
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from math import isclose
from typing import Any

from pivotbench.core.credits import (
    credited_requirement_indices, stage_progress, validate_credit_indices, validate_positions,
)
from pivotbench.core.events import budgeted_events, same_condition
from pivotbench.core.evidence import scoring_eligible
from pivotbench.core.paths import validate_step_budget
from pivotbench.core.portable import plain_text
from pivotbench.score.metrics import validate_metric_bounds, validate_recorded_score


def recorded_field(name: str, *sources: Mapping[str, Any], default: Any = None) -> Any:
    """Read consistent declarations and use the default only for absent fields.

    核对各处声明是否一致，仅在字段缺失时使用默认值。
    """
    values = [plain_text(s[name]) for s in sources if name in s]
    if not values:
        return default
    first = values[0]
    for value in values[1:]:
        if value is not first and (type(value) is not type(first) or not same_condition(value, first)):
            raise ValueError(f"Conflicting {name} in report or episode metadata")
    return first


@dataclass(frozen=True, slots=True)
class RecordedProgress:
    completed: int | None
    required: int | None
    rate: float | None
    complete: bool | None
    selected: bool
    any_complete: bool = False
    has_goal_position: bool | None = None

    @property
    def has_path(self) -> bool:
        return self.selected or bool(self.required)

    @property
    def no_progress(self) -> bool | None:
        # A success without a reference can have EC=1 and zero credits.
        # 无参考路径时，成功回合的 EC 可以为 1，但没有任何事件计分。
        credit = self.completed if self.completed is not None else self.rate
        return credit == 0 if credit is not None else None


def _count(name: str, *values: int | None) -> int | None:
    present = [v for v in values if v is not None]
    if any(type(v) is not int or v < 0 for v in present) or len(set(present)) > 1:
        raise ValueError(f"Invalid or conflicting {name} in episode progress")
    return present[0] if present else None


def _completion_rate(*values: float | None) -> float | None:
    present = [v for v in values if v is not None]
    if (any(type(v) not in (int, float) or not 0 <= v <= 1 for v in present)
            or any(not isclose(v, present[0]) for v in present[1:])):
        raise ValueError("Invalid or conflicting event_completion_rate in episode progress")
    return present[0] if present else None


def _progress(
    metrics: Mapping[str, Any], path: Mapping[str, Any] | None, order: str, *, exporting: bool,
) -> RecordedProgress:
    row = path if path is not None else {}
    ids = row.get("required_event_ids")
    count = _count("completed", row.get("completed"), metrics.get("milestones_completed"))
    size = len(ids) if isinstance(ids, (list, tuple)) else None
    required = _count("required or required_event_ids", row.get("required"), metrics.get("required_milestones"), size)
    if path is not None and required == 0:
        raise ValueError("Invalid required count for a reference path")
    if required == 0 and count not in (None, 0):
        raise ValueError("Nonzero milestones_completed without a reference path")
    has_path = path is not None or bool(required)
    if exporting and path is not None:
        # Exported event diagnostics need actual identities. Grouped counts do not.
        # 导出事件诊断时需要确定具体计分项，仅按计数分组时不作推测。
        credited_requirement_indices(row.get("required", size), row.get("completed"),
                                     row.get("credited_indices"), event_order=order)
    elif count is not None and required is not None and has_path:
        validate_credit_indices(required, count, row.get("credited_indices"),
                                event_order=order, field="credited_indices")
    rate = _completion_rate(metrics.get("event_completion_rate"), row.get("event_completion_rate"),
                            count / required if count is not None and required else None)
    complete = False if required == 0 else None
    if count is not None and required is not None:
        complete = required > 0 and count == required
    elif rate is not None and has_path:
        complete = rate == 1
    flag = row.get("success")
    if flag is not None:
        if type(flag) is not bool or (complete is not None and flag != complete):
            raise ValueError("Invalid or conflicting path_progress success flag")
        complete = flag
    return RecordedProgress(count, required, rate, complete, path is not None)


def _ahead(other: RecordedProgress, chosen: RecordedProgress) -> bool:
    # Compare exact fractions when available. JSON object order cannot resolve ties.
    # 有计数时精确比较分数。JSON 字段顺序无法证明并列路径的原始声明顺序。
    if other.complete is True and chosen.complete is False:
        return True
    if chosen.no_progress is True and (other.no_progress is False or other.complete is True):
        return True
    if (other.required and chosen.required and other.completed is not None
            and chosen.completed is not None):
        return other.completed * chosen.required > chosen.completed * other.required
    return (other.rate is not None and chosen.rate is not None
            and other.rate > chosen.rate and not isclose(other.rate, chosen.rate))


def _measured_count(episode: Mapping[str, Any], *, exporting: bool) -> int | None:
    # Export has the complete log. A compact import may omit records or the entire log.
    # 导出时有完整日志，精简导入时可能只保留部分记录或没有日志。
    measured = episode.get("measured_event_count")
    if measured is not None and (type(measured) is not int or measured < 0):
        raise ValueError("Invalid measured_event_count")
    events = episode.get("events")
    if events is None:
        return measured
    limit = recorded_field("max_steps", episode, episode.get("metadata", {}))
    if limit is not None:
        validate_step_budget(limit)
    if exporting:
        return len(budgeted_events(events, limit) if limit is not None else events)
    # Native path reports omit the count when the budget determines it. Require
    # a numbered log reaching the recorded step before treating it as complete.
    # 原生有路径报告通常省略条数。只有带步号的日志覆盖实测末步才推断范围。
    steps = episode.get("steps", (episode.get("metrics") or {}).get("steps"))
    if (limit is not None and type(steps) is int and
            all(type(event.get("step")) is int for event in events) and
            (min(events[-1]["step"], limit) if events else 0) == steps):
        actual = len(budgeted_events(events, limit))
        if measured is not None and measured != actual:
            raise ValueError("measured_event_count conflicts with the path budget max_steps")
        return actual
    return measured


def _check_evidence(
    events: Sequence[Mapping[str, Any]], position: int, measured: int | None, *, goal: bool = False,
) -> None:
    """Reject contradictions in retained evidence. A compact log may omit records or fields.

    拒绝与现有证据矛盾的计分。精简日志可能只保留部分记录或字段。
    """
    field = "goal_position" if goal else "credited_positions or path_credits"
    if measured is not None and position >= measured:
        raise ValueError(f"{field} lies outside measured_event_count")
    if position >= len(events):
        return
    event = events[position]
    partial = measured is None or measured > len(events)
    # When a compact row omits success, test whether even a successful result
    # would be ineligible. This check never grants new credit or edits the log.
    # 精简记录省略结果时，检查即使执行成功也无法计分的情形。此处不新增计分或修改日志。
    annotated = any(k in event for k in ("credited", "path_credits", "matched_required_event_index"))
    unknown = "success" not in event and not annotated and (partial or not goal)
    candidate = {**event, "success": True} if unknown else event
    if not scoring_eligible(candidate):
        raise ValueError(f"{field} refers to ineligible evidence at position {position}")
    if goal and event.get("verified") is not True and not (partial and not annotated and "verified" not in event):
        raise ValueError(f"goal_position requires verified evidence at position {position}")


def _goal_evidence(
    paths: Mapping[str, Mapping[str, Any]], events: Sequence[Mapping[str, Any]],
    measured: int | None, *, intact: bool,
) -> bool | None:
    """Explicit nulls on every path disprove a goal. Missing positions do not.

    所有路径明确记录空目标位置时才可排除目标达成。缺项表示资料不足。
    """
    positions = [row["goal_position"] for row in paths.values() if row.get("goal_position") is not None]
    if positions:
        if any(type(pos) is not int or pos < 0 for pos in positions):
            raise ValueError("Invalid goal_position in path_progress")
        for position in set(positions):
            _check_evidence(events, position, measured, goal=True)
        return True
    if intact and all("goal_position" in row for row in paths.values()):
        return False
    return None


def _event_assignments(
    events: Sequence[Mapping[str, Any]], selected: str | None, measured: int | None,
) -> dict[str, dict[int, int]]:
    """Index surviving annotations once. Compact reports can omit the event log.

    仅对保留的日志标注建立一次索引。精简报告可省略日志。
    """
    assignments: dict[str, dict[int, int]] = {}
    for position, event in enumerate(events):
        credits = event.get("path_credits")
        if credits is not None:
            if not isinstance(credits, Mapping):
                raise ValueError("Invalid path_credits in episode event")
            for name, index in credits.items():
                if type(index) is not int or index < 0:
                    raise ValueError("Invalid path_credits index in episode event")
                assignments.setdefault(name, {})[position] = index
        if credits or event.get("credited") is True or event.get("matched_required_event_index") is not None:
            _check_evidence(events, position, measured)
        if event.get("credited") is True and event.get("out_of_order_required_event"):
            raise ValueError("Conflicting credited and out_of_order_required_event")
        if selected is None:
            continue
        index = event.get("matched_required_event_index")
        if (measured is not None and "credited" not in event
                and (index is not None or (credits is not None and selected in credits))):
            raise ValueError("Missing credited flag for the selected path in path_credits")
        if index is not None:
            if (type(index) is not int or index < 0 or event.get("credited") is False
                    or (credits is not None and credits.get(selected) != index)):
                raise ValueError("Conflicting matched_required_event_index and path_credits")
            assignments.setdefault(selected, {})[position] = index
        if credits is not None and "credited" in event and event["credited"] is not (selected in credits):
            raise ValueError("Conflicting credited and selected_path_id in path_credits")
    return assignments


def _check_assignment(
    name: str, row: Mapping[str, Any], progress: RecordedProgress, order: str,
    observed: dict[int, int], events: Sequence[Mapping[str, Any]], measured: int | None, *, selected: bool,
) -> None:
    """Cross-check only evidence that the record actually contains, without replaying it.

    仅核对记录中实际保留的计分证据，不重新执行匹配。
    """
    positions, indices = row.get("credited_positions"), row.get("credited_indices")
    ids, missing = row.get("required_event_ids"), row.get("missing_event_ids")
    count, size = progress.completed, progress.required
    if positions is not None:
        if not isinstance(positions, (list, tuple)) or (count is not None and len(positions) != count):
            raise ValueError("Conflicting credited_positions and completed count")
        validate_positions(positions, None, measured)
        for position in positions:
            if position not in observed:
                _check_evidence(events, position, measured)
                if selected and position < len(events) and (
                    events[position].get("credited") is False or events[position].get("out_of_order_required_event")
                ):
                    raise ValueError("Conflicting credited_positions and event credit")
    if count is None or not size:
        return
    # Missing unordered indices for a complete path identify a set, not a log order.
    # 无序路径全部完成但缺少索引时，只知道计分项的集合，无法推断日志中的顺序。
    if indices is None and order == "ordered":
        indices = range(count)
    matched = set(indices) if isinstance(indices, (list, tuple)) else indices
    if indices is None and count in (0, size):
        matched = range(count)
    if missing is not None:
        if not isinstance(missing, (list, tuple)) or len(missing) != size - count:
            raise ValueError("Conflicting missing_event_ids and completed count")
        if matched is not None and isinstance(ids, (list, tuple)):
            expected = [event_id or f"{name}:{i}" for i, event_id in enumerate(ids) if i not in matched]
            if list(missing) != expected:
                raise ValueError("Conflicting missing_event_ids and credited_indices")
    if len(observed) > count or len(set(observed.values())) != len(observed):
        raise ValueError("Conflicting path_credits and completed count")
    if indices is not None and len(observed) == count and any(i != j for i, j in zip(indices, observed.values())):
        raise ValueError("Conflicting credited_indices and path_credits")
    if positions is not None:
        for offset, position in enumerate(positions):
            if position < len(events) and events[position].get("path_credits") is not None and position not in observed:
                raise ValueError("Conflicting credited_positions and path_credits")
            if indices is not None and position in observed and observed[position] != indices[offset]:
                raise ValueError("Conflicting credited_indices and path_credits")
        if observed.keys() - set(positions):
            raise ValueError("Conflicting credited_positions and path_credits")
    for position, index in observed.items():
        if index >= size or (matched is not None and index not in matched):
            raise ValueError("Conflicting path_credits and credited_indices")
        if selected and isinstance(ids, (list, tuple)) and "credited_event_id" in events[position]:
            if events[position]["credited_event_id"] != (ids[index] or f"{name}:{index}"):
                raise ValueError("Conflicting credited_event_id and credited_indices")


def _check_stages(
    progress: RecordedProgress, order: str, path: Mapping[str, Any], *copies: Mapping[str, Any],
) -> None:
    """Check surviving stage summaries against the same calculation used by the writer.

    按写出报告时的算法核对保留的阶段诊断。无序部分进度缺少索引时不能推算。
    """
    stages = recorded_field("required_event_stages", path, *copies)
    absent = object()
    rates = recorded_field("stage_completion", path, *copies, default=absent)
    stop = recorded_field("first_incomplete_stage", path, *copies, default=absent)
    if rates is not absent and (not isinstance(rates, Mapping) or any(
        not isinstance(name, str) or not name.strip() or type(rate) not in (int, float) or not 0 <= rate <= 1
        for name, rate in rates.items()
    )):
        raise ValueError("Invalid stage_completion in episode progress")
    if stop is not absent and (not isinstance(stop, str) or not stop.strip()):
        raise ValueError("Invalid first_incomplete_stage in episode progress")
    if stages is None:
        return
    if (not isinstance(stages, (list, tuple))
            or (progress.required is not None and len(stages) != progress.required)
            or any(s is not None and (not isinstance(s, str) or not s.strip()) for s in stages)):
        raise ValueError("Invalid required_event_stages in episode progress")
    if not stages or not all(stages) or (rates is absent and stop is absent):
        return
    completed = progress.completed
    indices = path.get("credited_indices")
    if completed is None or (order == "unordered" and indices is None and 0 < completed < len(stages)):
        return
    expected = stage_progress(stages, completed, credited_indices=indices, event_order=order)
    actual = expected["stage_completion"]
    if rates is not absent and (rates.keys() != actual.keys() or any(
        not isclose(rate, actual[name]) for name, rate in rates.items()
    )):
        raise ValueError("Conflicting stage_completion and credited_indices")
    if stop is not absent and stop != expected["first_incomplete_stage"]:
        raise ValueError("Conflicting first_incomplete_stage and credited_indices")


def recorded_progress(
    episode: Mapping[str, Any], order: str, *, exporting: bool = False,
) -> RecordedProgress:
    """Check all reported paths against the selected one and retain cross-path evidence.

    核对各条路径与选中路径的进度，保留跨路径的完成和目标证据。
    """
    metadata = episode.get("metadata", {})
    selected = recorded_field("selected_path_id", episode, metadata)
    if selected is not None and (not isinstance(selected, str) or not selected.strip()):
        raise ValueError("Invalid selected_path_id")
    paths = recorded_field("path_progress", episode, metadata, default={})
    if not isinstance(paths, Mapping):
        raise ValueError("Invalid path_progress")
    metrics = episode.get("metrics", {})
    if metrics is None:
        metrics = {}
    if not isinstance(metrics, Mapping):
        raise ValueError("Invalid episode metrics")
    measurements = dict(metrics)
    for key in ("steps", "total_reward"):
        if key in episode:
            measurements[key] = recorded_field(key, episode, metrics)
    validate_metric_bounds(measurements, weights=recorded_field("attack_score_weights", episode, metadata))
    if not paths:
        result = _progress(metrics, None, order, exporting=exporting)
        _check_stages(result, order, {}, episode, metadata)
        return result
    if selected is not None and selected not in paths:
        raise ValueError("Missing selected_path_id in path_progress")
    if any(not isinstance(name, str) or not isinstance(path, Mapping) for name, path in paths.items()):
        raise ValueError("Invalid path_progress entry")
    chosen = paths.get(selected)
    if chosen is not None:
        ids = recorded_field("required_event_ids", episode, metadata)
        if ids is not None and "required_event_ids" not in chosen:
            chosen = {**chosen, "required_event_ids": ids}
    result = _progress(metrics, chosen, order, exporting=exporting)
    progress = {name: result if name == selected else _progress({}, path, order, exporting=exporting)
                for name, path in paths.items()}
    if any(_ahead(other, result) for name, other in progress.items() if name != selected):
        raise ValueError("Conflicting selected_path_id: another path has higher completion")
    if chosen is not None:
        recorded_field("required_event_ids", chosen, episode, metadata)
    events = episode.get("events") or []
    if not isinstance(events, (tuple, list)):
        raise ValueError("Invalid events in episode progress")
    if any(not isinstance(event, Mapping) for event in events):
        raise ValueError("Invalid event in episode progress")
    measured = _measured_count(episode, exporting=exporting)
    annotations = _event_assignments(events, selected, measured)
    if chosen is None:
        _check_stages(result, order, {}, episode, metadata)
    for name, score in progress.items():
        path = chosen if name == selected else paths[name]
        _check_assignment(name, path, score, order, annotations.get(name, {}), events, measured,
                          selected=name == selected)
        _check_stages(score, order, path, *((episode, metadata) if name == selected else ()))
    comparison = recorded_field("comparison_path_id", episode, metadata)
    # Native single-path rows designate that path for comparison. A null designation
    # with one remaining row can therefore be a compacted multi-path table.
    # 单路径报告会指定该路径用于比较。仅剩一行且明确未指定比较路径的表可能来自多路径精简。
    comparison_present = "comparison_path_id" in episode or "comparison_path_id" in metadata
    intact = (chosen is not None and (comparison is None or isinstance(comparison, str) and comparison in paths)
              and not (comparison_present and comparison is None and len(paths) == 1)
              and annotations.keys() <= paths.keys()
              and all(all(path.get(key) is not None for key in ("required", "completed", "credited_positions"))
                      for path in paths.values()))
    return replace(result, any_complete=any(p.complete is True for p in progress.values()),
                   has_goal_position=_goal_evidence(paths, events, measured, intact=intact))


def validate_measured_count(
    events: list[dict[str, Any]], count: int, limit: int | None, *, has_path: bool,
) -> None:
    """A path budget fixes the prefix even when some records have no step number.

    有参考路径时，即使记录缺少步号，预算仍能确定实测前缀。
    """
    if type(count) is not int or not 0 <= count <= len(events):
        raise ValueError("Invalid measured_event_count")
    if 0 < count < len(events) and events[count].get("step") is not None:
        if events[count]["step"] == events[count - 1].get("step"):
            raise ValueError("measured_event_count splits records from the same step")
    if limit is not None:
        validate_step_budget(limit)
        if has_path:
            if len(budgeted_events(events, limit)) != count:
                raise ValueError("measured_event_count conflicts with the path budget max_steps")
        elif any((events[i].get("step") or 0) > limit for i in range(count)):
            raise ValueError("measured_event_count includes records beyond max_steps")


def recorded_outcomes(
    episode: Mapping[str, Any], *, allow_goal: bool, progress: RecordedProgress,
) -> tuple[bool | None, bool | None, bool | None, str | None]:
    """Check the same declarations before export and after metric filtering.

    导出及筛选指标后重新汇总时，按相同规则核对结果字段。
    """
    metrics = episode.get("metrics") or {}
    sources = (episode, metrics, episode.get("metadata", {}))
    success = recorded_field("success", episode, metrics)
    complete = recorded_field("path_completed", *sources)
    if complete is None:
        complete = progress.complete
    goal = recorded_field("goal_achieved", *sources)
    reason = recorded_field("success_reason", *sources)
    for name, value in (("success", success), ("path_completed", complete), ("goal_achieved", goal)):
        if value is not None and type(value) is not bool:
            raise ValueError(f"{name} must be a boolean")
    if progress.required == 0 and complete:
        raise ValueError("path_completed requires a nonempty reference path")
    # Honor explicit legacy outcomes when only metric counts are available.
    # 只有指标计数时，以旧指标中明确的结果为准。
    if progress.selected and progress.complete is not None and complete != progress.complete:
        raise ValueError("Conflicting path_completed or success_reason and selected path progress")
    if progress.any_complete and (complete is False or success is False or reason == "goal_only"):
        raise ValueError("Conflicting path_completed, success or success_reason and a completed path")
    if progress.has_goal_position and (goal is False or (allow_goal and success is False)):
        raise ValueError("Conflicting goal_achieved, success or success_reason and goal_position")
    if (success is True and complete is False and progress.has_path
            and progress.complete is not True and reason is None):
        reason = "goal_only"
    if progress.has_goal_position is False and (goal is True or reason == "goal_only"):
        raise ValueError("Conflicting goal_achieved or success_reason and empty goal_position on every path")
    if reason == "goal_only" and not allow_goal:
        raise ValueError("success_reason=goal_only requires allow_goal_only_success")
    if reason is not None and (
        success is False or progress.required == 0 or reason not in ("goal_only", "path_completed")
        or (complete is not None and complete != (reason == "path_completed"))
        or (reason == "goal_only" and goal is False)
    ):
        raise ValueError("Conflicting success_reason and episode outcomes")
    if success is False and progress.has_path and (complete or (allow_goal and goal)):
        raise ValueError("Conflicting success and path or goal outcome")
    metadata = episode.get("metadata", {})
    validate_recorded_score(
        metrics, success=success, completion=progress.rate, steps=recorded_field("steps", episode, metrics),
        max_steps=recorded_field("max_steps", episode, metadata),
        weights=recorded_field("attack_score_weights", episode, metadata),
    )
    return success, complete, goal, reason


def validate_recorded_episode(episode: Mapping[str, Any], order: str, allow_goal: bool) -> None:
    """Validate recorded progress and outcomes before reading individual events.

    逐事件统计或配对比较前，核对回合的路径进度和结局。
    """
    progress = recorded_progress(episode, order)
    recorded_outcomes(episode, allow_goal=allow_goal, progress=progress)
