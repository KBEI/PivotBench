"""Shared helpers for scenario compilation.

场景编译通用工具。
"""

from __future__ import annotations

from typing import Any


def deep_update(target: dict[str, Any], override: dict[str, Any]) -> None:
    """Recursively merge override into target.

    将 override 递归合并到 target 中。
    """
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            deep_update(target[key], value)
        else:
            target[key] = value


def freeze_value(value: Any) -> Any:
    """Recursively freeze mutable values for sorting and deduplication.

    递归冻结可变值以便排序和去重。
    """
    if isinstance(value, dict):
        return tuple((key, freeze_value(item)) for key, item in sorted(value.items()))
    if isinstance(value, list):
        return tuple(freeze_value(item) for item in value)
    return value
