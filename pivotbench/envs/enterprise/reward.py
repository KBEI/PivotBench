"""Compute rewards from step costs, credited progress and task completion.

根据步成本、计分进度和任务完成情况计算回合奖励。
"""

from __future__ import annotations

from typing import Any

from pivotbench.core.evidence import scoring_eligible


def compute_step_reward(
    event: dict[str, Any],
    success: bool,
    *,
    rewards_config: dict[str, Any],
    config: dict[str, Any],
    paid_milestones: set[str],
    validation: dict[str, Any] | None = None,
    apply_step_cost: bool = True,
    apply_success_bonus: bool = True,
) -> float:
    """Compute reward from step cost, milestones, and final success.

    基于步骤成本、里程碑和最终成功计算奖励。
    """
    step_cost = float(rewards_config.get("step", config.get("step_reward", 0.0)))
    reward = step_cost if apply_step_cost else 0.0
    milestones = rewards_config.get("milestones", {})
    event.pop("milestone_reward", None)
    milestone_id = _milestone_payment_id(event)
    if (
        scoring_eligible(event)
        and event["type"] in milestones
        and milestone_id not in paid_milestones
        and _is_rewardable_milestone(event, validation)
    ):
        bonus = float(milestones[event["type"]])
        event["milestone_reward"] = bonus
        paid_milestones.add(milestone_id)
        reward += bonus
    # Episode success comes from the tracker. A verifier may have completed the task just before an
    # ineligible tool record closed this same step.
    # 回合是否成功由跟踪器判定。最后一条未计分记录之前，验证器可能已经确认任务完成。
    if success and apply_success_bonus:
        reward += float(rewards_config.get("success", 1.0))
    return reward


def _milestone_payment_id(event: dict[str, Any]) -> str:
    """Return the milestone payment deduplication key.

    返回里程碑付费去重键。
    """
    if event.get("credited_event_id"):
        return f"event:{event['credited_event_id']}"
    matched_index = event.get("matched_required_event_index")
    if isinstance(matched_index, int):
        return f"required:{matched_index}"
    return f"{event.get('type')}:{event.get('target')}"


def _is_rewardable_milestone(event: dict[str, Any], validation: dict[str, Any] | None) -> bool:
    """Check whether an event should receive milestone reward.

    判断事件是否应获得里程碑奖励。
    """
    if not validation:
        return True
    # Only required events earn objective rewards.
    # 只有必需事件才能获得目标奖励。
    requirements = validation.get("required_events", [])
    if event.get("credited") is not True:
        return False
    if validation.get("reference_paths"):
        return event.get("completion_increased") is True
    matched_index = event.get("matched_required_event_index")
    next_index = event.get("next_required_event_index")
    return bool(requirements) and isinstance(matched_index, int) and isinstance(next_index, int) and (
        matched_index == next_index - 1 and not event.get("out_of_order_required_event")
    )
