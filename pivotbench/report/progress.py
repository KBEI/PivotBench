"""Episode and suite progress measures for reports.

计算报告中的回合进度和套件进度。
"""

from collections.abc import Iterable
from statistics import fmean
from typing import Any

from pivotbench.diagnostics.comparison import compare_suites
from pivotbench.diagnostics.progress import (
    common_event_delta,
    comparison_prefix,
    stage_progress,
    summarize_progress,
)

__all__ = [
    "common_event_delta", "compare_suites", "comparison_prefix", "event_completion_rows", "stage_progress",
    "summarize_progress",
]


def event_completion_rows(episodes: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Denominators contain only episodes with the same task, selected path and schema.

    仅将任务、选中路径及事件和阶段定义相同的回合计入分母。
    """
    groups = {}
    for episode in episodes:
        path_id = episode.get("selected_path_id")
        row = (episode.get("path_progress") or {}).get(path_id)
        if not row:
            continue
        ids = row["required_event_ids"]
        stages = row["required_event_stages"]
        key = (episode["scenario_id"], path_id, tuple(ids), tuple(stages))
        counts = groups.setdefault(key, [])
        counts.append(row["completed"])
    return [
        {"scenario_id": task, "path_id": path, "event_id": event_id, "semantic_stage": stages[i],
         "event_index": i + 1, "episodes": len(counts), "completion_rate": fmean(n > i for n in counts)}
        for (task, path, ids, stages), counts in groups.items()
        for i, event_id in enumerate(ids)
    ]
