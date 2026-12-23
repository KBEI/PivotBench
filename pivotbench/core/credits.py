"""Structural rules for matching evidence to requirements, shared by scoring and reports.

计分和报告读取共用的证据位置与要求索引校验。
"""

from collections import Counter
from collections.abc import Sequence
from typing import Any

DEFAULT_EVENT_ORDER = "ordered"
DEFAULT_ALLOW_GOAL_ONLY_SUCCESS = False


def validate_event_order(value: object) -> str:
    # String enums can format differently from their JSON value. Always return a
    # built-in string so YAML, JSON and report keys describe the same policy.
    # 字符串枚举的显示名可能不同于其 JSON 值。统一返回内置字符串。
    if not isinstance(value, str) or str.__str__(value) not in ("ordered", "unordered"):
        raise ValueError("event_order must be 'ordered' or 'unordered'")
    return str.__str__(value)


def _goal_option(value: object) -> bool:
    if type(value) is not bool:
        raise ValueError("allow_goal_only_success must be a boolean")
    return value


def validate_scoring_policy(event_order: object, allow_goal_only_success: object) -> tuple[str, bool]:
    """Validate both switches independently of the presence of reference paths."""
    return validate_event_order(event_order), _goal_option(allow_goal_only_success)


def scoring_overrides(
    event_order: str | None = None, allow_goal_only_success: bool | None = None,
) -> dict[str, str | bool]:
    """Only None inherits. Explicit ordered and False are both meaningful overrides.

    只有 None 表示继承。显式的 ordered 和 False 均可覆盖下层配置。
    """
    values: dict[str, str | bool] = {}
    if event_order is not None:
        values["event_order"] = validate_event_order(event_order)
    if allow_goal_only_success is not None:
        values["allow_goal_only_success"] = _goal_option(allow_goal_only_success)
    return values


def validate_credit_indices(
    size: int, completed: int, indices: Sequence[int] | None, *, event_order: str, field: str,
) -> None:
    """Check a one-to-one assignment. Callers decide when missing indices can be inferred.

    校验一对一分配。调用方根据用途决定何时可推算缺失的索引。
    """
    validate_event_order(event_order)
    if type(size) is not int or size < 1 or type(completed) is not int or not 0 <= completed <= size:
        raise ValueError("Invalid credit count or empty reference path")
    if indices is None:
        return
    if (not isinstance(indices, (tuple, list)) or len(indices) != completed
            or any(type(i) is not int or not 0 <= i < size for i in indices)):
        raise ValueError(f"Invalid {field}")
    if event_order == "ordered":
        if any(i != expected for expected, i in enumerate(indices)):
            raise ValueError(f"Ordered {field} must be a consecutive prefix starting at zero")
    elif len(set(indices)) != completed:
        raise ValueError(f"Duplicate {field}")


def credited_requirement_indices(
    size: int, completed: int, indices: Sequence[int] | None, *, event_order: str = "ordered",
) -> Sequence[int]:
    """Infer missing indices only for ordered prefixes or unambiguous empty/full paths.

    缺少计分索引时，仅对有序前缀、零项完成或全部完成的路径推算索引。
    """
    validate_credit_indices(size, completed, indices, event_order=event_order, field="credited_indices")
    if indices is None:
        if event_order == "unordered" and 0 < completed < size:
            raise ValueError("A partially completed unordered path requires credited_indices")
        return range(completed)
    return indices


def stage_progress(
    stages: Sequence[str], completed: int, *, credited_indices: Sequence[int] | None = None,
    event_order: str = "ordered",
) -> dict[str, Any]:
    """Count actual matched requirements and locate the first gap in declaration order.

    按实际匹配项计算各阶段进度，按参考顺序定位首个缺失项。
    """
    indices = set(credited_requirement_indices(len(stages), completed, credited_indices, event_order=event_order))
    credited = Counter(stages[i] for i in indices)
    return {
        "stage_completion": {s: credited[s] / n for s, n in Counter(stages).items()},
        "first_incomplete_stage": next((s for i, s in enumerate(stages) if i not in indices), "done"),
    }


def index_rows(rows: Sequence[Sequence[int]], count: int, field: str) -> tuple[tuple[int, ...], ...]:
    """Detach caller-owned sequences and require exactly one row per reference path.

    每条路径都应有一行，冻结后不受调用方修改的影响。
    """
    if (not isinstance(rows, (tuple, list)) or len(rows) != count
            or any(not isinstance(row, (tuple, list)) for row in rows)):
        raise ValueError(f"Expected one {field} row per reference path")
    return tuple(map(tuple, rows))


def validate_positions(positions: Sequence[int], goal: int | None, measured_count: int | None) -> None:
    """Evidence is always in log order, even when requirement indices are unordered.

    无论匹配要求的顺序如何，证据位置都按日志顺序递增。
    """
    previous = -1
    for position in positions:
        if type(position) is not int or position <= previous:
            raise ValueError("Evidence positions must be strictly increasing nonnegative integers")
        previous = position
    if goal is not None and (type(goal) is not int or goal < 0):
        raise ValueError("Invalid goal position")
    if measured_count is not None and (previous >= measured_count or (goal is not None and goal >= measured_count)):
        raise ValueError("Position outside the measured evidence")
