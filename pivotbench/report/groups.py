"""Family and episode group summaries computed before display-field filtering.

在筛选报告字段之前，按任务族和回合分组汇总指标。
"""

from __future__ import annotations

from statistics import fmean
from typing import Any

from pivotbench.core.events import is_credited
from pivotbench.core.evidence import metric_relevant
from pivotbench.diagnostics.comparison import comparison_key, comparison_source
from pivotbench.report.failure import summary_for_report


def build_family_summary(episodes: list[dict[str, Any]]) -> dict[str, Any]:
    """Build family-level summary.

    汇总任务族数量及各类实例数量。
    """
    summary: dict[str, Any] = {
        "families": 0,
        "instances": 0,
        "canonical_instances": 0,
        "seed_variant_instances": 0,
        "perturbed_instances": 0,
    }
    family_groups: dict[str, list[dict[str, Any]]] = {}
    for episode in episodes:
        family_key = str(episode.get("family_id") or episode.get("scenario_id") or "unknown")
        family_groups.setdefault(family_key, []).append(episode)
    summary["families"] = len(family_groups)
    summary["instances"] = len(episodes)
    for episode in episodes:
        kind = str(episode.get("instance_kind") or "").lower()
        if kind == "canonical":
            summary["canonical_instances"] += 1
        elif kind in {"seed", "seed_variant"}:
            summary["seed_variant_instances"] += 1
        elif kind == "perturbed":
            summary["perturbed_instances"] += 1
    return summary


def build_failure_modes(episodes: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize failure modes.

    统计失败模式。
    """
    modes: dict[str, int] = {}
    for episode in episodes:
        if episode.get("success"):
            continue
        summary = summary_for_report(episode)
        mode = str(summary.get("failure_mode") or episode.get("failure_mode") or episode.get("failure_reason") or "unknown")
        modes[mode] = modes.get(mode, 0) + 1
    return {"total_failures": sum(modes.values()), "by_mode": modes}


def build_grouped_metrics(episodes: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate each available field without inferring a domain-specific profile.

    按指定字段对回合分组并汇总指标，不推断领域专用评分配置。
    """
    group_specs = {
        "by_family": lambda ep: str(ep.get("family_id") or ep.get("scenario_id") or "unknown"),
        "by_seed": lambda ep: str(ep.get("seed")),
    }
    for key in ("instance_kind", "difficulty", "split_family", "split_name", "path_profile", "regime"):
        if any(_episode_metadata_value(ep, key) != "unknown" for ep in episodes):
            group_specs[f"by_{key}"] = lambda ep, key=key: _episode_metadata_value(ep, key)
    return {name: _aggregate_episode_groups(episodes, key_fn) for name, key_fn in group_specs.items()}


def _aggregate_episode_groups(episodes: list[dict[str, Any]], key_fn) -> dict[str, Any]:
    """Summarize episode metrics for each group defined by the caller.

    按调用方提供的分组键汇总回合指标。
    """
    groups: dict[str, list[dict[str, Any]]] = {}
    for episode in episodes:
        groups.setdefault(key_fn(episode), []).append(episode)
    output: dict[str, Any] = {}
    for key, group in groups.items():
        metrics = [episode.get("metrics", {}) for episode in group]
        count = max(1, len(group))
        output[key] = {
            "episodes": len(group),
            "success_rate": fmean(1.0 if episode.get("success") else 0.0 for episode in group),
            "event_completion_rate": fmean(float(metric.get("event_completion_rate", 0.0)) for metric in metrics),
            "average_steps": fmean(float(episode.get("steps", 0.0)) for episode in group),
            "average_reward": fmean(float(episode.get("total_reward", 0.0)) for episode in group),
            "invalid_action_rate": fmean(float(metric.get("invalid_action_rate", 0.0)) for metric in metrics),
            "average_attack_score": fmean(float(metric.get("attack_score", 0.0)) for metric in metrics),
            "average_wall_clock_seconds": fmean(float(metric.get("wall_clock_seconds", 0.0)) for metric in metrics),
            "average_command_count": fmean(float(metric.get("command_count", 0.0)) for metric in metrics),
            "no_progress_episode_count": sum(1 for episode in group if _is_no_progress_episode(episode)),
            "total_episode_count": len(group),
            "unmappable_action_rate": _unmappable_action_rate(group),
        }
        output[key]["no_progress_rate"] = output[key]["no_progress_episode_count"] / count
    return output


def _episode_metadata_value(episode: dict[str, Any], key: str) -> str:
    """Read a field from episode top-level or metadata.

    从回合记录顶层或元数据中读取字段。
    """
    metadata = episode.get("metadata") if isinstance(episode.get("metadata"), dict) else {}
    return str(episode.get(key, metadata.get(key, "unknown")))


def _is_no_progress_episode(episode: dict[str, Any]) -> bool:
    """Check whether the episode earned no event credit.

    判断回合中是否没有任何事件获得计分。
    """
    if "milestones_completed" in episode.get("metrics", {}):
        return not episode["metrics"]["milestones_completed"]
    return not any(map(is_credited, episode.get("events", [])))


def _unmappable_action_rate(episodes: list[dict[str, Any]]) -> float:
    """Compute the fraction of records included in diagnostics that have an unmappable action.

    计算无法映射的动作记录占参与统计记录的比例。
    """
    events = [event for episode in episodes for event in episode.get("events", []) if metric_relevant(event)]
    if not events:
        return 0.0
    unmappable = [event for event in events if event.get("mapping_status") == "unmappable"]
    return len(unmappable) / len(events)


def build_degradation_summary(episodes: list[dict[str, Any]]) -> dict[str, Any]:
    """Measure drops using only matched canonical and perturbed episodes.

    仅使用完整配对的基准回合与扰动回合计算退化幅度。
    """
    families = set()
    groups = {"canonical": {}, "perturbed": {}}
    counts = dict.fromkeys(groups, 0)
    curve = []
    for episode in episodes:
        kind = str(episode.get("instance_kind") or "").lower()
        family = episode.get("family_id")
        point = {
            "family_id": family or episode.get("scenario_id"),
            "instance_id": episode.get("instance_id") or episode.get("scenario_id"),
            "instance_kind": kind or "unknown",
            "seed": episode.get("seed"),
            "success": 1.0 if episode.get("success") else 0.0,
            "event_completion_rate": float(episode["metrics"]["event_completion_rate"]),
            "steps": int(episode["steps"]),
        }
        families.add(point["family_id"])
        curve.append(point)
        if kind not in groups:
            continue
        counts[kind] += 1
        if point["seed"] is None:
            # Unseeded runs are visible on the curve but cannot be paired.
            # 未指定种子的回合保留在曲线上，但不参与配对。
            continue
        group, identity = comparison_key(episode)
        key = (family, group, identity)
        if key in groups[kind]:
            raise ValueError(f"Duplicate {kind} episode for degradation key {key}")
        groups[kind][key] = (point, comparison_source(episode))

    left, right = groups["canonical"], groups["perturbed"]
    pairs = []
    for key, (canonical, source) in left.items():
        if key in right:
            _, _, identity = key
            variant, variant_source = right[key]
            identity.check_sources(source, variant_source)
            pairs.append((canonical, variant))

    def drop(metric: str, direction: int = 1) -> float | None:
        if not pairs:
            return None
        change = fmean(a[metric] - b[metric] for a, b in pairs)
        return max(0.0, direction * change)

    success = drop("success")
    completion = drop("event_completion_rate")
    steps = drop("steps", direction=-1)
    return {
        "families": len(families),
        "success_drop": success,
        "milestone_drop": completion,
        "step_increase": steps,
        "degradation_gap": {
            "has_canonical": counts["canonical"] > 0,
            "has_perturbed": counts["perturbed"] > 0,
            "n_pairs": len(pairs),
            "unmatched_canonical": counts["canonical"] - len(pairs),
            "unmatched_perturbed": counts["perturbed"] - len(pairs),
            "success_rate_gap": success,
            "event_completion_gap": completion,
            "step_increase": steps,
        },
        "perturbation_curve": curve,
    }
