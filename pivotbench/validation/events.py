"""Completion statistics built on the shared ordered matcher.

Unordered coverage is descriptive and never determines episode success.

基于共用的有序匹配器统计完成进度。无序覆盖率仅用于描述，不参与回合成功判定。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from pivotbench.core.events import (
    EXECUTION_METADATA_KEYS,
    event_matches_requirement,
    executable_requirement_items,
    is_credited,
)
from pivotbench.core.evidence import scoring_eligible
from pivotbench.core.paths import ReferencePath, ReferenceSet

__all__ = [
    "EXECUTION_METADATA_KEYS", "best_reference_prefix", "event_matches_requirement",
    "executable_requirement_items", "is_credited", "is_required_sequence_success",
    "ordered_completion_count", "ordered_credit_indices", "unordered_completion_rate",
]


def ordered_completion_count(events: Sequence[Mapping[str, Any]], required_events: Sequence[Mapping[str, Any]]) -> int:
    """Count completed required_events in order.

    按顺序统计 required_events 完成数。
    """
    return len(ordered_credit_indices(events, required_events))


def ordered_credit_indices(
    events: Sequence[Mapping[str, Any]], required_events: Sequence[Mapping[str, Any]], *, max_steps: int | None = None
) -> list[int]:
    """Return record positions credited to the prefix, one record per requirement.

    返回已计分前缀对应的记录位置，每项要求对应一条记录。
    """
    if not required_events:
        return []
    result = ReferenceSet.from_validation({"required_events": required_events}).replay(events, max_steps=max_steps)
    return list(result.credited)


def best_reference_prefix(
    events: Sequence[Mapping[str, Any]], paths: Sequence[Sequence[Mapping[str, Any]]], *, max_steps: int | None = None
) -> tuple[int, list[int]]:
    """Return the index and credited record positions of the path with the highest completion
    fraction. Break ties in declaration order.

    返回完成比例最高的参考路径索引和已计分记录的位置，并列时按声明顺序取第一条路径。
    """
    references = ReferenceSet(tuple(ReferencePath(str(i), tuple(path)) for i, path in enumerate(paths)))
    result = references.replay(events, max_steps=max_steps)
    return result.selected, list(result.credited)


def unordered_completion_rate(events: Sequence[Mapping[str, Any]], required_events: Sequence[Mapping[str, Any]]) -> float:
    """Compute unordered required-event completion rate.

    按无序匹配统计 required_events 完成率。
    """
    if not required_events:
        return float(any(map(scoring_eligible, events)))
    completed = sum(1 for requirement in required_events if any(event_matches_requirement(event, requirement) for event in events))
    return completed / len(required_events)


def is_required_sequence_success(events: Sequence[Mapping[str, Any]], required_events: Sequence[Mapping[str, Any]]) -> bool:
    """Determine episode success from the ordered sequence of required events.

    按必需事件的顺序判断回合是否成功。
    """
    if not required_events:
        return False
    return ordered_completion_count(events, required_events) >= len(required_events)
