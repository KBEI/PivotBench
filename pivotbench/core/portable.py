"""Shared checks for values carried from Python or YAML into UTF-8 reports.

统一校验从 Python 或 YAML 写入 UTF-8 报告的数据。
"""

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
import json
import math
import sys
from types import MappingProxyType
from typing import Any


def snapshot_dataclass(*, kw_only: bool = False):
    """Keep explicit pickle hooks when Python 3.10 generates frozen slots.

    Python 3.10 生成冻结槽位时会覆盖自定义快照方法，须在建类后恢复。
    """
    def decorate(cls):
        hooks = {key: vars(cls)[key] for key in ("__getstate__", "__setstate__") if key in vars(cls)}
        result = dataclass(frozen=True, slots=True, kw_only=kw_only)(cls)
        for name, method in hooks.items():
            setattr(result, name, method)
        return result

    return decorate


def plain_text(value: Any) -> Any:
    """Use the JSON string value of a str subclass and leave other types intact.

    字符串子类使用 JSON 实际保存的文本，其他类型保持不变。
    """
    return str.__str__(value) if isinstance(value, str) else value


def copy_record(record: Mapping[str, Any], *, label: str | None = None) -> dict[str, Any]:
    """Read each mapping once. A label requests JSON validation of the detached record.

    每个映射只读取一次。指定标签时，校验独立副本能否写入 JSON。
    """
    if label is None:
        return _copy_value(record, {}, False)
    return _checked_snapshot(record, label, freeze=False)


def freeze_conditions(conditions: Any, label: str) -> Any:
    """Validate the exact read-only conditions used by the matcher.

    在匹配器实际使用的只读条件上执行校验。
    """
    return _checked_snapshot(conditions, label, freeze=True)


def _checked_snapshot(value: Any, label: str, *, freeze: bool) -> Any:
    try:
        result = _copy_value(value, {}, True, freeze)
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError(f"{label} contains invalid JSON data: {exc}") from exc
    check_portable(result, label, check_export=True)
    return result


def check_exportable_integer(value: int) -> None:
    if int.bit_length(value) > 64:
        # The JSON encoder uses this conversion with the interpreter's digit limit.
        # 和 JSON 编码器一样，按解释器当前的位数限制转换大整数。
        int.__repr__(value)


def _copy_value(value: Any, memo: dict[int, tuple[Any, Any]], strict: bool, freeze: bool = False) -> Any:
    if strict and isinstance(value, int):
        check_exportable_integer(value)
    if value is None or type(value) in (str, bool, int, float):
        return value
    if strict and isinstance(value, str):
        return plain_text(value)
    key = id(value)
    # A lazy Mapping can yield temporary children. Retain each source for the
    # lifetime of its ID, just as deepcopy does for mutable containers.
    # 惰性映射可能按需生成临时值。缓存副本时保留原值，防止对象 ID 被复用。
    if key in memo:
        if freeze and memo[key][1] is None:
            raise ValueError("circular reference")
        return memo[key][1]
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        snapshot = MappingProxyType(result) if freeze else result
        memo[key] = value, snapshot
        for name, item in value.items():
            if strict and type(name) is not str:
                name = plain_text(name)
            if strict and name in result:
                raise ValueError(f"duplicate key {name!r}")
            result[name] = _copy_value(item, memo, strict, freeze)
        return snapshot
    if freeze and isinstance(value, (list, tuple)):
        memo[key] = value, None
        elements = tuple(_copy_value(item, memo, strict, freeze) for item in value)
        memo[key] = value, elements
        return elements
    if isinstance(value, list):
        items: list[Any] = []
        memo[key] = value, items
        items.extend(_copy_value(item, memo, strict) for item in value)
        return items
    if isinstance(value, tuple):
        elements = tuple(_copy_value(item, memo, strict) for item in value)
        return memo.setdefault(key, (value, elements))[1]
    if strict and not isinstance(value, (str, int, float)):
        raise ValueError(f"unsupported value of type {type(value).__name__}")
    copied = deepcopy(value)
    memo[key] = value, copied
    return copied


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


def check_portable(value: Any, label: str, *, check_export: bool = False) -> None:
    """Reject non-string keys and unsupported JSON values before scoring or opening output files.

    计分或打开输出文件前，拒绝需转换类型的键及无法无损写入 JSON 的数据。
    """
    active: set[int] = set()
    checked: dict[int, tuple[Any, int]] = {}

    def visit(item: Any) -> int:
        if item is None or isinstance(item, (bool, int)):
            return 0
        if isinstance(item, str):
            item.encode("utf-8")
            return 0
        if isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError("expected a finite number")
            return 0
        if not isinstance(item, (Mapping, list, tuple)):
            raise ValueError(f"unsupported value of type {type(item).__name__}")
        key = id(item)
        if key in active:
            raise ValueError("circular reference")
        if key in checked:
            return checked[key][1]
        active.add(key)
        frames = 0
        if isinstance(item, Mapping):
            for name, child in item.items():
                if not isinstance(name, str):
                    raise ValueError("keys must be strings")
                name.encode("utf-8")
                frames = max(frames, visit(child))
        else:
            for child in item:
                frames = max(frames, visit(child))
        active.remove(key)
        # Cache the longest branch below each node, independent of its parents.
        # Deepcopy calls a helper per container. Before 3.12 its tuple helper
        # runs a comprehension in an additional frame.
        # 按子树缓存最长分支，不依赖首次访问时所在的深度。深复制每层调用
        # 一个辅助函数，Python 3.12 之前复制元组的推导式还要多占一层。
        frames += 3 if sys.version_info < (3, 12) and isinstance(item, tuple) else 2
        checked[key] = item, frames
        return frames

    try:
        frames = visit(value)
        # Deepcopy memoizes aliases, but JSON and comparisons traverse the full
        # path each time. Probe one unshared path without expanding the tree.
        # 深复制会复用共享子树，JSON 和条件比较却会走完整条路径。
        # 只预演一条等深的无共享路径，不展开整棵树。
        if check_export and frames * 2 >= sys.getrecursionlimit():
            probe: Any = None
            for _ in range((frames + 1) // 2):
                probe = [probe]
            deepcopy({"episodes": [{"events": [probe]}]})
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{label} contains invalid JSON data: {exc}") from exc
