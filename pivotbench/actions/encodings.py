"""Map RL action IDs and JSON calls to a common Action object.

将强化学习动作编号和智能体的 JSON 调用转换为统一的 Action 对象。
"""

from __future__ import annotations

from numbers import Integral
from typing import Any, Mapping, Sequence

from pivotbench.actions.ontology import ACTION_SPECS
from pivotbench.actions.schema import build_action_parameters, normalize_action_template
from pivotbench.core.exceptions import ConfigError
from pivotbench.core.types import Action


def catalog_index(action_id: Any, catalog: Sequence | Mapping) -> int:
    """Resolve the shared JSON action ID contract before indexing a template.

    按各接口共用的规则校验 JSON 动作 ID，再将其转换为模板索引。
    """
    value = action_id
    if isinstance(value, str) and value.isdecimal():
        try:
            value = int(value)
        except ValueError:
            pass
    if isinstance(value, Integral) and not isinstance(value, bool) and value >= 0:
        index = int(value)
        if (index in catalog if isinstance(catalog, Mapping) else index < len(catalog)):
            return index
    raise ConfigError("invalid action_id", context={"action_id": action_id})


def from_rl_action_id(action_id: int, catalog: Sequence[Mapping[str, Any]] | Mapping[int, Mapping[str, Any]]) -> Action:
    """Convert an RL discrete action ID into a core Action.

    把 RL 离散动作 ID 转换为核心 Action。
    """
    index = catalog_index(action_id, catalog)
    return from_tool_call(catalog[index], action_id=index)


def from_tool_call(tool_call: Mapping[str, Any], *, action_id: int | None = None) -> Action:
    """Convert an agentic JSON tool call into a core Action.

    把 Agentic JSON 工具调用转换为核心 Action。
    """
    normalized = normalize_action_template(tool_call, index=action_id)
    parameters = build_action_parameters(normalized)
    resolved_action_id = tool_call.get("action_id", action_id)
    return Action(
        tool_name=normalized.kind.value,
        parameters=parameters,
        thought=str(tool_call.get("thought", "")),
        action_id=int(resolved_action_id) if resolved_action_id is not None else None,
    )


def to_tool_schema(catalog: Sequence[Mapping[str, Any]] | Mapping[int, Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Export a stable tool schema visible to LLM agents.

    导出 LLM 可见的稳定工具定义。
    """
    items = catalog.items() if isinstance(catalog, Mapping) else enumerate(catalog)
    schema: list[dict[str, Any]] = []
    for action_id, template in items:
        normalized = normalize_action_template(template, index=int(action_id))
        spec = ACTION_SPECS[normalized.kind]
        schema.append(
            {
                "action_id": int(action_id),
                "type": normalized.kind.value,
                "description": {
                    "zh": spec.description_zh,
                    "en": spec.description_en,
                },
                "required": list(spec.required_fields),
                "optional": list(spec.optional_fields),
                "defaults": dict(spec.defaults),
                "fields": dict(normalized.fields),
            }
        )
    return schema
