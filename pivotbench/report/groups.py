"""Family and episode group summaries computed before display-field filtering.

在筛选报告字段之前，按任务族和回合分组汇总指标。
"""

from __future__ import annotations

from collections.abc import Iterable
from statistics import fmean
from typing import Any

from pivotbench.core.events import is_credited
from pivotbench.core.evidence import metric_relevant
from pivotbench.core.portable import plain_text
from pivotbench.diagnostics.comparison import comparison_key, comparison_source
from pivotbench.diagnostics.progress import resolve_scoring_policy
from pivotbench.report._episode import curve_episodes, episode_values, family_id, label, measured_episode
from pivotbench.report.failure import summary_for_report


def build_family_summary(episodes: list[dict[str, Any]]) -> dict[str, Any]:
    """Build family-level summary.

    汇总任务族数量及各类实例数量。
    """
    summary: dict[str, Any] = {
        "families": len({family_id(episode) for episode in episodes}),
        "instances": len(episodes),
        "canonical_instances": 0,
        "seed_variant_instances": 0,
        "perturbed_instances": 0,
    }
    for episode in episodes:
        kind = str(label(episode, "instance_kind") or "").lower()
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
        reason = summary.get("failure_mode") or episode.get("failure_mode") or episode.get("failure_reason")
        mode = str(plain_text(reason) or "unknown")
        modes[mode] = modes.get(mode, 0) + 1
    return {"total_failures": sum(modes.values()), "by_mode": modes}


def build_grouped_metrics(episodes: list[dict[str, Any]]) -> dict[str, Any]:
    """Regroup full exported logs using the same measured records as the original report.

    对完整导出日志重新分组，沿用原报告的测量范围。
    """
    return _group_measured_episodes([measured_episode(episode) for episode in episodes])


def _group_measured_episodes(episodes: list[dict[str, Any]]) -> dict[str, Any]:
    group_specs = {
        "by_family": family_id,
        "by_seed": lambda ep: str(label(ep, "seed")),
    }
    if len({_scoring_policy(ep) for ep in episodes}) > 1:
        group_specs["by_scoring_policy"] = _scoring_policy
    for key in ("instance_kind", "difficulty", "split_family", "split_name", "path_profile", "regime"):
        if any(label(ep, key, "unknown") != "unknown" for ep in episodes):
            group_specs[f"by_{key}"] = lambda ep, key=key: str(label(ep, key, "unknown"))
    rows = [(episode, _group_values(episode)) for episode in episodes]
    return {name: _aggregate_episode_groups(rows, key_fn) for name, key_fn in group_specs.items()}


def _scoring_policy(episode: dict[str, Any]) -> str:
    order, allow_goal = resolve_scoring_policy(episode)
    rule = "path_or_goal" if allow_goal else "path_only"
    return f"{order}/{rule}"


def _group_values(episode: dict[str, Any]) -> dict[str, Any]:
    values = episode_values(episode)
    events = episode.get("events")
    if events is not None:
        if values["no_progress"] is None:
            if any(map(is_credited, events)):
                values["no_progress"] = False
            elif all(type(event.get("credited")) is bool for event in events):
                values["no_progress"] = True
        actions = [event for event in events if metric_relevant(event)]
        values["actions"] = len(actions)
        values["unmappable"] = sum(event.get("mapping_status") == "unmappable" for event in actions)
    return values


def _aggregate_episode_groups(rows: list[tuple[dict[str, Any], dict[str, Any]]], key_fn) -> dict[str, Any]:
    """Summarize episode metrics for each group defined by the caller.

    按调用方提供的分组键汇总回合指标。
    """
    groups: dict[str, list[dict[str, Any]]] = {}
    for episode, values in rows:
        groups.setdefault(key_fn(episode), []).append(values)
    output: dict[str, Any] = {}
    for key, group in groups.items():
        # Keep the whole group as the denominator for every reported measure.
        # 每个指标均以完整组为统计范围，缺值时不缩小分母。
        def mean(field: str) -> float | None:
            values = [row.get(field) for row in group]
            return None if None in values else fmean(values)

        no_progress = None
        if all(row["no_progress"] is not None for row in group):
            no_progress = sum(row["no_progress"] for row in group)
        unmappable = None
        if all("actions" in row for row in group):
            actions = sum(row["actions"] for row in group)
            unmappable = sum(row["unmappable"] for row in group) / max(1, actions)
        output[key] = {
            "episodes": len(group),
            "success_rate": mean("success"),
            "path_completion_rate": mean("path_completed"),
            "goal_only_success_rate": mean("goal_only"),
            "event_completion_rate": mean("event_completion_rate"),
            "average_steps": mean("steps"),
            "average_reward": mean("total_reward"),
            "invalid_action_rate": mean("invalid_action_rate"),
            "average_attack_score": mean("attack_score"),
            "average_wall_clock_seconds": mean("wall_clock_seconds"),
            "average_command_count": mean("command_count"),
            "no_progress_episode_count": no_progress,
            "total_episode_count": len(group),
            "unmappable_action_rate": unmappable,
            "no_progress_rate": no_progress / len(group) if no_progress is not None else None,
        }
    return output


def build_degradation_summary(episodes: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Measure drops using only matched canonical and perturbed episodes.

    仅使用完整配对的基准回合与扰动回合计算退化幅度。
    """
    families = set()
    groups = {"canonical": {}, "perturbed": {}}
    counts = dict.fromkeys(groups, 0)
    curve = []
    for episode, policy, fields in curve_episodes(episodes):
        kind = str(label(episode, "instance_kind") or "").lower()
        family = family_id(episode)
        values = episode_values(episode)
        point = {
            **fields,
            "family_id": family,
            "instance_id": label(episode, "instance_id") or label(episode, "scenario_id"),
            "instance_kind": kind or "unknown",
            "seed": label(episode, "seed"),
            "success": float(values["success"]) if values["success"] is not None else None,
            "event_completion_rate": values["event_completion_rate"],
            "steps": values["steps"],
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
        key = (family, group, policy, identity)
        if key in groups[kind]:
            raise ValueError(f"Duplicate {kind} episode for degradation key {key}")
        groups[kind][key] = (point, comparison_source(episode))

    left, right = groups["canonical"], groups["perturbed"]
    pairs = []
    for key, (canonical, source) in left.items():
        if key in right:
            _, _, _, identity = key
            variant, variant_source = right[key]
            identity.check_sources(source, variant_source)
            pairs.append((canonical, variant))

    def drop(metric: str, direction: int = 1) -> float | None:
        if not pairs or any(a[metric] is None or b[metric] is None for a, b in pairs):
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
