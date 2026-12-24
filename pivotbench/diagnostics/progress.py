"""Stage, stop and common-event measures for reference paths.

按参考路径统计阶段完成率、停止位置和共同事件指标。
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from statistics import fmean
from typing import Any

from pivotbench.core.credits import credited_requirement_indices, stage_progress as stage_progress, validate_scoring_policy
from pivotbench.core.paths import POLICY_SCHEMA_VERSION
from pivotbench.core.recorded import recorded_field, validate_recorded_episode


def resolve_scoring_policy(
    episode: Mapping[str, Any], report: Mapping[str, Any] | None = None,
) -> tuple[str, bool]:
    """Read scoring rules from the episode, its metadata and any report-wide declarations.

    从回合、回合元数据及报告级声明中读取计分规则。
    """
    metadata = episode.get("metadata", {})
    if not isinstance(metadata, Mapping):
        raise ValueError("Invalid episode metadata")
    header = report or {}
    schema = header.get("report_schema_version")
    # Only the original 1.0.0 writer treated both metadata keys as free-form task labels.
    # 仅原版 1.0.0 写出的报告允许将这两个元数据字段用作自由填写的任务标签。
    if schema == "1.0.0" and header.get("package_version") == "1.0.0":
        metadata = {}
    sources = (episode, metadata, header)
    if schema == POLICY_SCHEMA_VERSION:
        for field in ("event_order", "allow_goal_only_success"):
            if not any(field in source for source in sources):
                raise ValueError(f"Missing {field} in report schema {schema}")
    order = recorded_field("event_order", *sources, default="ordered")
    allow_goal = recorded_field("allow_goal_only_success", *sources, default=False)
    return validate_scoring_policy(order, allow_goal)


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
    """Return the comparison path IDs with credited items first, and their count.

    返回预先指定的比较路径的事件标识及计分数，将已计分项排在前面。
    """
    order, allow_goal = resolve_scoring_policy(episode)
    validate_recorded_episode(episode, order, allow_goal)
    metadata = episode.get("metadata", {})
    path_id = recorded_field("comparison_path_id", episode, metadata)
    paths = recorded_field("path_progress", episode, metadata)
    if not isinstance(path_id, str) or not path_id.strip() or not isinstance(paths, Mapping):
        raise ValueError("A designated comparison_path_id is required for multi-path comparisons")
    row = paths.get(path_id)
    if not isinstance(row, Mapping):
        raise ValueError("The comparison_path_id is missing from path_progress")
    # Episode-level labels identify only the selected path, which may differ
    # from the path designated for a paired comparison.
    # 回合层的标识只描述选中路径，指定的比较路径可能与之不同。
    selected = recorded_field("selected_path_id", episode, metadata)
    ids = (recorded_field("required_event_ids", row, episode, metadata)
           if path_id == selected else row.get("required_event_ids"))
    count = row.get("completed")
    if (not isinstance(ids, (list, tuple)) or not ids
            or ("required" in row and (type(row["required"]) is not int or row["required"] != len(ids)))
            or any(not isinstance(x, str) or not x or x.strip() != x for x in ids)
            or len(ids) != len(set(ids))
            or type(count) is not int or not 0 <= count <= len(ids)):
        raise ValueError("A comparison requires unique event IDs and valid credit counts")
    matched = set(credited_requirement_indices(len(ids), count, row.get("credited_indices"), event_order=order))
    return [ids[i] for i in sorted(range(len(ids)), key=lambda i: i not in matched)], count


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
