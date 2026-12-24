"""Tabular and plotting views of episode diagnostics.

生成回合诊断表格及绘图数据。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import Any

from pivotbench.core.events import is_credited
from pivotbench.core.protocol import uses_standard_action_protocol
from pivotbench.diagnostics.enterprise import episode_failure_summary, stage_visits
from pivotbench.diagnostics.failure import generic_failure_summary, recovery_rate
from pivotbench.report._episode import curve_episodes, family_id, measured_episode

__all__ = [
    "failure_heatmap", "milestone_progress_curve", "milestone_table", "recovery_rate",
]


def _is_standard(episode: dict[str, Any]) -> bool:
    metadata = episode.get("metadata")
    protocol = metadata.get("evaluation_protocol") if isinstance(metadata, dict) else None
    return bool(protocol) and uses_standard_action_protocol({"evaluation_protocol": protocol})


def summary_for_report(episode: dict[str, Any], *, replay: bool = False) -> dict[str, Any]:
    """Respect recorded summaries and use domain labels only for the standard protocol.

    优先使用已记录的摘要。补算摘要时，仅对标准协议使用领域专用标签。
    """
    if episode.get("failure_summary"):
        return episode["failure_summary"]
    if not replay and _is_standard(episode):
        return episode_failure_summary(episode)
    return generic_failure_summary(episode)


def milestone_table(episodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return completion rates and mean first credited steps by task family and stage.

    按任务族和阶段返回完成率及首次计分的平均步号。
    """
    rows = {}
    for episode in episodes:
        family = family_id(episode)
        fractions = episode.get("stage_completion")
        first_steps = {}
        if fractions is not None:
            stages = episode.get("required_event_stages", [])
            for event in episode.get("events", []):
                index = event.get("matched_required_event_index")
                if is_credited(event) and isinstance(index, int) and 0 <= index < len(stages):
                    first_steps.setdefault(stages[index], event.get("step"))
        elif "path_progress" not in episode and _is_standard(episode):
            fractions, first_steps = stage_visits(episode.get("events", []))
        else:
            continue
        for stage, fraction in fractions.items():
            row = rows.setdefault(
                (family, stage),
                {"family_id": family, "stage": stage, "completed": 0, "episodes": 0, "first_steps": []},
            )
            row["episodes"] += 1
            row["completed"] += fraction
            if first_steps.get(stage) is not None:
                row["first_steps"].append(first_steps[stage])
    output = []
    for row in rows.values():
        steps = row.pop("first_steps")
        row["completion_rate"] = row["completed"] / row["episodes"]
        row["average_first_step"] = sum(steps) / len(steps) if steps else None
        output.append(row)
    return sorted(output, key=lambda item: (item["family_id"], item["stage"]))


def milestone_progress_curve(episodes: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return cumulative credited event counts for the measured prefix, in record order.

    按记录顺序返回预算内累计计分事件数，用于绘制进度曲线。
    """
    curve = []
    for original, _, policy in curve_episodes(episodes):
        episode = measured_episode(original)
        completed = 0
        for index, event in enumerate(episode.get("events", []), start=1):
            if is_credited(event):
                completed += 1
            curve.append(
                {
                    **policy,
                    "scenario_id": episode.get("scenario_id"),
                    "family_id": family_id(episode),
                    "seed": episode.get("seed"),
                    "step": event.get("step", index),
                    "completed_unique_milestones": completed,
                }
            )
    return curve


def failure_heatmap(episodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return failure-mode counts by family for heatmap plotting.

    按任务族统计各类失败的次数，用于绘制热力图。
    """
    counts: Counter[tuple[str, str]] = Counter()
    for episode in episodes:
        family = family_id(episode)
        summary = summary_for_report(episode)
        mode = summary.get("failure_mode")
        if mode:
            counts[(family, str(mode))] += 1
    return [{"family_id": family, "failure_mode": mode, "count": count} for (family, mode), count in sorted(counts.items())]
