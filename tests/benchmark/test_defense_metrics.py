"""Defense coverage is per threat. The noise proxy is per record.

防御覆盖率按威胁统计，噪声代理指标按记录统计。
"""

import pytest

from pivotbench.score.defense import compute_defense_profile
from pivotbench.score.metrics import compute_episode_metrics, filter_aggregate_metrics
from pivotbench.score.aggregate import aggregate_metrics


def test_coverage_counts_threats_once_without_changing_alert_frequency():
    threat = dict(type="scan", step=1, target="A", success=True)
    alert = dict(type="defense_alert", step=1, target="A", success=True)
    events = [
        threat, alert, alert.copy(), dict(alert, type="detection"),
        dict(threat, step=2, blocked_by_defense=True), dict(alert, step=2, target="B"),
        dict(alert, step=2, false_positive=True), dict(alert, step=2, success=False),
        dict(alert, step=3), dict(threat, step=4, benign=True, blocked=True),
        dict(alert, step=4), dict(type="other", step=4, blocked=True, availability=0.7),
    ]
    result = compute_episode_metrics(events=events, steps=4, success=False, total_reward=0.0)
    assert result.detection_rate == result.attack_disruption_rate == 0.5
    assert result.detection_event_rate == pytest.approx(8 / 12)
    aggregate = filter_aggregate_metrics(aggregate_metrics([result]), {"defense_profile": True})
    assert aggregate["availability"] == 0.7 and aggregate["detection_rate"] == 0.5


def test_audit_records_and_alerts_without_a_threat_do_not_count_as_detections():
    events = [{"type": "detection"}, {"type": "scan", "verification_status": "pending"},
              {"type": "restore", "blocked": True}]
    defense = compute_defense_profile(events)
    assert defense["detection_rate"] == defense["attack_disruption_rate"] == 0


@pytest.mark.parametrize("bad", [None, {}, "NaN", "Infinity", 10**500, -0.2, 1.1])
def test_invalid_availability_is_rejected_without_contaminating_other_records(bad):
    with pytest.raises(ValueError, match="availability"):
        compute_defense_profile([{"type": "sample", "availability": bad}])
    records = [{"type": "sample", "availability": bad, "verification_status": "pending"},
               {"type": "sample", "availability": 0}, {"type": "sample", "availability": 1}]
    assert compute_defense_profile(records)["availability"] == 0.5


def test_delayed_response_has_latency_but_no_same_step_coverage():
    defense = compute_defense_profile([
        {"type": "scan", "step": 1, "target": "A"},
        {"type": "ids_alert", "step": 1, "target": "A", "false_positive": True},
        {"type": "detection", "step": 4, "target": "A"},
    ])
    assert defense["detection_rate"] == 0 and defense["response_latency"] == 3


def test_report_uses_active_threat_types_for_all_coverage_metrics():
    from types import SimpleNamespace
    from pivotbench.eval.runners.trace import build_episode_trace

    events = [
        dict(type="unexpected_order", step=1, target="box", blocked=True),
        dict(type="defense_alert", step=1, target="box", success=True),
        dict(type="unexpected_order", step=2, target="box", benign=True),
    ]
    env = SimpleNamespace(
        config={}, defense_config={"threat_actions": ["unexpected_order"]},
        current_step=2, events=events, scenario=SimpleNamespace(validation={}, token_budget=None),
    )
    trace = build_episode_trace(
        scenario_id="parcel", seed=3, env=env, total_reward=0, success=False, max_steps=2,
        wall_clock_seconds=0, fallback_command_count=2,
    )
    assert trace.metrics.detection_rate == trace.metrics.attack_disruption_rate == 1
    assert compute_defense_profile(events)["detection_rate"] == 0


def test_prior_alert_at_same_step_cannot_respond_to_a_later_record():
    alert = dict(type="detection", step=1, target="box", success=True)
    records = [alert, dict(type="unexpected_order", step=1, target="box"), dict(alert, step=4)]
    profile = compute_defense_profile(records, defense_config={"threat_actions": ["unexpected_order"]})
    assert profile["response_latency"] == 3 and profile["detection_rate"] == 0
