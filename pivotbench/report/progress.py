"""Episode and suite progress measures for reports.

计算报告中的回合进度和套件进度。
"""

from collections import Counter
from collections.abc import Iterable
from statistics import fmean
from typing import Any

from pivotbench.core.recorded import validate_recorded_episode
from pivotbench.diagnostics.comparison import compare_suites
from pivotbench.diagnostics.progress import (
    common_event_delta,
    comparison_prefix,
    credited_requirement_indices,
    recorded_field,
    resolve_scoring_policy,
    stage_progress,
    summarize_progress,
)

__all__ = [
    "common_event_delta", "compare_suites", "comparison_prefix", "event_completion_rows", "stage_progress",
    "summarize_progress",
]


def event_completion_rows(episodes: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group matching tasks, policies and path schemas. Older records describe prefixes.

    按任务、策略和路径定义分组。旧记录的完成数表示前缀长度。
    """
    groups = {}
    for episode in episodes:
        order, allow_goal = resolve_scoring_policy(episode)
        validate_recorded_episode(episode, order, allow_goal)
        metadata = episode.get("metadata", {})
        path_id = recorded_field("selected_path_id", episode, metadata)
        row = (recorded_field("path_progress", episode, metadata) or {}).get(path_id)
        if not row:
            continue
        # The episode-level copies describe the selected path only.
        # 回合层的副本仅描述选中路径，可用于恢复该路径省略的字段。
        ids = recorded_field("required_event_ids", row, episode, metadata)
        if (not isinstance(ids, (list, tuple)) or not ids or len(ids) != row.get("required", len(ids))
                or any(value is not None and not isinstance(value, str) for value in ids)):
            raise ValueError("Missing or invalid required_event_ids for the selected path")
        credited = credited_requirement_indices(
            len(ids), row.get("completed"), row.get("credited_indices"), event_order=order,
        )
        stages = recorded_field("required_event_stages", row, episode, metadata)
        if stages is None:
            stages = [None] * len(ids)
        if (not isinstance(stages, (list, tuple)) or len(stages) != len(ids)
                or any(value is not None and not isinstance(value, str) for value in stages)):
            raise ValueError("Invalid required_event_stages for the selected path")
        key = (episode["scenario_id"], path_id, tuple(ids), tuple(stages), order, allow_goal)
        groups.setdefault(key, []).append(set(credited))
    schemas = Counter((task, path, order, allow) for task, path, _, _, order, allow in groups)
    return [
        {"scenario_id": task, "path_id": path, "event_id": event_id, "semantic_stage": stages[i],
         "event_order": order, "allow_goal_only_success": allow_goal,
         **({"required_event_ids": list(ids), "required_event_stages": list(stages)}
            if schemas[task, path, order, allow_goal] > 1 else {}),
         "event_index": i + 1, "episodes": len(rows), "completion_rate": fmean(i in indices for indices in rows)}
        for (task, path, ids, stages, order, allow_goal), rows in groups.items()
        for i, event_id in enumerate(ids)
    ]
