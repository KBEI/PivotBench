"""Stage, stop and common-event measures for ordered reference paths.

按有序参考路径统计阶段完成率、停止位置和共同事件指标。
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from statistics import fmean
from typing import Any


def stage_progress(stages: Sequence[str], completed: int) -> dict[str, Any]:
    """Use the entire stage as denominator, including its unvisited suffix.

    用整个阶段的必需事件数作分母，包括尚未到达的部分。
    """
    if not stages or not 0 <= completed <= len(stages):
        raise ValueError("Invalid credited prefix or empty reference path")
    credited = Counter(stages[:completed])
    return {
        "stage_completion": {s: credited[s] / n for s, n in Counter(stages).items()},
        "first_incomplete_stage": stages[completed] if completed < len(stages) else "done",
    }


def summarize_progress(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Average episode completion fractions by stage and report all tied modal stops.

    对回合的阶段完成率取平均，列出所有并列最常见的停止位置。
    """
    fractions = defaultdict(list)
    stops = Counter()
    for row in rows:
        for stage, value in row["stage_completion"].items():
            fractions[stage].append(value)
        stops[row["first_incomplete_stage"]] += 1
    top = max(stops.values(), default=0)
    return {
        "episodes": sum(stops.values()),
        "stage_completion": {stage: fmean(values) for stage, values in fractions.items()},
        "stage_episodes": {stage: len(values) for stage, values in fractions.items()},
        "stop_counts": dict(stops),
        "modal_stops": sorted(stage for stage, count in stops.items() if count == top),
    }


def comparison_prefix(episode: dict[str, Any]) -> tuple[list[str], int]:
    """Use a predesignated path, independent of which path won the episode.

    按预先指定的比较路径提取已计分前缀，独立于回合最终选中的路径。
    """
    path_id = episode.get("comparison_path_id")
    paths = episode.get("path_progress")
    if not isinstance(path_id, str) or not path_id.strip() or not isinstance(paths, Mapping):
        raise ValueError("A designated comparison_path_id is required for multi-path comparisons")
    row = paths.get(path_id)
    if not isinstance(row, Mapping):
        raise ValueError("The comparison_path_id is missing from path_progress")
    ids = row.get("required_event_ids")
    count = row.get("completed")
    if (not isinstance(ids, (list, tuple)) or not ids
            or any(not isinstance(x, str) or not x or x.strip() != x for x in ids)
            or len(ids) != len(set(ids))
            or type(count) is not int or not 0 <= count <= len(ids)):
        raise ValueError("A comparison requires unique event IDs and valid prefix counts")
    return list(ids), count


def _common_event_measures(canonical: dict[str, Any], variant: dict[str, Any]) -> dict[str, float | int]:
    """Use the same denominator for both sides of one paired comparison.

    对每个配对回合，以两侧共同事件数作为统一分母。
    """
    left, n = comparison_prefix(canonical)
    right, m = comparison_prefix(variant)
    shared = set(left).intersection(right)
    if not shared:
        raise ValueError("The designated paths have no shared event IDs")
    a = len(shared.intersection(left[:n]))
    b = len(shared.intersection(right[:m]))
    return {
        "n_common_events": len(shared),
        "canonical_common_completion": a / len(shared),
        "variant_common_completion": b / len(shared),
        "delta_common_completion": (b - a) / len(shared),
    }


def common_event_delta(canonical: dict[str, Any], variant: dict[str, Any]) -> float:
    """Compare two already paired episode dictionaries over shared IDs.

    对已配对的两个回合，按共同事件标识计算变体与基准的完成率差值。
    """
    return _common_event_measures(canonical, variant)["delta_common_completion"]
