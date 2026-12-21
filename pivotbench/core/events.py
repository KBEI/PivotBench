"""Low-level predicates for validated evidence and previously recorded credit.

判断证据是否满足事件要求，检查已有的计分标记。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .evidence import scoring_eligible

EXECUTION_METADATA_KEYS = frozenset({"event_id", "semantic_stage", "semantic_event_category", "description", "description_zh"})


def event_step(event: Mapping[str, Any], previous: int) -> int:
    """Use the recorded step, or advance once per non-reset record.

    优先使用记录中的步号。步号缺失时，除重置记录外，每条记录递增一步。
    """
    step = event.get("step")
    return previous + int(event.get("type") != "reset") if step is None else step


def budgeted_events(events: list[dict[str, Any]], max_steps: int) -> list[dict[str, Any]]:
    """Keep every record of the last allowed decision in an ordered replay.

    按顺序截取预算内的记录，保留允许的最后一步产生的全部记录。
    """
    step = 0
    for position, event in enumerate(events):
        step = event_step(event, step)
        if step > max_steps:
            return events[:position]
    return events


def executable_requirement_items(requirement: Mapping[str, Any]) -> list[tuple[str, Any]]:
    """Return requirement fields used for execution matching.

    返回事件要求中用于匹配执行证据的字段。
    """
    return [(key, value) for key, value in requirement.items() if key not in EXECUTION_METADATA_KEYS]


def same_condition(actual: Any, expected: Any) -> bool:
    """Match JSON values without Python's implicit equality of booleans and numbers.

    按 JSON 值比较匹配条件，区分布尔值和数字。
    """
    if isinstance(actual, bool) or isinstance(expected, bool):
        return actual is expected
    if isinstance(expected, Mapping):
        return (isinstance(actual, Mapping) and actual.keys() == expected.keys()
                and all(same_condition(actual[k], v) for k, v in expected.items()))
    if isinstance(expected, (list, tuple)):
        # Python lists and tuples both become arrays on a JSON round trip.
        # Python 的列表和元组经过 JSON 序列化和反序列化后都会变成数组。
        return (isinstance(actual, (list, tuple)) and len(actual) == len(expected)
                and all(same_condition(a, b) for a, b in zip(actual, expected)))
    return actual == expected


def event_matches_requirement(event: Mapping[str, Any], requirement: Mapping[str, Any]) -> bool:
    """Only admissible, successful evidence can advance a reference path.

    只有满足计分条件且执行成功的证据才能推进参考路径。
    """
    return scoring_eligible(event) and matches_requirement_fields(event, requirement)


def matches_requirement_fields(event: Mapping[str, Any], requirement: Mapping[str, Any]) -> bool:
    """Compare declared fields only. This predicate never establishes scoring eligibility.

    仅比较要求中声明的字段。记录是否具备计分资格需另行判断。
    """
    fields = executable_requirement_items(requirement)
    for key, value in fields:
        if key not in event:
            return False
        actual = event[key]
        if key == "port" and event.get("type") == "http_request":
            # The HTTP action schema admits numeric strings. Apply the same rule in live matching
            # and replay without coercing other fields.
            # HTTP 动作允许用数字字符串表示端口。在线匹配和离线回放遵循同一规则，其他字段不做类型转换。
            if not _same_http_port(actual, value):
                return False
        elif not same_condition(actual, value):
            return False
    return bool(fields)


def _same_http_port(actual: Any, required: Any) -> bool:
    for port in (actual, required):
        if isinstance(port, bool) or not isinstance(port, (int, str)):
            return False
        if not str(port).isdecimal() or len(str(port)) > 5:
            return False
    return 1 <= int(actual) == int(required) <= 65535


def is_credited(event: Mapping[str, Any]) -> bool:
    """Read an explicit credit decision on an eligible record.

    检查具备计分资格的记录是否明确标为已计分。
    """
    return (event.get("credited") is True and not event.get("out_of_order_required_event")
            and scoring_eligible(event))
