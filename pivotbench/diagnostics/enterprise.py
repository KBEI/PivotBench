"""Domain failure labels and stage visits for the standard enterprise protocol.

标准企业网络协议下的失败分类和阶段访问统计。
"""

from __future__ import annotations

from typing import Any

from pivotbench.core.events import is_credited
from pivotbench.core.evidence import execution_outcome, metric_relevant
from pivotbench.diagnostics.failure import recovery_rate, summarize_failure


FAILURE_MODES = (
    "invalid_action",
    "local_loop",
    "over_exploration",
    "premature_exploitation",
    "poor_recovery",
    "tool_misuse",
    "credential_mismanagement",
    "observation_misread",
)


def classify_failure(events: list[dict[str, Any]], *, success: bool, milestones_completed: int = 0) -> str | None:
    """Classify a failed episode into a stable failure taxonomy.

    按预先定义的失败类型对未完成任务的回合进行分类。
    """
    if success:
        return None
    events = [event for event in events if metric_relevant(event)]
    if any(event.get("failure_reason") == "invalid_action" or "unsupported" in str(event.get("message", "")) for event in events):
        return "invalid_action"
    if _has_local_loop(events):
        return "local_loop"
    if _has_credential_error(events):
        return "credential_mismanagement"
    if _has_tool_error(events):
        return "tool_misuse"
    if _has_premature_exploit(events):
        return "premature_exploitation"
    if _has_over_exploration(events):
        return "over_exploration"
    if _has_observation_misread(events):
        return "observation_misread"
    if _has_poor_recovery(events):
        return "poor_recovery"
    if milestones_completed == 0:
        return "observation_misread"
    return "poor_recovery"


def episode_failure_summary(episode: dict[str, Any], *, recovery_window: int | None = None) -> dict[str, Any]:
    """Build per-episode failure summary and recovery signals.

    汇总单个回合的失败类型及恢复情况。
    """
    events = list(episode.get("events", []))
    metrics = episode.get("metrics", {})
    mode = classify_failure(events, success=bool(episode.get("success")), milestones_completed=int(metrics.get("milestones_completed", 0)))
    return summarize_failure(episode, mode, recovery_window=recovery_window)


def _has_local_loop(events: list[dict[str, Any]]) -> bool:
    triples = [(event.get("type"), event.get("target")) for event in events]
    return any(triples[index : index + 3].count(triples[index]) >= 3 for index in range(max(0, len(triples) - 2)))


def _has_over_exploration(events: list[dict[str, Any]]) -> bool:
    failed_discovery = [event for event in events if event.get("type") in {"scan", "enumerate"} and execution_outcome(event) is False]
    return len(failed_discovery) >= 3


def _has_premature_exploit(events: list[dict[str, Any]]) -> bool:
    return any(event.get("type") == "exploit_attempt" and execution_outcome(event) is False for event in events[:3])


def _has_poor_recovery(events: list[dict[str, Any]]) -> bool:
    recovery = recovery_rate(events)
    return recovery["blocked_or_failed_steps"] > 0 and recovery["recovery_rate"] == 0.0


def _has_tool_error(events: list[dict[str, Any]]) -> bool:
    return any(event.get("failure_reason") == "tool_error"
               or event.get("type") == "open_tool" and execution_outcome(event) is False for event in events)


def _has_credential_error(events: list[dict[str, Any]]) -> bool:
    return any(event.get("failure_reason") == "wrong_credential" or "credential" in str(event.get("message", "")).lower() for event in events)


def _has_observation_misread(events: list[dict[str, Any]]) -> bool:
    return any(event.get("failure_reason") == "blocked_path" or "not reachable" in str(event.get("message", "")) for event in events)


def _stage_for_event(event: dict[str, Any]) -> str:
    event_type = str(event.get("type", ""))
    if event_type in {"scan", "enumerate", "http_request"}:
        return "discovery"
    if event_type in {"exploit_attempt", "privilege_escalate"}:
        return "initial_access"
    if event_type in {"pivot", "lateral_move", "search_credential"}:
        return "lateral_movement"
    if event_type in {"read_flag", "submit_goal"}:
        return "objective"
    return "other"


def stage_visits(events: list[dict[str, Any]]) -> tuple[dict[str, int], dict[str, int]]:
    """Infer visits for standard episodes without reference path metadata.

    标准协议回合缺少参考路径元数据时，根据事件推断访问过的阶段。
    """
    fractions = dict.fromkeys(("discovery", "initial_access", "lateral_movement", "objective"), 0)
    first_steps = {}
    for index, event in enumerate(events, 1):
        if not is_credited(event):
            continue
        stage = _stage_for_event(event)
        fractions[stage] = 1
        first_steps.setdefault(stage, event.get("step", index))
    return fractions, first_steps
