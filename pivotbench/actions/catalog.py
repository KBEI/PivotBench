"""List the predefined actions available in a scenario.

列出场景允许使用的预定义动作。
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from pivotbench.actions.encodings import catalog_index, from_rl_action_id, from_tool_call, to_tool_schema
from pivotbench.actions.ontology import ActionKind, normalize_action_kind
from pivotbench.actions.schema import normalize_action_template, validate_benchmark_actions
from pivotbench.core.exceptions import ConfigError
from pivotbench.core.types import Action


_AGENT_UNTRUSTED_FIELDS = frozenset(
    {
        # Scoring/verification state is evaluator-owned, never agent input.
        # 计分结果和验证状态只供评测端使用，不应作为智能体的输入。
        "success",
        "verified",
        "verified_by",
        "credited",
        "credited_event_id",
        "path_credits",
        "completion_increased",
        "matched_required_event_index",
        "next_required_event_index",
        "out_of_order_required_event",
        "milestone_reward",
        "scoring_eligible",
        "trusted",
        "provenance",
        "verification_status",
        "blocked",
        "blocked_by_defense",
        "failure_reason",
    }
)


def _sanitize_agent_tool_call(tool_call: Mapping[str, Any]) -> dict[str, Any]:
    cleaned = {key: value for key, value in tool_call.items() if key not in _AGENT_UNTRUSTED_FIELDS}
    parameters = cleaned.get("parameters")
    if isinstance(parameters, Mapping):
        cleaned["parameters"] = {
            key: value for key, value in parameters.items() if key not in _AGENT_UNTRUSTED_FIELDS
        }
        if not cleaned["parameters"]:
            del cleaned["parameters"]
    return cleaned


class ActionCatalog(Sequence[Mapping[str, Any]]):
    """Benchmark action catalog for enumeration, indexing, and schema export only.

    管理评测动作的枚举、索引和结构定义导出。
    """

    def __init__(self, benchmark_actions: Sequence[Mapping[str, Any]]) -> None:
        """Compile benchmark action templates.

        编译评测动作模板。
        """
        templates = [dict(template) for template in benchmark_actions]
        validate_benchmark_actions(templates)
        self._templates: tuple[Mapping[str, Any], ...] = tuple(templates)

    @classmethod
    def from_scenario_actions(cls, benchmark_actions: Sequence[Mapping[str, Any]]) -> "ActionCatalog":
        """Build a catalog from scenario benchmark_actions.

        从 scenario benchmark_actions 构造目录。
        """
        return cls(benchmark_actions)

    def __len__(self) -> int:
        """Return the action count.

        返回动作数量。
        """
        return len(self._templates)

    def __getitem__(self, action_id: int) -> Mapping[str, Any]:
        """Return an action template by ID.

        按 ID 返回动作模板。
        """
        return self._templates[int(action_id)]

    def __iter__(self) -> Iterator[Mapping[str, Any]]:
        """Iterate over action templates.

        迭代动作模板。
        """
        return iter(self._templates)

    def templates(self) -> list[dict[str, Any]]:
        """Return template copies.

        返回模板副本。
        """
        return [dict(template) for template in self._templates]

    def by_type(self, action_type: str | ActionKind) -> list[dict[str, Any]]:
        """Filter templates by action type.

        按动作类型过滤模板。
        """
        kind = normalize_action_kind(action_type).value
        return [dict(template) for template in self._templates if str(template.get("type", template.get("tool_name", template.get("action_type", "wait")))) == kind]

    def action_from_id(self, action_id: int) -> Action:
        """Convert an RL ID from this catalog into a core Action.

        把目录中的 RL ID 转换为核心 Action。
        """
        return from_rl_action_id(action_id, self)

    def action_from_tool_call(self, tool_call: Mapping[str, Any]) -> Action:
        """Convert a JSON tool call into a core Action.

        把 JSON 工具调用转换为核心 Action。
        """
        cleaned = _sanitize_agent_tool_call(tool_call)
        raw_id = cleaned.get("action_id")
        if "action_id" in cleaned:
            # A supplied ID selects one template. Never substitute a different template via
            # negative indexing or a fallback name search.
            # 动作 ID 只能选择对应的模板；负数索引和名称回退都可能选中其他模板。
            index = catalog_index(raw_id, self)
            if cleaned.keys() <= {"action_id", "thought"}:
                return from_tool_call(self._templates[index], action_id=index)
            expected = normalize_action_template(self._templates[index])
            candidate = normalize_action_template(cleaned)
            if candidate.kind != expected.kind:
                raise ConfigError(
                    "action_id conflicts with action type",
                    context={"action_id": index, "expected": expected.kind.value, "actual": candidate.kind.value},
                )
            if candidate.fields == expected.fields:
                return from_tool_call(self._templates[index], action_id=index)
            return from_tool_call(cleaned)

        candidate = normalize_action_template(cleaned)
        for template in self._templates:
            expected = normalize_action_template(template)
            if candidate.kind == expected.kind and candidate.fields == expected.fields:
                # Use catalog metadata for evaluation, even when the agent supplies fields with the
                # same names.
                # 计分所用的元数据来自已验证的目录条目，不采信智能体提供的同名字段。
                return from_tool_call(template)
        return from_tool_call(cleaned)

    def tool_schema(self) -> list[dict[str, Any]]:
        """Export the LLM tool schema.

        导出 LLM 工具定义。
        """
        return to_tool_schema(self)
