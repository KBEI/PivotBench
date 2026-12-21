"""Data-only profile handling shared by replay and interactive scenarios.

离线回放和交互式场景共用的声明式配置处理逻辑。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pivotbench.common.config import merge_configs
from pivotbench.core.exceptions import ConfigError
from pivotbench.core.protocol import PROTOCOL_CONFIG_KEY

from .sets import ScenarioSet, scenario_set_for_file, load_scenario_set


def merge_scenario_config(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    """Merge scenario fields while treating an explicit protocol as one declaration.

    合并场景字段，显式指定的协议作为整体替换原声明。
    """
    if PROTOCOL_CONFIG_KEY in overrides:
        # The old protocol's version and strictness belong to that declaration. Keep both spellings
        # in the new layer so its own conflicts are still checked.
        # 旧协议的版本和严格检查设置随原声明一起替换。保留新配置层中两种写法，以便检查它们是否冲突。
        base = {k: v for k, v in base.items() if k not in {PROTOCOL_CONFIG_KEY, "strict_rl_action_semantics"}}
    return merge_configs(base, overrides)


def merge_profile(data: dict[str, Any], definition: dict[str, Any]) -> dict[str, Any]:
    """Merge scenario fields over shared defaults and remove the resolved profile reference.

    将场景字段合并到共享配置的默认值中，移除已解析的 profile 引用。
    """
    defaults = definition.get("defaults")
    if not isinstance(defaults, dict) or "profile" in defaults:
        raise ConfigError("profile defaults must be a mapping without nested profile references")
    return merge_scenario_config(defaults, {key: value for key, value in data.items() if key != "profile"})


def prepare_document(
    data: dict[str, Any], path: Path, scenario_set_root: str | Path | ScenarioSet | None = None,
) -> tuple[dict[str, Any], ScenarioSet | None]:
    """Apply declarative defaults before resource selection. Leave compact input to its compiler.

    选择资源前应用声明的默认值，紧凑格式的输入留给相应编译器处理。
    """
    if not isinstance(data, dict) or "profile" not in data:
        return data, None
    name = data["profile"]
    if not isinstance(name, str) or not name.strip():
        raise ConfigError("scenario profile must be a non-empty name")
    owner = scenario_set_for_file(path, "scenarios") or load_scenario_set(scenario_set_root)
    definition = owner.profile(name)
    kind = definition.get("kind", "merge/v1")
    if kind == "merge/v1":
        return merge_profile(data, definition), owner
    if kind == "enterprise-compact/v1":
        return data, owner
    raise ConfigError("unknown scenario profile kind", context={"profile": name, "kind": kind})
