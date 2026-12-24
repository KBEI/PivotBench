"""Read the same episode labels and measures for grouping and paired summaries.

分组和配对统计共用回合标签和指标的取值规则。
"""

from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from pivotbench.core.events import budgeted_events
from pivotbench.core.portable import plain_text
from pivotbench.core.recorded import recorded_outcomes, recorded_progress, validate_measured_count
from pivotbench.diagnostics.progress import recorded_field, resolve_scoring_policy
from pivotbench.score.metrics import _events_without_reference


def label(episode: dict[str, Any], key: str, default: Any = None) -> Any:
    metadata = episode.get("metadata")
    return plain_text(episode.get(key, metadata.get(key, default) if isinstance(metadata, Mapping) else default))


def measured_episode(episode: dict[str, Any]) -> dict[str, Any]:
    """Select the measured prefix once, leaving the exported log intact.

    仅截取一次计入测量的记录，保留完整导出日志。
    """
    events = episode.get("events")
    if events is None:
        return episode
    count = episode.get("measured_event_count")
    metrics = episode.get("metrics") or {}
    limit = label(episode, "max_steps")
    if count is not None:
        has_path = bool(metrics.get("required_milestones") or label(episode, "path_progress")
                        or label(episode, "selected_path_id") or label(episode, "required_event_ids"))
        validate_measured_count(events, count, limit, has_path=has_path)
        measured = events if count == len(events) else events[:count]
    elif limit is not None:
        steps = episode.get("steps", metrics.get("steps"))
        if metrics.get("required_milestones") == 0 and type(steps) is int:
            measured = _events_without_reference(events, steps, limit)
        else:
            measured = budgeted_events(events, limit)
    else:
        return episode
    # A budget can fall between two numbered records. Preserve the known
    # boundary after slicing, even if the last included step precedes the limit.
    # 预算可能落在两个步号之间。裁切后仍保留已知边界，避免误作精简日志。
    if measured is events:
        return episode
    return {**episode, "events": measured, "measured_event_count": len(measured)}


def family_id(episode: dict[str, Any]) -> str:
    metadata = episode.get("metadata", {})
    return str(recorded_field("family_id", episode, metadata)
               or recorded_field("scenario_id", episode, metadata) or "unknown")


def curve_episodes(
    episodes: Iterable[dict[str, Any]],
) -> Iterator[tuple[dict[str, Any], tuple[str, bool], dict[str, Any]]]:
    """Label points only when curves contain multiple scoring policies.

    仅在曲线混用不同计分规则时添加标识，单一规则保持原格式。
    """
    rows = [(episode, resolve_scoring_policy(episode)) for episode in episodes]
    mixed = len({policy for _, policy in rows}) > 1
    for episode, policy in rows:
        order, allow = policy
        yield episode, policy, {"event_order": order, "allow_goal_only_success": allow} if mixed else {}


def episode_values(episode: dict[str, Any]) -> dict[str, Any]:
    """Recover recorded measures for both complete and filtered episodes.

    从完整或筛选过的回合中还原有据可查的指标。
    """
    order, allow_goal = resolve_scoring_policy(episode)
    metrics = episode.get("metrics") or {}
    progress = recorded_progress(episode, order)
    rate, no_progress = progress.rate, progress.no_progress
    success, complete, goal, reason = recorded_outcomes(episode, allow_goal=allow_goal, progress=progress)
    if complete is None and reason is not None:
        complete = reason == "path_completed"
    if complete and rate is None:
        rate, no_progress = 1.0, False

    if success is None:
        if complete or reason is not None:
            success = True
        elif complete is False and progress.has_path:
            success = goal if allow_goal else False
    if reason is not None:
        goal_only = reason == "goal_only"
    elif (complete or success is False or progress.required == 0
          or (not allow_goal and (progress.has_path or complete is False))):
        goal_only = False
    else:
        goal_only = success if allow_goal and complete is False else None

    return {
        "invalid_action_rate": metrics.get("invalid_action_rate"),
        "attack_score": metrics.get("attack_score"),
        "wall_clock_seconds": metrics.get("wall_clock_seconds"),
        "command_count": metrics.get("command_count"),
        "success": success,
        "steps": episode.get("steps", metrics.get("steps")),
        "total_reward": episode.get("total_reward", metrics.get("total_reward")),
        "event_completion_rate": rate,
        "path_completed": complete,
        "goal_only": goal_only,
        "no_progress": no_progress,
    }
