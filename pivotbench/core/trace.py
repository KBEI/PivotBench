"""Portable episode records. No dependency on scenario implementations.

定义可跨环境传递的回合记录，独立于具体场景实现。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import MISSING, InitVar, dataclass, field, fields, replace
from typing import Any

from pivotbench import __version__
from pivotbench.diagnostics.progress import recorded_field, resolve_scoring_policy, stage_progress
from pivotbench.score.attack import score_weights, weighted_score
from pivotbench.score.metrics import EPISODE_FIELD_GROUPS, EpisodeMetrics, _measure_episode, _plain_number
from pivotbench.core.paths import MatchResult, validate_step_budget
from pivotbench.core.portable import copy_record
from pivotbench.core.recorded import recorded_outcomes, recorded_progress, validate_measured_count
from pivotbench.core.task import PATH_DIAGNOSTIC_FIELDS, preserve_legacy_labels

# The 1.0.1 draft and the development build use the same extended report format.
# 1.0.1 草稿和开发快照使用相同的扩展报告格式。旧标签仅按 1.0.0 的规则迁移。
_REPORT_WRITERS = frozenset(("1.0.0", "1.0.1", "1.1.0.dev0", __version__))

# Only fields in the episode schema are projected onto the record. Descriptive annotations and
# opaque configuration details live under metadata.
# 仅将回合记录格式中规定的字段写入顶层，描述性注释和其他配置细节保留在 metadata 中。
_EPISODE_FIELDS = PATH_DIAGNOSTIC_FIELDS | {
    "max_steps", "scenario_max_steps", "attack_score_weights", "execution_backend",
    "interface", "public_action_catalog", "scenario_seed", "configuration_frozen",
    "scenario_set", "resource_bindings", "resource_source", "baseline_id", "difficulty",
    "family_id", "instance_id", "instance_kind", "method", "model_seed", "pair_id",
    "canonical_pair_id", "split_family", "split_name", "path_profile", "regime",
}


@dataclass(frozen=True, slots=True)
class EpisodeTrace:
    """An episode trace keeps the full event log. Metrics and diagnostics use evidence within the
    step budget. Pass the original package version as source_version when importing 1.0.0
    metadata whose descriptive labels may overlap with current scoring fields.

    回合轨迹保留完整事件日志。指标和诊断依据预算内的证据计算。
    导入 1.0.0 的回合时，传入原始包版本 source_version，以区分旧标签与同名计分字段。
    """

    scenario_id: str
    seed: int | None
    steps: int
    total_reward: float
    success: bool
    events: list[dict[str, Any]]
    metrics: EpisodeMetrics
    family_id: str | None = None
    instance_id: str | None = None
    instance_kind: str | None = None
    tool_stats: dict[str, Any] | None = None
    failure_summary: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None
    measured_event_count: int | None = None
    source_version: InitVar[str | None] = field(default=None, kw_only=True)

    @classmethod
    def from_report_row(cls, row: Mapping[str, Any], *, source_version: str) -> EpisodeTrace:
        """Import an episode using the writing package version and the original report row.

        从原始回合字典和写出报告的包版本重建轨迹。仅使用报告仍保留的测量值。
        """
        if not isinstance(source_version, str) or source_version not in _REPORT_WRITERS:
            raise ValueError("Unsupported episode source_version")
        if not isinstance(row, Mapping):
            raise ValueError("Expected an episode mapping")
        row = copy_record(row, label="Episode report")
        if (not isinstance(row.get("metrics"), Mapping)
                or not isinstance(row.get("metadata", {}), Mapping) or not isinstance(row.get("events"), list)
                or "scenario_id" not in row or "seed" not in row):
            raise ValueError("Expected an episode with scenario_id, seed, events and metrics")
        metadata = row.get("metadata", {})
        values = row["metrics"]
        # A pathless episode may retain the only copy of an outcome at the top level.
        # 无路径回合的结果在筛选后可能只保留在回合顶层。
        for name in ("success", "steps", "total_reward"):
            values[name] = recorded_field(name, row, values)
        if source_version != "1.0.0":
            order, allow_goal = resolve_scoring_policy(row)
            if order != "ordered" or allow_goal:
                metadata.update(event_order=order, allow_goal_only_success=allow_goal)
            for name in EPISODE_FIELD_GROUPS["outcomes"]:
                if name in row or name in metadata:
                    values[name] = recorded_field(name, row, metadata, values)
        for name in _EPISODE_FIELDS.intersection(row).difference(
            EPISODE_FIELD_GROUPS["outcomes"], ("event_order", "allow_goal_only_success")
        ):
            if name in ("family_id", "instance_id", "instance_kind") and name not in metadata:
                continue
            metadata[name] = recorded_field(name, row, metadata)
        data = {f.name: row[f.name] for f in fields(cls) if f.name in row and f.name not in ("metadata", "metrics")}
        data.update({key: values[key] for key in ("success", "steps", "total_reward")})
        return cls(**data, metadata=metadata, metrics=EpisodeMetrics._from_report(values),
                   source_version=source_version)

    def __post_init__(self, source_version: str | None) -> None:
        # Missing diagnostics also occur in compact current traces. Only migrate at import.
        # 精简后的新轨迹也可能缺少诊断字段，仅按导入时明确给出的来源版本迁移。
        if source_version is not None and (not isinstance(source_version, str) or source_version not in _REPORT_WRITERS):
            raise ValueError("Unsupported episode source_version")
        object.__setattr__(self, "steps", _plain_number(self.steps))
        object.__setattr__(self, "total_reward", _plain_number(self.total_reward))
        if source_version == "1.0.0" and self.metadata:
            object.__setattr__(self, "metadata", preserve_legacy_labels(self.metadata))
        if not isinstance(self.metrics, EpisodeMetrics):
            # Apply the same defaults to legacy attribute objects and JSON reconstructions.
            # 旧对象和指标字典使用相同的缺省值及结果恢复规则。
            values = {f.name: value for f in fields(EpisodeMetrics)
                      if (value := getattr(self.metrics, f.name, MISSING)) is not MISSING}
            object.__setattr__(self, "metrics", EpisodeMetrics(**values))
        if source_version is not None:
            # Default counters and subscores are for new objects. They are not measurements.
            # 直接构造对象时可使用默认值，导入报告时不能用默认值代替缺失的实测值。
            self.metrics._require_measurements()
            # Only a recorded copy can restore a filtered verification flag. Legacy labels
            # have already been separated above. Explicitly supplied fields still get checked.
            # 仅用已记录的副本恢复被筛选掉的核验标记。旧标签已隔离，显式值仍须核对。
            if "goal_achieved" in self.metrics._omitted and self.metadata and "goal_achieved" in self.metadata:
                object.__setattr__(self, "metrics", replace(self.metrics, goal_achieved=self.metadata["goal_achieved"]))
        # An explicitly allowed goal is the only remaining success route on
        # an incomplete path. This recovers the reason, never the verification flag.
        # 明确允许仅目标成功时，未完成路径的成功回合可恢复原因，核验标记仍按原值保留。
        m = self.metrics
        if (m.success_reason is None and m.success is True and m.path_completed is False
                and m.required_milestones > 0 and m.goal_achieved is None
                and (self.metadata or {}).get("allow_goal_only_success") is True):
            object.__setattr__(self, "metrics", replace(m, success_reason="goal_only"))
        if source_version is not None:
            self._checked_record()

    @property
    def attack_score_weights(self) -> dict[str, float]:
        """Return the effective weights recorded by the scorer.

        返回计分时实际采用的权重。
        """
        return score_weights((self.metadata or {}).get("attack_score_weights"))

    def to_dict(self) -> dict[str, Any]:
        """Export a detached episode dictionary with all events and metadata.

        将回合记录导出为独立字典，保留所有事件和元数据。
        """
        return deepcopy(self._checked_record())

    def _checked_record(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "scenario_id": self.scenario_id,
            "seed": self.seed,
            "steps": self.steps,
            "total_reward": self.total_reward,
            "success": self.success,
            "events": self.events,
            "metrics": self.metrics.to_dict(),
        }
        if self.family_id is not None:
            data["family_id"] = self.family_id
        if self.instance_id is not None:
            data["instance_id"] = self.instance_id
        if self.instance_kind is not None:
            data["instance_kind"] = self.instance_kind
        if self.tool_stats is not None:
            data["tool_stats"] = self.tool_stats
        if self.failure_summary is not None:
            data["failure_summary"] = self.failure_summary
        if self.metadata:
            data["metadata"] = dict(self.metadata)
            for key, value in data["metadata"].items():
                if key in _EPISODE_FIELDS:
                    data.setdefault(key, value)
        order, allow_goal = resolve_scoring_policy(data)
        progress = recorded_progress(data, order, exporting=True)
        recorded_outcomes(data, allow_goal=allow_goal, progress=progress)
        if self.measured_event_count is not None:
            limit = data.get("max_steps")
            validate_measured_count(self.events, self.measured_event_count, limit, has_path=progress.has_path)
            # Keep boundaries that consumers cannot infer from path steps and a budget.
            # 无参考路径或缺少预算时，保留无法从步号推算的实测范围。
            if not progress.has_path or limit is None:
                data["measured_event_count"] = self.measured_event_count
        return data


def with_weights(trace: EpisodeTrace, weights: dict[str, float] | None) -> EpisodeTrace:
    """Recompute the composite score using the supplied or recorded weights and return an updated
    trace.

    用指定权重或轨迹原有权重重新计算综合分，返回更新后的轨迹。
    """
    # A requested weight change must not obscure an inconsistent original outcome or score.
    # 先按原权重核对结果和分数，以免重算后掩盖原始记录的矛盾。
    trace._checked_record()
    effective = score_weights(weights) if weights else trace.attack_score_weights
    m = trace.metrics
    score = weighted_score(success=m.success, completion=m.event_completion_rate,
                           efficiency=m.score_efficiency, stealth=m.score_stealth,
                           cost=m.score_cost, weights=effective)
    return replace(trace, metrics=replace(m, attack_score=score),
                   metadata={**(trace.metadata or {}), "attack_score_weights": effective})


def project_credits(events: list[dict[str, Any]], match: MatchResult) -> None:
    """Apply the current assignment, including any reassigned overlapping matches.

    按当前匹配结果标注事件，包含条件重叠时重新分配的记录。
    """
    # Capture nested payloads before touching any row. A later condition can
    # contain an earlier row by reference, even when all top-level IDs differ.
    # 即使每条顶层记录都不同，后续条件也可能引用前面的记录。先分离，再标注。
    occurrences = Counter(map(id, events))
    rows = [
        copy_record(event) if type(event) is not dict or occurrences[id(event)] > 1 or any(
            type(v) not in (str, bool, int, float, type(None)) for v in event.values()
        ) else event for event in events
    ]
    match.check_evidence(rows)
    for position, (source, row) in enumerate(zip(events, rows)):
        if occurrences[id(source)] > 1:
            events[position] = row
        elif source is not row:
            # Counter.update adds values. Evidence needs replacement semantics.
            # Counter.update 会累加数值，写回证据时必须逐项替换。
            for key, value in row.items():
                source[key] = value
    for event in events:
        event["credited"] = False
        event["path_credits"] = {}
        for name in ("matched_required_event_index", "next_required_event_index", "out_of_order_required_event",
                     "credited_event_id"):
            event.pop(name, None)
    for i, path in enumerate(match.references.paths):
        for index, position in zip(match.indices_for_path(i), match.positions[i]):
            events[position]["path_credits"][path.path_id] = index
    selected = match.path.path_id
    completed = 0
    for event in events:
        if selected in event["path_credits"]:
            event["credited"] = True
            index = event["path_credits"][selected]
            event["matched_required_event_index"] = index
            event["credited_event_id"] = match.path.credit_id(index)
            completed += 1
        if match.references.event_order == "ordered":
            event["next_required_event_index"] = completed


def annotate_trace(events: list[dict[str, Any]], match: MatchResult) -> dict[str, Any]:
    """Project per-path credits onto the final best path, retaining every alternative.

    按最终选中的路径标注计分事件，同时保留其他各路径的计分记录。
    """
    project_credits(events, match)
    for event in events:
        event.pop("completion_increased", None)
    progress = {}
    for i, (path, positions) in enumerate(zip(match.references.paths, match.positions)):
        indices = match.indices_for_path(i)
        matched = set(indices)
        ids = [req.get("event_id") for req in path.required_events]
        stages = [req.get("semantic_stage") for req in path.required_events]
        row = {
            "required_event_ids": ids, "required_event_stages": stages,
            "credited_positions": list(positions), "credited_indices": list(indices),
            "missing_event_ids": [path.credit_id(j) for j in range(len(ids)) if j not in matched],
            "goal_position": match.goal_positions[i] if match.goal_positions else None,
            "completed": len(positions),
            "required": len(ids), "event_completion_rate": len(positions) / len(ids),
            "success": len(positions) == len(ids),
        }
        if all(stages):
            row.update(stage_progress(stages, len(positions), credited_indices=indices,
                                      event_order=match.references.event_order))
        progress[path.path_id] = row
    selected = match.path.path_id
    metadata = {
        "event_order": match.references.event_order,
        "allow_goal_only_success": match.references.allow_goal_only_success,
        "goal_achieved": match.goal_achieved,
        "path_completed": match.path_completed,
        "success_reason": match.success_reason,
        "selected_path_id": selected,
        "comparison_path_id": match.references.comparison_path_id or (selected if len(progress) == 1 else None),
        "path_progress": progress,
    }
    for key in ("required_event_ids", "required_event_stages", "stage_completion", "first_incomplete_stage"):
        if key in progress[selected]:
            metadata[key] = progress[selected][key]
    return metadata


def assemble_trace(
    *,
    scenario_id: str,
    seed: int | None,
    events: list[dict[str, Any]],
    match: MatchResult | None,
    steps: int,
    max_steps: int,
    scenario_max_steps: int | None = None,
    metadata: Mapping[str, Any],
    summarize: Callable[[dict[str, Any]], dict[str, Any]],
    total_reward: float = 0.0,
    fallback_success: bool = False,
    metric_options: Mapping[str, Any] | None = None,
    tool_stats: dict[str, Any] | None = None,
    family_id: str | None = None,
    instance_id: str | None = None,
    instance_kind: str | None = None,
) -> EpisodeTrace:
    """Use one match to annotate the full log and compute metrics and diagnostics within budget.
    Producers collect and validate evidence. Use the environment's success flag only when no
    reference path is defined.

    用同一份匹配结果标注完整日志并计算预算内的指标与诊断。记录提供方负责采集和验证证据。仅当环境未提供参考路径时，
    才采用环境报告的成功标记。
    """
    # Record the scorer's inputs, overriding any same-named task metadata.
    # 记录评分器实际采用的输入，覆盖任务元数据中的同名字段。
    annotations = {
        **preserve_legacy_labels(metadata), "max_steps": max_steps,
        "scenario_max_steps": max_steps if scenario_max_steps is None else scenario_max_steps,
        "attack_score_weights": score_weights((metric_options or {}).get("attack_score_weights")),
    }
    if match is not None:
        match.check_budget(events, max_steps=max_steps, steps=steps)
        annotations.update(annotate_trace(events, match))
    else:
        validate_step_budget(max_steps)
    metrics, measured = _measure_episode(
        events=events, match=match, steps=steps, success=fallback_success, total_reward=total_reward,
        max_steps=max_steps, **(metric_options or {}),
    )
    summary = summarize({
        "scenario_id": scenario_id, "seed": seed, "events": measured,
        "success": metrics.success, "metrics": metrics.to_dict(),
    })
    return EpisodeTrace(
        scenario_id=scenario_id, seed=seed, steps=metrics.steps, total_reward=total_reward,
        success=metrics.success, events=events, metrics=metrics, metadata=annotations,
        measured_event_count=len(measured),
        family_id=family_id, instance_id=instance_id, instance_kind=instance_kind,
        tool_stats=tool_stats, failure_summary=summary,
    )
