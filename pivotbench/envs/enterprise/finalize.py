"""Collect the inputs needed to finalize an environment step.

汇总完成当前决策步所需的参数。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pivotbench.core.types import StepResult
from pivotbench.envs.enterprise.episode import finish_step


@dataclass(slots=True)
class StepFinalizationContext:
    """Environment state references required to finish a step.

    完成单步调用所需的环境状态引用。
    """

    current_step: int
    max_steps: int
    scenario_id: str
    validation: dict[str, Any]
    discovered_hosts: set[str]
    controlled_hosts: set[str]
    privileged_hosts: set[str]
    credentials: set[str]
    known_services: dict[str, set[str]]
    objective_evidence: set[str]
    events: list[dict[str, Any]]
    rewards_config: dict[str, Any]
    config: dict[str, Any]
    paid_milestones: set[str]
    required_progress_state: dict[str, Any]


def finish_env_step(
    event: dict[str, Any],
    *,
    raw_text: str,
    context: StepFinalizationContext,
    followups: list[dict[str, Any]] | None = None,
    reward_components: dict[str, float] | None = None,
    info: dict[str, Any] | None = None,
    scoring_events: list[dict[str, Any]] | None = None,
) -> StepResult:
    """Finish a step using bundled environment state.

    用打包的环境状态完成单步调用。
    """
    return finish_step(
        event,
        raw_text=raw_text,
        current_step=context.current_step,
        max_steps=context.max_steps,
        scenario_id=context.scenario_id,
        validation=context.validation,
        discovered_hosts=context.discovered_hosts,
        controlled_hosts=context.controlled_hosts,
        privileged_hosts=context.privileged_hosts,
        credentials=context.credentials,
        known_services=context.known_services,
        objective_evidence=context.objective_evidence,
        events=context.events,
        rewards_config=context.rewards_config,
        config=context.config,
        paid_milestones=context.paid_milestones,
        required_progress_state=context.required_progress_state,
        followups=followups,
        reward_components=reward_components,
        info=info,
        scoring_events=scoring_events,
    )
