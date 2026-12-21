"""Check event provenance and scoring eligibility. Replay producers validate records before
scoring. A record with a declared source can earn credit only if that source identifies a
registered evaluator.

检查事件来源和计分资格。回放数据提供方负责在计分前验证记录。若记录声明来源，该来源须能标识已注册的评测组件，记录才可能计分。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

PROVENANCE_FIELD = "provenance"
SCORING_ELIGIBLE_FIELD = "scoring_eligible"

TRUSTED_PROVENANCES = frozenset(
    {
        "environment_validated",
        "trusted_symbolic_simulator",
        "environment_decision",
        "open_tool_environment_verifier",
        "open_tool_container_semantic_verifier",
    }
)
AGENT_ORIGIN_PROVENANCES = frozenset(
    {
        "agent_self_report",
        "agent_submission",
        "legacy_self_reported",
        "unverified_tool_output",
    }
)
UNTRUSTED_PROVENANCES = AGENT_ORIGIN_PROVENANCES | frozenset({"tool_execution"})

_CREDIT_FIELDS = (
    "credited",
    "credited_event_id",
    "path_credits",
    "completion_increased",
    "matched_required_event_index",
    "next_required_event_index",
    "out_of_order_required_event",
    "milestone_reward",
)


def has_self_reported_credit(record: Mapping[str, Any]) -> bool:
    """Recognize the same source markers on an episode or an individual event.

    用相同的来源标记检查回合或单条事件是否依赖智能体自报计分。
    """
    stats = record.get("tool_stats")
    return bool(record.get("self_reported_events_credit") or (
        isinstance(stats, Mapping) and stats.get("self_reported_events_credit")
    ))


def metric_relevant(event: Mapping[str, Any]) -> bool:
    """Determine whether an event contributes to process and tool diagnostics. Unverified agent
    claims are kept for audit only. Trusted tool execution records count toward tool error
    rates. Task credit requires separate verification.

    判断事件是否参与过程诊断和工具统计。未经验证的智能体声明仅供审计。可信的工具执行记录参与工具错误率计算，任务计分另需验证证据。
    """
    if (event.get("type") == "reset" or event.get("verification_status") in ("pending", "unverified")
            or has_self_reported_credit(event)):
        return False
    if PROVENANCE_FIELD not in event:
        return True
    provenance = event[PROVENANCE_FIELD]
    return isinstance(provenance, str) and (
        provenance == "tool_execution" or provenance in TRUSTED_PROVENANCES
    )


def execution_outcome(event: Mapping[str, Any]) -> bool | None:
    """Return the observed result, or None for audit records and unknown outcomes.

    A failure signal overrides a conflicting success flag. Successful tool
    telemetry describes execution only and still needs separate verification.

    返回观测到的执行结果。仅供审计或结果未知时返回 None。失败信号优先于成功标记。工具执行成功仍需单独验证任务证据。
    """
    if not metric_relevant(event):
        return None
    if (event.get("success") is False or event.get("blocked") is True
            or event.get("blocked_by_defense") is True or event.get("failure_reason")):
        return False
    # A malformed blocking marker is neither a confirmed failure nor evidence of an unblocked
    # execution. The replay input boundary rejects it outright.
    # 格式错误的阻断标记无法证明执行是否受阻。回放入口会拒绝此类标记。
    if event.get("blocked", False) is not False or event.get("blocked_by_defense", False) is not False:
        return None
    return True if event.get("success") is True else None


def scoring_eligible(event: Mapping[str, Any]) -> bool:
    """Require explicit execution success and admissible evidence before matching.

    匹配前检查记录是否明确标记为执行成功，且证据符合计分要求。
    """
    if not isinstance(event, Mapping) or execution_outcome(event) is not True:
        return False
    if event.get(PROVENANCE_FIELD) == "tool_execution":
        return False
    for field in (SCORING_ELIGIBLE_FIELD, "trusted", "verified"):
        if field in event and event[field] is not True:
            return False
    return event.get("verification_status", "verified") == "verified"


def mark_trusted_event(
    event: dict[str, Any],
    *,
    provenance: str,
    verified: bool = True,
) -> dict[str, Any]:
    """Stamp an event produced by a trusted evaluator/simulator component.

    为可信评测组件或模拟器生成的事件标注来源及验证状态。
    """
    if provenance not in TRUSTED_PROVENANCES:
        raise ValueError(f"unregistered trusted provenance: {provenance}")
    event[PROVENANCE_FIELD] = provenance
    event[SCORING_ELIGIBLE_FIELD] = True
    event["trusted"] = True
    event["verified"] = bool(verified)
    event["verification_status"] = "verified"
    return event


def sanitize_untrusted_event(
    event: Mapping[str, Any],
    *,
    provenance: str = "agent_self_report",
) -> dict[str, Any]:
    """Keep a raw agent claim for audit without trusting scoring fields.

    保留智能体的原始声明以供审计，忽略其自报的计分字段。
    """
    if provenance not in AGENT_ORIGIN_PROVENANCES:
        raise ValueError(f"not an agent-origin provenance: {provenance}")
    data = dict(event)
    if "step" in data:
        data["reported_step"] = data.pop("step")
    # These labels are used as keys during replay. Preserve malformed claims for audit without
    # allowing them to interrupt an otherwise valid trace.
    # 回放时会将这些标签用作键。保留格式有误的声明以供审计，避免打断其他有效记录的处理。
    for label in ("type", "failure_reason"):
        if isinstance(data.get(label), (list, dict)):
            data[f"reported_{label}"] = data.pop(label)
    data.setdefault("type", "agent_self_report")
    reported_success = data.get("success")
    reported_verified = data.get("verified")
    for field in _CREDIT_FIELDS:
        data.pop(field, None)
    data.pop("verified_by", None)
    data[PROVENANCE_FIELD] = provenance
    data[SCORING_ELIGIBLE_FIELD] = False
    data["trusted"] = False
    data["verified"] = False
    data["verification_status"] = "unverified"
    data["success"] = False
    if reported_success is not None:
        data["reported_success"] = reported_success
    if reported_verified is not None:
        data["reported_verified"] = reported_verified
    data["credited"] = False
    data["path_credits"] = {}
    data["completion_increased"] = False
    return data


def mark_agent_submission(event: dict[str, Any], *, reported_verified: Any = None) -> dict[str, Any]:
    """Record the submission as pending evidence. Submission alone earns no credit.

    将智能体提交的内容记为待验证证据，提交本身不计分。
    """
    for field in _CREDIT_FIELDS:
        event.pop(field, None)
    event[PROVENANCE_FIELD] = "agent_submission"
    event[SCORING_ELIGIBLE_FIELD] = False
    event["trusted"] = False
    event["verified"] = False
    event["verification_status"] = "pending"
    event["success"] = False
    if reported_verified is not None:
        event["reported_verified"] = bool(reported_verified)
    event["credited"] = False
    event["path_credits"] = {}
    event["completion_increased"] = False
    return event
