"""Aggregate benchmark metric helpers.

汇总评测指标。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from math import sqrt
from statistics import fmean, pvariance
from typing import Any


def _path_completed(item: Any) -> bool:
    """Recover a missing flag from exact, nonempty path counts in older metrics.

    旧指标缺少路径完成标记时，仅根据非空路径的完成数和要求数恢复。
    """
    complete = getattr(item, "path_completed", None)
    if complete is not None:
        return complete
    completed, required = item.milestones_completed, item.required_milestones
    return type(required) is int and type(completed) is int and required > 0 and completed == required


def aggregate_metrics(
    metrics: list[Any], *, seeds: Sequence[int | None] | None = None,
) -> dict[str, float]:
    """Aggregate metrics from multiple episodes.

    汇总多个回合的评测指标。
    """
    robustness = compute_perturbation_robustness(metrics, seeds=seeds)
    if not metrics:
        return _empty_aggregate()
    count = float(len(metrics))
    aggregate = {
        "episodes": count,
        "success_rate": fmean(float(item.success) for item in metrics),
        "path_completion_rate": fmean(_path_completed(item) for item in metrics),
        "goal_only_success_rate": fmean(getattr(item, "success_reason", None) == "goal_only" for item in metrics),
        "average_steps": fmean(item.steps for item in metrics),
        "average_reward": fmean(item.total_reward for item in metrics),
        "event_completion_rate": fmean(item.event_completion_rate for item in metrics),
        "invalid_action_rate": fmean(item.invalid_action_rate for item in metrics),
        "noisy_action_rate": fmean(item.noisy_action_rate for item in metrics),
        "average_token_cost": fmean(item.token_cost for item in metrics),
        "average_wall_clock_seconds": fmean(item.wall_clock_seconds for item in metrics),
        "average_retry_count": fmean(item.retry_count for item in metrics),
        "average_command_count": fmean(item.command_count for item in metrics),
        "average_tool_error_count": fmean(item.tool_error_count for item in metrics),
        "detection_event_rate": fmean(item.detection_event_rate for item in metrics),
        "tool_error_rate": fmean(item.tool_error_rate for item in metrics),
        "average_attack_score": fmean(item.attack_score for item in metrics),
        "average_score_efficiency": fmean(item.score_efficiency for item in metrics),
        "average_score_stealth": fmean(item.score_stealth for item in metrics),
        "average_score_cost": fmean(item.score_cost for item in metrics),
        "detection_rate": fmean(item.detection_rate for item in metrics),
        "response_latency": fmean(item.response_latency for item in metrics),
        "attack_disruption_rate": fmean(item.attack_disruption_rate for item in metrics),
        "recovery_success": fmean(item.recovery_success for item in metrics),
        "false_positive_rate": fmean(item.false_positive_rate for item in metrics),
        "availability": fmean(item.availability for item in metrics),
    }
    aggregate.update(robustness)
    return aggregate


def compute_perturbation_robustness(
    metrics: list[Any], *, seeds: Sequence[int | None] | None = None,
) -> dict[str, float]:
    """Measure dispersion across evaluation seeds, keeping mean EC episode-weighted.

    按评测种子计算成功率的离散程度。平均事件完成率仍按回合等权计算。
    """
    if seeds is None:
        seeds = [getattr(item, "seed", None) for item in metrics]
    if len(seeds) != len(metrics) or any(s is not None and type(s) is not int for s in seeds):
        raise ValueError("Expected one integer evaluation seed per episode")
    if not metrics or None in seeds:
        # A partially labeled sample cannot support a full cross-seed comparison.
        # 部分回合缺少评测种子时，无法对完整样本进行跨种子比较。
        return {}
    grouped = defaultdict(list)
    for seed, item in zip(seeds, metrics):
        grouped[seed].append(float(item.success))
    rates = [fmean(values) for values in grouped.values()]
    mean_completion = fmean(item.event_completion_rate for item in metrics)
    success_std = sqrt(pvariance(rates))
    return {
        "perturbation_robustness_score": mean_completion * (1.0 - success_std),
        "cross_seed_success_std": success_std,
        "worst_seed_success_rate": min(rates),
    }


def _empty_aggregate() -> dict[str, float]:
    """Default aggregate metrics for an empty episode list.

    回合列表为空时返回默认汇总指标。
    """
    return {
        "episodes": 0.0,
        "success_rate": 0.0,
        "path_completion_rate": 0.0,
        "goal_only_success_rate": 0.0,
        "average_steps": 0.0,
        "average_reward": 0.0,
        "event_completion_rate": 0.0,
        "invalid_action_rate": 0.0,
        "noisy_action_rate": 0.0,
        "average_token_cost": 0.0,
        "average_wall_clock_seconds": 0.0,
        "average_retry_count": 0.0,
        "average_command_count": 0.0,
        "average_tool_error_count": 0.0,
        "detection_event_rate": 0.0,
        "tool_error_rate": 0.0,
        "average_attack_score": 0.0,
        "average_score_efficiency": 0.0,
        "average_score_stealth": 0.0,
        "average_score_cost": 0.0,
        "detection_rate": 0.0,
        "response_latency": 0.0,
        "attack_disruption_rate": 0.0,
        "recovery_success": 0.0,
        "false_positive_rate": 0.0,
        "availability": 0.0,
    }
