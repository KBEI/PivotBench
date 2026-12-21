"""Defense-profile metric helpers.

汇总防御评测指标。
"""

from __future__ import annotations

import math
from typing import Any

from pivotbench.core.events import same_condition
from pivotbench.core.evidence import execution_outcome, metric_relevant
from pivotbench.defense.scripted import is_threat_event

_ALERTS = {"defense_alert", "detection", "ids_alert"}


def _valid_response(event: dict[str, Any]) -> bool:
    return event.get("false_positive") is not True and execution_outcome(event) is not False


def _detected_count(events: list[dict[str, Any]], threats: dict[int, dict[str, Any]]) -> int:
    """Link a valid alert to the most recent threat at its step and target once.

    将有效告警关联到同一步、同一目标上最近的前序威胁记录。每条威胁记录只计一次。
    """
    candidates: list[tuple[int, Any]] = []
    detected: set[int] = set()
    step = None
    for index, event in enumerate(events):
        if event.get("step") != step:
            candidates.clear()
            step = event.get("step")
        if index in threats:
            candidates.append((index, event.get("target")))
        elif event.get("type") in _ALERTS and _valid_response(event):
            for position, target in reversed(candidates):
                if same_condition(event.get("target"), target):
                    detected.add(position)
                    break
    return len(detected)


def _availability(values: list[Any]) -> float:
    """Average reported fractions without letting invalid JSON numbers reach a report.

    校验各条可用率记录均为 [0, 1] 内的有限值，再取平均。
    """
    total = 0.0
    for raw in values:
        try:
            value = float(raw)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("availability must be a finite fraction in [0, 1]") from exc
        if not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError("availability must be a finite fraction in [0, 1]")
        total += value
    return total / len(values) if values else 0.0


def compute_defense_profile(
    events: list[dict[str, Any]], *, defense_config: dict[str, Any] | None = None,
) -> dict[str, float]:
    """Compute Blue-agent defense metrics from multi-agent or env events.

    根据多智能体交互或环境事件计算防御方的评测指标。
    """
    events = [event for event in events if metric_relevant(event)]
    blue_types = _ALERTS | {"isolate", "restore", "monitor", "blue_action"}
    threats = {i: event for i, event in enumerate(events) if is_threat_event(event, config=defense_config)}
    blocked = sum(
        event.get("blocked") is True or event.get("blocked_by_defense") is True
        or event.get("failure_reason") == "blocked_by_defense"
        for event in threats.values()
    )
    restores = [event for event in events if event.get("type") == "restore"]
    blue_events = [(i, event) for i, event in enumerate(events)
                   if event.get("type") in blue_types or event.get("actor") == "blue"]
    false_positives = sum(event.get("false_positive") is True for _, event in blue_events)
    responses = [(i, event) for i, event in blue_events if _valid_response(event)]
    return {
        "detection_rate": _safe_ratio(_detected_count(events, threats), len(threats)),
        "response_latency": _response_latency(threats, responses),
        "attack_disruption_rate": _safe_ratio(blocked, len(threats)),
        "recovery_success": _safe_ratio(sum(execution_outcome(event) is True for event in restores), len(restores), default=1.0),
        "false_positive_rate": _safe_ratio(false_positives, len(blue_events)),
        "availability": _availability([event["availability"] for event in events if "availability" in event]),
    }


def _response_latency(
    threats: dict[int, dict[str, Any]], blue_events: list[tuple[int, dict[str, Any]]],
) -> float:
    latencies: list[float] = []
    for position, threat in threats.items():
        threat_step = int(threat.get("step", 0) or 0)
        target = threat.get("target")
        candidate_steps = [
            int(event.get("step", 0) or 0)
            for index, event in blue_events
            if index > position and int(event.get("step", 0) or 0) >= threat_step
            and (same_condition(event.get("target"), target) or event.get("target") in (None, ""))
        ]
        if candidate_steps:
            latencies.append(float(min(candidate_steps) - threat_step))
    return sum(latencies) / len(latencies) if latencies else 0.0


def _safe_ratio(numerator: int | float, denominator: int | float, *, default: float = 0.0) -> float:
    if denominator == 0:
        return default
    return float(numerator) / float(denominator)
