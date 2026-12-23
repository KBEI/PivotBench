"""Compute rewards from step costs, credited progress and task completion.

根据步成本、计分进度和任务完成情况计算回合奖励。
"""

from __future__ import annotations

from collections.abc import Hashable, Mapping
from dataclasses import dataclass
from math import isfinite
from typing import Any

from pivotbench.core.evidence import scoring_eligible
from pivotbench.core.events import event_group_key, retain_reported_reward
from pivotbench.envs.enterprise._progress import has_reference_path


@dataclass(frozen=True, slots=True)
class MilestoneCredit:
    """A newly covered requirement and the type of its assigned evidence.

    本次新增满足的要求及其配对证据的类型。
    """
    event_id: str
    evidence_type: Hashable | None


def reward_amount(value: Any) -> float:
    """Convert a configured amount or a caller-provided component before settlement.

    结算前统一检查配置金额和调用方提供的奖励分量。
    """
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Expected a finite reward amount") from exc
    if not isfinite(number):
        raise ValueError("Expected a finite reward amount")
    return number


@dataclass(frozen=True, slots=True)
class RewardAmounts:
    """Resolve numeric settings once, before a decision can incur any payments.

    在结算前一次性解析本次决策的奖励金额。
    """
    step: float
    success: float
    milestones: dict[Hashable, float]

    @classmethod
    def from_config(cls, rewards: Mapping[str, Any], config: Mapping[str, Any]) -> RewardAmounts:
        bonuses = rewards.get("milestones", {})
        if not isinstance(bonuses, Mapping):
            raise ValueError("Expected a mapping of milestone rewards")
        return cls(reward_amount(rewards.get("step", config.get("step_reward", 0.0))),
                   reward_amount(rewards.get("success", 1.0)),
                   {key: reward_amount(value) for key, value in bonuses.items()})


def compute_step_reward(
    event: dict[str, Any],
    success: bool,
    *,
    rewards_config: dict[str, Any] | RewardAmounts,
    config: dict[str, Any],
    paid_milestones: set[str],
    validation: dict[str, Any] | None = None,
    apply_step_cost: bool = True,
    apply_success_bonus: bool = True,
    record_position: int | None = None,
    new_credit_id: str | None = None,
    new_credit: MilestoneCredit | None = None,
) -> float:
    """Compute reward from step cost, milestones, and final success.

    Settle the assigned evidence's bonus on the current record. Older callers
    may pass record_position and new_credit_id without a separate evidence type.

    在本条记录上结算配对证据对应的奖金。保留 record_position 和
    new_credit_id 参数以兼容旧调用。
    """
    amounts = (rewards_config if isinstance(rewards_config, RewardAmounts)
               else RewardAmounts.from_config(rewards_config, config))
    reward = amounts.step if apply_step_cost else 0.0
    milestones = amounts.milestones
    if new_credit is not None:
        new_credit_id = new_credit.event_id
        event_type = new_credit.evidence_type
    else:
        event_type = event.get("type")
    path_rules = validation if has_reference_path(validation) else None
    milestone_id = _milestone_payment_id(event, new_credit_id, has_path=path_rules is not None)
    payable = (
        scoring_eligible(event)
        and event_type is not None
        and event_type in milestones
        and milestone_id not in paid_milestones
        and (path_rules is None or _is_rewardable_path_milestone(event, path_rules))
    )
    if payable:
        reward += milestones[event_type]
    # Episode success comes from the tracker. A verifier may have completed the task just before an
    # ineligible tool record closed this same step.
    # 回合是否成功由跟踪器判定。最后一条未计分记录之前，验证器可能已经确认任务完成。
    if success and apply_success_bonus:
        reward += amounts.success
    reward = reward_amount(reward)

    # Keep old payments in chronological order. Only the newly calculated
    # amount contributes to this decision, even when it equals a previous one.
    # 历史奖金按时间顺序保留。当前决策只计本次奖金，即使两次金额相同。
    retain_reported_reward(event)
    if payable:
        if "reported_milestone_reward" in event:
            history = event.get("milestone_reward_history", ())
            event["milestone_reward_history"] = [*history, event.pop("reported_milestone_reward")]
        event["milestone_reward"] = milestones[event_type]
        paid_milestones.add(milestone_id)
    return reward


def _milestone_payment_id(event: dict[str, Any], new_credit_id: str | None, *, has_path: bool) -> str:
    """Honor explicit new credits. Imported path labels never split a pathless payment.

    优先使用显式传入的本次计分项。无路径时忽略导入记录中的旧路径标记。
    """
    if new_credit_id is not None:
        return f"event:{new_credit_id}"
    if has_path:
        if event.get("credited_event_id"):
            return f"event:{event['credited_event_id']}"
        matched_index = event.get("matched_required_event_index")
        if isinstance(matched_index, int):
            return f"required:{matched_index}"
    return event_group_key(event)


def _is_rewardable_path_milestone(event: dict[str, Any], validation: dict[str, Any]) -> bool:
    """Check whether an event should receive milestone reward.

    判断事件是否应获得里程碑奖励。
    """
    # Only required events earn objective rewards.
    # 只有必需事件才能获得目标奖励。
    requirements = validation.get("required_events", [])
    if event.get("credited") is not True:
        return False
    if validation.get("reference_paths") or validation.get("event_order") == "unordered":
        return event.get("completion_increased") is True
    matched_index = event.get("matched_required_event_index")
    next_index = event.get("next_required_event_index")
    return bool(requirements) and isinstance(matched_index, int) and isinstance(next_index, int) and (
        matched_index == next_index - 1 and not event.get("out_of_order_required_event")
    )
