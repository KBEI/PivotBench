"""Shared checks for values carried from Python or YAML into UTF-8 reports.

统一校验从 Python 或 YAML 写入 UTF-8 报告的数据。
"""

from collections.abc import Mapping
import json
import math
from typing import Any


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def parse_json(text: str) -> Any:
    """Read an unambiguous JSON document subject to the same rules as Python inputs.

    读取 JSON，拒绝重复键，并沿用 Python 输入的校验规则。
    """
    value = json.loads(text, object_pairs_hook=_unique_object)
    check_portable(value, "JSON input")
    return value


def check_scenario_set(value: Any) -> None:
    """A scenario set is identified by two labels, independently of any local registry.

    用场景集标识和版本确定来源，无需查询本地注册表。
    """
    if not isinstance(value, dict) or set(value) != {"scenario_set_id", "version"}:
        raise ValueError("scenario_set must declare scenario_set_id and version")
    if not all(isinstance(v, str) and v and v.strip() == v for v in value.values()):
        raise ValueError("scenario_set_id and version must be non-empty strings")


def check_portable(value: Any, label: str) -> None:
    """Reject non-string keys and unsupported JSON values before scoring or opening output files.

    计分或打开输出文件前，拒绝需转换类型的键及无法无损写入 JSON 的数据。
    """
    active: set[int] = set()
    checked: set[int] = set()

    def visit(item: Any) -> None:
        if item is None or isinstance(item, (bool, int)):
            return
        if isinstance(item, str):
            item.encode("utf-8")
            return
        if isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError("expected a finite number")
            return
        if not isinstance(item, (Mapping, list, tuple)):
            raise ValueError(f"unsupported value of type {type(item).__name__}")
        key = id(item)
        if key in active:
            raise ValueError("circular reference")
        if key in checked:
            return
        active.add(key)
        if isinstance(item, Mapping):
            for name, child in item.items():
                if not isinstance(name, str):
                    raise ValueError("keys must be strings")
                name.encode("utf-8")
                visit(child)
        else:
            for child in item:
                visit(child)
        active.remove(key)
        checked.add(key)

    try:
        visit(value)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{label} contains invalid JSON data: {exc}") from exc
