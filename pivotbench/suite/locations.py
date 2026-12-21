"""Resolve a suite's local paths or its explicit, versioned scenario set dependency.

解析套件使用的本地路径，或按其声明的场景集标识和版本查找依赖。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
import os

from pivotbench.core.exceptions import ConfigError
from pivotbench.core.portable import check_scenario_set
from pivotbench.scenario.sets import ENV_ROOT, ScenarioSet, load_scenario_set, load_registered_scenario_set


def scenario_set_identity(value: Any) -> dict[str, str]:
    """Validate the scenario set ID and version and return a copy of the identity mapping.

    校验场景集标识和版本，并返回独立的身份信息字典。
    """
    try:
        check_scenario_set(value)
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    return dict(value)


def resolve_binding(
    value: Any, scenario_set_root: str | Path | ScenarioSet | None = None,
) -> ScenarioSet:
    """Resolve a version pin independently of the user's registry default.

    按套件指定的版本定位场景集，独立于用户注册表中的默认设置。
    """
    binding = scenario_set_identity(value)
    if scenario_set_root is not None or os.environ.get(ENV_ROOT):
        scenario_set = load_scenario_set(scenario_set_root)
    else:
        scenario_set = load_registered_scenario_set(binding["scenario_set_id"])
    if binding != scenario_set.identity:
        raise ConfigError("suite scenario set identity mismatch", context={"expected": binding, "actual": scenario_set.identity})
    return scenario_set


def bind_scenarios(data: dict[str, Any], scenario_set: ScenarioSet) -> dict[str, Any]:
    """Resolve logical scenario names in a standalone suite to file paths.

    将独立套件中的场景逻辑名解析为具体文件路径。
    """
    items = data.get("scenarios")
    if not isinstance(items, list) or not items:
        raise ConfigError("scenarios must be a non-empty list")
    resolved = []
    for item in items:
        row = {"path": item} if isinstance(item, str) else item
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            raise ConfigError("scenario set entries need a logical scenario path")
        resolved.append({**row, "path": str(scenario_set.scenario_path(row["path"]))})
    return {**data, "scenarios": resolved}
