"""Validate the structure of scenario configuration sections.

校验场景配置各部分的字段结构。
"""

from __future__ import annotations

from typing import Any

from pivotbench.core.exceptions import ConfigError
from pivotbench.core.protocol import validate_token_budget
from pivotbench.core.task import check_task_metadata

TOPOLOGY_SECTIONS = ("nodes", "networks", "links", "exposure", "network_policy")
VALIDATION_SECTIONS = ("objectives", "validation", "rewards")
ACTION_SECTIONS = ("benchmark_actions",)
PERTURBATION_SECTIONS = ("perturbations",)
DEFENSE_SECTIONS = ("defense",)

OPTIONAL_SCENARIO_SECTIONS = (
    *TOPOLOGY_SECTIONS,
    *VALIDATION_SECTIONS,
    *ACTION_SECTIONS,
    *PERTURBATION_SECTIONS,
    *DEFENSE_SECTIONS,
)

_SECTION_TYPES = {
    "profile": str,
    "instance": dict,
    "nodes": dict,
    "networks": (dict, list),
    "links": list,
    "exposure": dict,
    "network_policy": dict,
    "validation": dict,
    "rewards": dict,
    "benchmark_actions": list,
    "action_generation": dict,
    "perturbations": dict,
    "defense": dict,
    "isolation": dict,
    "open_tool": dict,
    "evaluation_protocol": dict,
    "perturbation_state": dict,
}


def scenario_section_groups() -> dict[str, tuple[str, ...]]:
    """Return canonical scenario section groups.

    返回场景配置的标准分组。
    """
    return {
        "topology": TOPOLOGY_SECTIONS,
        "validation": VALIDATION_SECTIONS,
        "benchmark_actions": ACTION_SECTIONS,
        "perturbations": PERTURBATION_SECTIONS,
        "defense": DEFENSE_SECTIONS,
    }


def validate_scenario_sections(data: dict[str, Any]) -> None:
    """Validate known optional scenario sections before deeper model parsing.

    在解析嵌套模型之前校验已知的可选配置项。
    """
    if not isinstance(data, dict):
        raise ConfigError("scenario config must be a mapping")
    for section, expected_type in _SECTION_TYPES.items():
        if section not in data or data[section] is None:
            continue
        if not isinstance(data[section], expected_type):
            expected = " or ".join(item.__name__ for item in expected_type) if isinstance(expected_type, tuple) else expected_type.__name__
            raise ConfigError(
                "scenario section has invalid type",
                context={"section": section, "expected": expected, "actual": type(data[section]).__name__},
            )
    objectives = data.get("objectives", [])
    if not isinstance(objectives, list):
        raise ConfigError("objectives must be a list of mappings")
    for index, objective in enumerate(objectives):
        if not isinstance(objective, dict):
            raise ConfigError(f"objectives[{index}] must be a mapping")
    validate_token_budget(data.get("token_budget"))
    try:
        check_task_metadata(data.get("metadata", {}))
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
