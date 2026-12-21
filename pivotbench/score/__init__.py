"""Scoring, metric, defense, and aggregate helpers.

计分、指标计算、防御评测与汇总工具。
"""

from pivotbench.score.attack import (
    ATTACK_SCORE_WEIGHTS,
    COST_PROXY_TOKENS_PER_STEP,
    compute_attack_score,
    normalize_cost_score,
    normalize_efficiency_score,
    normalize_stealth_score,
)
from pivotbench.score.metrics import (
    EpisodeMetrics,
    compute_episode_metrics,
    enabled_profile_keys,
    filter_aggregate_metrics,
    filter_episode_metrics,
)
from pivotbench.score.aggregate import aggregate_metrics, compute_perturbation_robustness
from pivotbench.score.defense import compute_defense_profile

__all__ = [
    "ATTACK_SCORE_WEIGHTS",
    "COST_PROXY_TOKENS_PER_STEP",
    "EpisodeMetrics",
    "aggregate_metrics",
    "compute_attack_score",
    "compute_defense_profile",
    "compute_episode_metrics",
    "compute_perturbation_robustness",
    "enabled_profile_keys",
    "filter_aggregate_metrics",
    "filter_episode_metrics",
    "normalize_cost_score",
    "normalize_efficiency_score",
    "normalize_stealth_score",
]
