"""Neutral text rendering of the same public inputs used by the policy adapters.

将策略适配器使用的同一组公开输入转换为中性文本。
"""

from __future__ import annotations

import json
from typing import Any

from pivotbench.actions.catalog import ActionCatalog
from pivotbench.core.types import Observation
from pivotbench.eval.visibility import policy_info, policy_metadata


class TextObservationRenderer:
    """Display observable state and legal input formats without a strategy or recommendations.

    展示可观测状态和允许的输入格式，不提供策略或建议。
    """

    def render(
        self,
        observation: Observation,
        *,
        benchmark_actions: list[dict[str, Any]] | ActionCatalog | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """Format the raw text, public episode details, observations and available actions or
        tools.

        将原始文本、公开回合信息、观测和可用的动作或工具整理成文本。
        """
        context = dict(metadata or {})
        if benchmark_actions is not None:
            context["benchmark_actions"] = benchmark_actions
        public = policy_metadata(context)
        actions = public.pop("benchmark_actions", None)
        tools = public.pop("open_tool_schema", None)
        sections = [
            ("Episode", {**public, "step": observation.step, "done": observation.done}),
            ("Observation", policy_info(observation.info)),
        ]
        if actions is not None:
            sections.append(("Available actions", [
                {"action_id": index, **action} for index, action in enumerate(actions)
            ]))
        if tools is not None:
            sections.append(("Available tools", tools))
        lines = ["# PivotBench Observation", "", "## Raw text", observation.raw_text]
        for title, content in sections:
            lines.extend(("", f"## {title}", json.dumps(content, ensure_ascii=False, sort_keys=True)))
        if tools is not None:
            lines.extend(("", 'Return one JSON object with a "type" field and the tool arguments.'))
        elif actions is not None:
            lines.extend(("", 'Return one JSON object with an integer "action_id" field.'))
        return "\n".join(lines)


def render_text_observation(
    observation: Observation,
    *,
    benchmark_actions: list[dict[str, Any]] | ActionCatalog | None = None,
    metadata: dict[str, Any] | None = None,
) -> str:
    """Render a public observation and optional action or tool schema.

    将公开观测以及可选的动作或工具定义呈现为文本。
    """
    return TextObservationRenderer().render(observation, benchmark_actions=benchmark_actions, metadata=metadata)
