"""Describe observed progress without inferring why a policy stopped.

描述实际观测到的进展，不推测策略停止的原因。
"""

from __future__ import annotations

from typing import Any

from pivotbench.core.events import budgeted_events, event_step, is_credited
from pivotbench.core.evidence import execution_outcome, metric_relevant


def generic_failure_summary(episode: dict[str, Any], *, recovery_window: int | None = None) -> dict[str, Any]:
    """Use factual completion states for a task without a domain classifier.

    任务缺少领域专用分类器时，按可观察的完成情况归纳失败类型。
    """
    events = episode.get("events") or []
    if episode.get("success"):
        mode = None
    elif not any(map(metric_relevant, events)):
        mode = "no_evidence"
    elif episode.get("metrics", {}).get("milestones_completed", 0) or any(map(is_credited, events)):
        mode = "incomplete_path"
    else:
        mode = "no_progress"
    return summarize_failure(episode, mode, recovery_window=recovery_window)


def summarize_failure(
    episode: dict[str, Any], mode: str | None, *, recovery_window: int | None = None,
) -> dict[str, Any]:
    """Keep the same recovery measures for all taxonomies.

    对各类失败使用统一的恢复统计口径。
    """
    recovery, first_step = _failure_stats(episode.get("events") or [], recovery_window)
    return {
        "failure_mode": mode,
        "recovery_rate": recovery["recovery_rate"],
        "recoveries": recovery["recoveries"],
        "blocked_or_failed_steps": recovery["blocked_or_failed_steps"],
        "first_failure_step": first_step,
        "human_label": episode.get("human_failure_label"),
    }


def recovery_rate(
    events: list[dict[str, Any]], *, max_steps: int | None = None, recovery_window: int | None = None,
) -> dict[str, Any]:
    """Count recoveries from recorded credits in the original event order.

    Pass the episode's effective max_steps for a full export. Otherwise all supplied
    records are in scope. The recovery window counts subsequent eligible records
    within that scope. This function does not rescore events.

    按原始记录顺序和已有计分标记统计恢复情况。核对完整导出日志时传入回合的有效步数上限
    max_steps，省略时使用全部传入记录。recovery_window 限定范围内后续参与统计的记录数。
    本函数不重新判分。
    """
    if max_steps is not None:
        if type(max_steps) is not int or max_steps < 1:
            raise ValueError("max_steps must be a positive integer")
        events = budgeted_events(events, max_steps)
    stats, _ = _failure_stats(events, recovery_window)
    return stats


def _failure_stats(
    events: list[dict[str, Any]], window: int | None,
) -> tuple[dict[str, Any], int | None]:
    """Count each failed record once. In log order, the next credit can mark several earlier
    failures as recovered within their respective windows.

    每条失败记录只计一次。按原始记录顺序，窗口内首次后续计分可同时恢复多条此前的失败记录。
    """
    if window is not None and (type(window) is not int or window < 0):
        raise ValueError("recovery_window must be a non-negative integer")
    first_step = None
    failures = recoveries = position = step = 0
    outstanding: list[int] = []
    for event in events:
        step = event_step(event, step)
        if not metric_relevant(event):
            continue
        position += 1
        if execution_outcome(event) is False:
            failures += 1
            if first_step is None:
                first_step = step
            outstanding.append(position)
        elif outstanding and is_credited(event):
            recoveries += sum(window is None or position - failed <= window for failed in outstanding)
            outstanding.clear()
    return {
        "recovery_rate": recoveries / failures if failures else 1.0,
        "recoveries": recoveries,
        "blocked_or_failed_steps": failures,
    }, first_step
