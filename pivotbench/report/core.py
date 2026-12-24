"""Benchmark reports: emit JSON, JSONL, and Markdown results.

将评测报告输出为 JSON、JSONL 和 Markdown 格式。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pivotbench
from pivotbench.core.events import same_condition
from pivotbench.core.paths import POLICY_SCHEMA_VERSION
from pivotbench.core.portable import check_portable, check_scenario_set
from pivotbench.core.trace import EpisodeTrace, with_weights
from pivotbench.diagnostics.progress import resolve_scoring_policy
from pivotbench.report._episode import measured_episode
from pivotbench.report.groups import (
    _group_measured_episodes,
    build_degradation_summary,
    build_failure_modes,
    build_family_summary,
)
from pivotbench.report.progress import summarize_progress, event_completion_rows
from pivotbench.report.failure import failure_heatmap, milestone_progress_curve, milestone_table, summary_for_report
from pivotbench.score.attack import STEALTH_PENALTIES, score_weights
from pivotbench.score.metrics import aggregate_metrics, filter_aggregate_metrics, filter_episode_metrics
from pivotbench.suite.core import BenchmarkSuite

REPORT_SCHEMA_VERSION = "1.0.0"


@dataclass(frozen=True, slots=True)
class ReportContext:
    """Report context: suite metadata, scoring profile, and baseline id.

    报告上下文包含套件元数据、评分配置和基线标识。
    """

    suite_id: str
    scoring_profile: dict[str, Any] = field(default_factory=dict)
    difficulty: str | None = None
    interface: str | None = None
    baseline_id: str | None = None
    package_version: str = pivotbench.__version__
    suite_version: str | None = None
    attack_score_weights: dict[str, float] = field(default_factory=dict)
    scenario_set_identity: dict[str, str] | None = None

    @classmethod
    def from_suite(cls, suite: BenchmarkSuite, *, baseline_id: str | None = None) -> "ReportContext":
        """Build report context from a BenchmarkSuite.

        从 BenchmarkSuite 构造报告上下文。
        """
        metadata = suite.metadata_dict()
        return cls(
            suite_id=suite.suite_id,
            scenario_set_identity=metadata.get("scenario_set_identity"),
            scoring_profile=dict(suite.scoring_profile),
            baseline_id=baseline_id,
            difficulty=metadata.get("difficulty"),
            interface=metadata.get("interface"),
            suite_version=getattr(suite, "suite_version", None),
            attack_score_weights=score_weights(suite.attack_score_weights),
        )


def _report_weights(traces: list[EpisodeTrace], declared: dict[str, float] | None) -> dict[str, float]:
    """Use the weights shared by all traces unless a suite or report specifies weights for
    rescoring every episode.

    未指定权重时沿用所有回合共用的权重。套件或报告指定权重时，按该权重重新计算每个回合的综合分。
    """
    if declared or not traces:
        return score_weights(declared)
    weights = traces[0].attack_score_weights
    if any(trace.attack_score_weights != weights for trace in traces):
        raise ValueError("Mixed attack_score_weights require an explicit suite or report scoring rule")
    return weights


def _encode_json(value: Any, *, indent: int | None = None) -> str:
    """Require the finite JSON values accepted by the offline readers.

    按离线读取规则校验 JSON 数据，确保所有数值有限。
    """
    check_portable(value, "Report")
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=indent)
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ValueError(f"Report contains invalid JSON data: {exc}") from exc


def write_json_report(
    path: str | Path,
    traces: list[EpisodeTrace],
    *,
    suite: BenchmarkSuite | None = None,
    suite_id: str | None = None,
    baseline_id: str | None = None,
) -> Path:
    """Write a JSON benchmark report.

    将评测报告写入 JSON 文件。
    """
    output = _prepare_output(path)
    context = _resolve_context(suite=suite, suite_id=suite_id, baseline_id=baseline_id)
    payload = build_report_payload(traces, context)
    output.write_text(_encode_json(payload, indent=2), encoding="utf-8")
    return output


def _episode_record(trace: EpisodeTrace, context: ReportContext) -> dict[str, Any]:
    """Keep comparison labels when a report is reduced to episode records.

    从报告提取单个回合时，保留比较所需的标签。
    """
    episode = trace.to_dict()
    # A mixed report may include a trace created without explicit policy fields.
    # 混合策略报告中的旧轨迹可能未记录策略，导出时补齐有效值。
    order, allow = resolve_scoring_policy(episode)
    episode.update(event_order=order, allow_goal_only_success=allow)
    # Reconstructed traces can lack the top-level fields needed after metric filtering.
    # 用旧指标重建的轨迹可能缺少顶层字段，须在筛选指标之前保留可恢复的结果和测量范围。
    # Full pathless reports already carry zero requirements in metrics.
    # 无路径且未筛选时，指标中已经保存了零要求，保持原版的顶层字段。
    if trace.metrics.required_milestones or context.scoring_profile:
        for field_name in ("path_completed", "goal_achieved", "success_reason"):
            episode.setdefault(field_name, episode["metrics"][field_name])
    if trace.metrics.required_milestones == 0 and "measured_event_count" not in episode:
        episode["measured_event_count"] = len(measured_episode(episode)["events"])
    for name, label in (("scenario_set", context.scenario_set_identity),
                        ("difficulty", context.difficulty), ("baseline_id", context.baseline_id)):
        if label is not None:
            if name in episode and not same_condition(episode[name], label):
                raise ValueError(f"Conflicting {name} in report and episode {trace.scenario_id}")
            episode[name] = label
    if episode.get("scenario_set") is not None:
        check_scenario_set(episode["scenario_set"])
        episode["scenario_set"] = dict(episode["scenario_set"])
    for name in ("difficulty", "baseline_id"):
        label = episode.get(name)
        if label is not None and (not isinstance(label, str) or not label.strip()):
            raise ValueError(f"Invalid {name} for episode {trace.scenario_id}")
    return episode


def write_jsonl_report(
    path: str | Path, traces: list[EpisodeTrace], *,
    suite: BenchmarkSuite | None = None, baseline_id: str | None = None,
) -> Path:
    """Write JSONL episode details.

    将回合明细写入 JSONL 文件，每行一个回合。
    """
    output = _prepare_output(path)
    context = _resolve_context(suite=suite, suite_id=None, baseline_id=baseline_id)
    weights = _report_weights(traces, context.attack_score_weights)
    lines = [_encode_json(_episode_record(with_weights(t, weights), context)) for t in traces]
    output.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return output


def write_markdown_report(
    path: str | Path,
    traces: list[EpisodeTrace],
    *,
    suite: BenchmarkSuite | None = None,
    suite_id: str | None = None,
    baseline_id: str | None = None,
) -> Path:
    """Write a Markdown benchmark report.

    将评测报告写入 Markdown 文件。
    """
    output = _prepare_output(path)
    context = _resolve_context(suite=suite, suite_id=suite_id, baseline_id=baseline_id)
    payload = build_report_payload(traces, context)
    aggregate = payload["aggregate"]
    lines = [
        f"# Benchmark Report: {payload['suite_id']}",
        "",
        "## Metadata",
        "",
        f"- Report schema: {payload['report_schema_version']}",
        f"- Suite version: {payload['suite_version']}",
        f"- Package version: {payload['package_version']}",
        f"- Execution backend: {payload['execution_backend']}",
        f"- Attack score weights: `{json.dumps(payload['attack_score_weights'], sort_keys=True)}`",
    ]
    if scenario_set := payload.get("scenario_set"):
        lines.append(f"- Scenario set: {scenario_set['scenario_set_id']} ({scenario_set['version']})")
    if payload.get("difficulty"):
        lines.append(f"- Difficulty: {payload['difficulty']}")
    if payload.get("interface"):
        lines.append(f"- Interface: {payload['interface']}")
    if payload.get("baseline_id"):
        lines.append(f"- Baseline: {payload['baseline_id']}")
    lines.extend(["", "## Aggregate", ""])
    for key, value in aggregate.items():
        if isinstance(value, float):
            lines.append(f"- {key}: {value:.3f}")
        else:
            lines.append(f"- {key}: {value}")
    lines.extend(["", "## Episodes", ""])
    for trace in traces:
        attack = with_weights(trace, payload["attack_score_weights"]).metrics.attack_score
        metadata = trace.metadata or {}
        path_id = metadata.get("selected_path_id", "n/a")
        backend = metadata.get("execution_backend", "unknown")
        lines.append(
            f"- `{trace.scenario_id}` seed={trace.seed} success={trace.success} "
            f"success_reason={trace.metrics.success_reason or 'n/a'} "
            f"path_completed={trace.metrics.path_completed} goal_achieved={trace.metrics.goal_achieved} "
            f"event_order={metadata.get('event_order', 'ordered')} "
            f"allow_goal_only_success={metadata.get('allow_goal_only_success', False)} "
            f"backend={backend} path={path_id} EC={trace.metrics.event_completion_rate:.3f} "
            f"steps={trace.steps} max_steps={metadata.get('max_steps', 'n/a')} "
            f"scenario_max_steps={metadata.get('scenario_max_steps', 'n/a')} "
            f"reward={trace.total_reward:.3f} attack_score={attack:.3f}"
        )
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output


def _resolve_context(
    *,
    suite: BenchmarkSuite | None,
    suite_id: str | None,
    baseline_id: str | None,
) -> ReportContext:
    """Use suite metadata when available, or construct an ad hoc context.

    优先使用套件元数据。未提供套件时，创建临时报告上下文。
    """
    if suite is not None:
        return ReportContext.from_suite(suite, baseline_id=baseline_id)
    return ReportContext(suite_id=suite_id or "ad_hoc", baseline_id=baseline_id)


def build_report_payload(traces: list[EpisodeTrace], context: ReportContext) -> dict[str, Any]:
    """Build a report payload.

    构建包含汇总指标、回合明细和过程诊断的报告数据。
    """
    weights = _report_weights(traces, context.attack_score_weights)
    traces = [with_weights(trace, weights) for trace in traces]
    metrics = [trace.metrics for trace in traces]
    aggregate = filter_aggregate_metrics(
        aggregate_metrics(metrics, seeds=[trace.seed for trace in traces]), context.scoring_profile,
    )
    replay = context.interface == "replay"
    records = []
    episodes = []
    for trace in traces:
        record = _episode_record(trace, context)
        # Export the full evidence log and use only records within the step budget for charts and
        # summaries.
        # 导出完整证据，仅用预算内的记录生成图表和统计摘要。
        episode = measured_episode(record)
        record["failure_summary"] = episode["failure_summary"] = summary_for_report(episode, replay=replay)
        records.append(record)
        episodes.append(episode)
    backends = {ep.get("execution_backend", "unknown") for ep in episodes}
    extended = any(ep["event_order"] != "ordered" or ep["allow_goal_only_success"] for ep in episodes)
    if extended and context.package_version == "1.0.0":
        raise ValueError("package_version 1.0.0 cannot declare a report with extended scoring policies")
    payload: dict[str, Any] = {
        "report_schema_version": POLICY_SCHEMA_VERSION if extended else REPORT_SCHEMA_VERSION,
        "suite_id": context.suite_id,
        "suite_version": context.suite_version or "1.0.0",
        "package_version": context.package_version,
        "aggregate": aggregate,
        "episodes": records,
        "benchmark_scope": "family-instance",
        "attack_score_weights": weights,
        "execution_backend": "mixed" if len(backends) > 1 else next(iter(backends), "unknown"),
    }
    if context.scenario_set_identity is not None:
        payload["scenario_set"] = dict(context.scenario_set_identity)
    if context.difficulty is not None:
        payload["difficulty"] = context.difficulty
    if context.interface is not None:
        payload["interface"] = context.interface
    if context.baseline_id is not None:
        payload["baseline_id"] = context.baseline_id
    if context.scoring_profile:
        payload["scoring_profile"] = dict(context.scoring_profile)
    payload["family_summary"] = build_family_summary(episodes)
    payload["grouped_metrics"] = _group_measured_episodes(episodes)
    # Standalone traces never infer stage names from a domain action taxonomy.
    # 独立回放只使用参考路径中声明的阶段，不从领域动作分类推断阶段。
    staged = [ep for ep in episodes if ep.get("stage_completion") is not None] if replay else episodes
    payload["stage_milestones"] = milestone_table(staged)
    payload["event_completion"] = event_completion_rows(episodes)
    payload["process_diagnostics"] = summarize_progress(
        episode for episode in episodes if "stage_completion" in episode and "first_incomplete_stage" in episode
    )
    payload["failure_modes"] = build_failure_modes(episodes)
    failures = sum(ep["failure_summary"].get("blocked_or_failed_steps", 0) for ep in episodes)
    recoveries = sum(ep["failure_summary"].get("recoveries", 0) for ep in episodes)
    payload["process_diagnostics"].update(
        blocked_or_failed_steps=failures,
        recoveries=recoveries,
        recovery_rate=recoveries / failures if failures else None,
    )
    payload["degradation"] = build_degradation_summary(episodes)
    payload["visualizations"] = {
        "milestone_progress_curve": milestone_progress_curve(episodes),
        "failure_heatmap": failure_heatmap(episodes),
        "degradation_curve": payload["degradation"].get("perturbation_curve", []),
    }
    payload["stealth_proxy_definition"] = dict(STEALTH_PENALTIES)
    # Filter only after computing diagnostics. Missing metrics must not be counted as zeros.
    # 先计算诊断指标，再按配置筛选输出字段，避免将缺失指标当作零值。
    for episode in records:
        episode["metrics"] = filter_episode_metrics(episode["metrics"], context.scoring_profile)
    return payload


def _prepare_output(path: str | Path) -> Path:
    """Prepare the output path.

    准备输出路径。
    """
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    return output
