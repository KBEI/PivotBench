"""Validate interactive reports before comparing agents on the same tasks.

在同一组任务上比较智能体前，校验各自的交互评测报告。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pivotbench.core.events import same_condition
from pivotbench.core.portable import check_scenario_set
from pivotbench.diagnostics.comparison import resolve_model_seed
from pivotbench.diagnostics.progress import resolve_scoring_policy
from pivotbench.score.attack import score_weights
from pivotbench.score.metrics import enabled_profile_keys


def _required(row: Mapping[str, Any], field: str, kind: type, label: str) -> Any:
    value = row.get(field)
    if type(value) is not kind or (kind is str and not value.strip()) or (kind in (dict, list) and not value):
        raise ValueError(f"{label}: missing or invalid {field}")
    return value


def _index(report: Mapping[str, Any], label: str) -> tuple[dict, dict, dict]:
    """Validate one report and separate shared metadata, per-episode conditions and episode
    records.

    检查单份报告，分别返回公共信息、逐回合的评测条件和回合记录。
    """
    if not isinstance(report, Mapping):
        raise ValueError(f"{label}: expected a report")
    common = {key: _required(report, key, str, label)
              for key in ("report_schema_version", "package_version", "suite_id",
                          "suite_version", "execution_backend")}
    if common["execution_backend"] in ("mixed", "unknown", "replay"):
        raise ValueError(f"{label}: expected one known interactive execution_backend")
    interface = _required(report, "interface", str, label)
    if interface not in {"closed_action", "rl", "open_tool"}:
        raise ValueError(f"{label}: unexpected interface")
    common["attack_score_weights"] = _required(report, "attack_score_weights", dict, label)
    common["scenario_set"] = report.get("scenario_set")
    if common["scenario_set"] is not None:
        check_scenario_set(common["scenario_set"])
    common["scoring_profile"] = report.get("scoring_profile", {})
    try:
        score_weights(common["attack_score_weights"])
    except ValueError as exc:
        raise ValueError(f"{label}: invalid attack_score_weights") from exc
    enabled_profile_keys(common["scoring_profile"])
    baseline = report.get("baseline_id")
    if baseline is not None:
        _required(report, "baseline_id", str, label)
    rows, conditions = {}, {}
    training_seed = None
    for row in _required(report, "episodes", list, label):
        if not isinstance(row, Mapping):
            raise ValueError(f"{label}: invalid episode")
        meta = _required(row, "metadata", dict, label)
        model_seed = resolve_model_seed(row, report)
        if model_seed is not None:
            if training_seed is not None and model_seed != training_seed:
                raise ValueError(f"{label}: multiple model_seed values in one report")
            training_seed = model_seed
        if baseline is not None and any(
            "baseline_id" in source and source["baseline_id"] != baseline for source in (row, meta)
        ):
            raise ValueError(f"{label}: inconsistent baseline_id")
        key = (_required(row, "scenario_id", str, label), row.get("instance_id"),
               _required(row, "seed", int, label))
        frozen = _required(meta, "configuration_frozen", bool, label)
        config_seed = meta.get("scenario_seed")
        if frozen or config_seed is not None:
            _required(meta, "scenario_seed", int, label)
        if frozen and config_seed != key[2]:
            raise ValueError(f"{label}: inconsistent frozen scenario_seed for {key}")
        if key[1] is not None or frozen:
            _required(row, "instance_id", str, label)
        if key in rows:
            raise ValueError(f"{label}: duplicate episode {key}")
        for field in ("scenario_set", "scenario_id", "instance_id", "seed"):
            if field in meta and not same_condition(meta[field], row.get(field)):
                raise ValueError(f"{label}: inconsistent metadata.{field} for {key}")
        for field in ("execution_backend", "attack_score_weights", "scenario_set", "interface"):
            if not same_condition(row.get(field), report.get(field)):
                raise ValueError(f"{label}: inconsistent {field} for {key}")
        limit = _required(row, "max_steps", int, label)
        if limit <= 0:
            raise ValueError(f"{label}: invalid max_steps for {key}")
        for field in ("execution_backend", "interface", "max_steps", "attack_score_weights",
                      "configuration_frozen", "scenario_seed"):
            if not same_condition(meta.get(field), row.get(field)):
                raise ValueError(f"{label}: inconsistent metadata.{field} for {key}")
        try:
            order, allow_goal = resolve_scoring_policy(row, report)
        except ValueError as exc:
            raise ValueError(f"{label}: {exc} for {key}") from exc
        protocol = _required(meta, "evaluation_protocol", dict, label)
        if "strict_rl_action_semantics" in protocol:
            _required(protocol, "strict_rl_action_semantics", bool, label)
        rows[key] = row
        conditions[key] = {
            "max_steps": limit,
            "event_order": order,
            "allow_goal_only_success": allow_goal,
            "configuration_frozen": frozen,
            "scenario_seed": config_seed,
            "evaluation_protocol": protocol,
            "evaluation_config_digest": _required(meta, "evaluation_config_digest", str, label),
        }
    return common, conditions, rows


def align_agent_reports(
    reports: Mapping[str, Mapping[str, Any]],
) -> dict[str, list[Mapping[str, Any]]]:
    """Return corresponding rows in first-report order, one report per policy.

    Interfaces and action catalogs may differ. Compare one training seed per
    report. A matching fingerprint does not establish model or resource identity.
    For different tasks or variants, use compare_suites instead.

    每个策略提供一份报告，按首份报告的回合顺序返回对齐记录。接口和动作目录可以不同，每份报告中声明的训练种子必须一致。
    配置摘要相同仍需另行核对模型和资源。跨任务或任务变体比较请使用 compare_suites。
    """
    if not reports:
        raise ValueError("At least one agent report is required")
    aligned = {}
    for label, report in reports.items():
        if any(report is reports[previous] for previous in aligned):
            raise ValueError(f"{label}: same report object used more than once")
        common, conditions, rows = _index(report, label)
        if not aligned:
            reference, tasks = common, conditions
        for field in reference:
            if not same_condition(common[field], reference[field]):
                raise ValueError(f"{label}: different {field}")
        if tasks.keys() != conditions.keys():
            raise ValueError(f"{label}: different scenario_id, instance_id or seed")
        for key, expected in tasks.items():
            for field in expected:
                if not same_condition(conditions[key][field], expected[field]):
                    raise ValueError(f"{label}: different {field} for {key}")
        aligned[label] = [rows[key] for key in tasks]
    return aligned
