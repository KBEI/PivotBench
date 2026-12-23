"""Portable episode records. No dependency on scenario implementations.

定义可跨环境传递的回合记录，独立于具体场景实现。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass, replace
from typing import Any

from pivotbench.diagnostics.progress import stage_progress
from pivotbench.score.attack import score_weights, weighted_score
from pivotbench.score.metrics import EpisodeMetrics, _measure_episode
from pivotbench.core.paths import MatchResult, validate_step_budget
from pivotbench.core.portable import copy_record
from pivotbench.core.task import PATH_DIAGNOSTIC_FIELDS, preserve_legacy_labels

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
    step budget.

    回合轨迹保留完整事件日志。指标和诊断依据预算内的证据计算。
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
            for key, value in self.metadata.items():
                if key in _EPISODE_FIELDS:
                    data.setdefault(key, value)
        return deepcopy(data)


def with_weights(trace: EpisodeTrace, weights: dict[str, float] | None) -> EpisodeTrace:
    """Recompute the composite score using the supplied or recorded weights and return an updated
    trace.

    用指定权重或轨迹原有权重重新计算综合分，返回更新后的轨迹。
    """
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
