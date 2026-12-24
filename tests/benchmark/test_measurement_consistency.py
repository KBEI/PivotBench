"""Scoring and diagnostics depend on this episode's evidence and budget.

计分和诊断都以本回合的证据和预算为准。
"""

import json
from types import SimpleNamespace

import pytest

from pivotbench.benchmark import TaskSpec, replay
from pivotbench.diagnostics.failure import recovery_rate
from pivotbench.eval.runners.trace import build_episode_trace
from pivotbench.report import ReportContext, build_report_payload
from pivotbench.score import compute_episode_metrics
from pivotbench.score.metrics import runtime_counts


def task(**fields):
    return TaskSpec.from_dict({
        "scenario_id": "parcel",
        "validation": {"required_events": [{"type": "collect", **fields}]},
    })


def interactive(metadata, events, limit=1, *, command_count=None):
    env = SimpleNamespace(
        config={"metadata": metadata}, events=events, current_step=limit,
        scenario=SimpleNamespace(validation=task().to_dict()["validation"], token_budget=None),
    )
    return build_episode_trace(
        scenario_id="parcel", seed=3, env=env, total_reward=0, success=False,
        max_steps=limit, wall_clock_seconds=0,
        fallback_command_count=len(events) if command_count is None else command_count,
    )


def test_symbolic_action_totals_match_replay_when_no_tool_commands_ran():
    events = [{"type": "collect", "step": step, "success": True} for step in (1, 2)]
    env = SimpleNamespace(
        config={}, events=events, current_step=2, dry_run=True,
        scenario=SimpleNamespace(validation=task().to_dict()["validation"], token_budget=None),
    )
    trace = build_episode_trace(
        scenario_id="parcel", seed=3, env=env, total_reward=0, success=True,
        max_steps=2, wall_clock_seconds=0, interface="open_tool",
        fallback_command_count=0, tool_error_count=0, tool_stats={"command_count": 0},
    )
    offline = replay(task(), events, max_steps=2)
    assert trace.metrics.command_count == offline.metrics.command_count == 2
    assert trace.metrics.retry_count == offline.metrics.retry_count == 1
    assert trace.tool_stats["command_count"] == 0
    with pytest.raises(ValueError, match="retry_count"):
        runtime_counts(events, command_count=0)


def test_recovery_from_export_uses_the_episode_limit_without_changing_the_log():
    events = [
        {"type": "check", "step": 1, "success": False},
        {"type": "check", "step": 1, "blocked": True},
        {"type": "collect", "step": 1, "success": True},
        {"type": "check", "step": 2, "success": False},
    ]
    trace = replay(task(), events, max_steps=1)
    report = build_report_payload([trace], ReportContext(suite_id="parcel", interface="replay"))
    episode = json.loads(json.dumps(report))["episodes"][0]
    exported = episode["events"]
    assert len(exported) == 4
    assert recovery_rate(exported)["recovery_rate"] == pytest.approx(2 / 3)
    measured = recovery_rate(exported, max_steps=episode["max_steps"])
    assert measured == {"recoveries": 2, "blocked_or_failed_steps": 2, "recovery_rate": 1.0}
    assert measured == {key: episode["failure_summary"][key] for key in measured}
    assert episode == report["episodes"][0]


@pytest.mark.parametrize(("limit", "window", "expected"), [
    (2, None, 0), (3, None, 1), (3, 0, 0), (3, 1, 1), (4, 1, 1),
])
def test_recovery_limits_steps_before_counting_eligible_records(limit, window, expected):
    events = [
        {"type": "reset"},
        {"type": "check", "success": False},
        {"type": "submit", "provenance": "agent_submission", "verified": False},
        {"type": "collect", "success": True, "credited": True},
    ]
    result = recovery_rate(events, max_steps=limit, recovery_window=window)
    assert result["blocked_or_failed_steps"] == 1
    assert result["recoveries"] == expected


def test_recovery_at_step_limit_preserves_order_and_ignores_late_credits():
    failure = {"step": 4, "success": False}
    credit = {"step": 4, "success": True, "credited": True}
    late = {**credit, "step": 6}
    assert recovery_rate([failure, credit], max_steps=4)["recoveries"] == 1
    assert recovery_rate([credit, failure, late], max_steps=4)["recoveries"] == 0
    assert recovery_rate([failure, late], max_steps=3) == recovery_rate([])


@pytest.mark.parametrize("limit", [True, False, 0, -1, 1.5, "1"])
def test_recovery_rejects_invalid_step_limits(limit):
    with pytest.raises(ValueError, match="max_steps"):
        recovery_rate([], max_steps=limit)


def test_retry_estimate_counts_consecutive_repeats_even_after_success():
    action = {"type": "check", "target": "label", "success": True}
    events = [action, action, action, {**action, "target": "parcel"}, action, {**action, "type": "read"}]
    assert runtime_counts(events) == {"command_count": 6, "retry_count": 2, "tool_error_count": 0}
    assert runtime_counts(events, retry_count=0)["retry_count"] == 0


@pytest.mark.parametrize("prior_limit,limit,expected", [(None, 1, False), (1, 2, True)])
def test_prior_match_only_supplies_references(prior_limit, limit, expected):
    spec = task()
    events = [{"type": "wait", "success": True}, {"type": "collect", "success": True}]
    prior = spec.references.replay(events, max_steps=prior_limit)
    assert prior.success is not expected
    result = compute_episode_metrics(
        events=events, match=prior, max_steps=limit, steps=2, success=prior.success, total_reward=0,
    )
    assert result == replay(spec, events, max_steps=limit).metrics
    assert result.success is expected


def test_same_length_and_budget_cannot_transfer_credit_to_different_evidence():
    spec = task()
    other = spec.references.replay([{"type": "collect", "success": True}], max_steps=1)
    result = compute_episode_metrics(
        events=[{"type": "wait", "success": True}], match=other, max_steps=1, steps=1,
        success=True, total_reward=0,
    )
    assert not result.success and result.event_completion_rate == 0


@pytest.mark.parametrize("limit", [10, None])
@pytest.mark.parametrize("reported", [0, 1, 9])
def test_elapsed_decisions_cannot_precede_measured_evidence(limit, reported):
    events = [{"type": "collect", "step": 10, "success": True}]
    prior = task().references.replay(events)
    for source in ({"match": prior}, {"required_events": [{"type": "collect"}]}, {}):
        with pytest.raises(ValueError, match="steps=.*step 10"):
            compute_episode_metrics(
                events=events, steps=reported, max_steps=limit, total_reward=0, success=True, **source,
            )


def test_silent_steps_and_late_audit_records_do_not_change_the_evidence_prefix():
    args = dict(required_events=[{"type": "collect"}], steps=10, max_steps=10, success=False, total_reward=0)
    events = [{"type": "collect", "step": 3, "success": True}]
    base = compute_episode_metrics(**args, events=events)
    assert base.success and base.steps == 10 and base.score_efficiency == 0
    assert compute_episode_metrics(**args, events=events + [{"step": 11, "success": False}]) == base


@pytest.mark.parametrize("same_step", [False, True])
def test_scoring_and_diagnostics_use_the_same_numbered_evidence(same_step):
    events = [{"type": "reset"}, {"type": "scan", "target": "A", "success": True},
              {"type": "defense_alert", "target": "A", "success": True}]
    if same_step:
        events[-1]["step"] = 1
    steps = 1 if same_step else 2
    spec = task()
    direct = compute_episode_metrics(
        events=events, reference_paths=spec.to_dict()["validation"]["reference_paths"],
        steps=steps, max_steps=steps, success=False, total_reward=0,
    )
    # Reset and the auxiliary alert do not count as commands.
    # 重置记录和辅助告警均不计入命令次数。
    online = interactive({}, events, limit=steps, command_count=1)
    offline = replay(spec, events, max_steps=steps)
    assert direct == offline.metrics == online.metrics
    assert direct.detection_rate == float(same_step)
    assert [e["step"] for e in online.events] == [0, 1, steps]
    assert "step" not in events[1] and "credited" not in events[1]


def test_missing_step_cannot_hide_a_second_decision():
    with pytest.raises(ValueError, match="steps=.*step 2"):
        compute_episode_metrics(
            events=[{"type": "wait"}, {"type": "collect", "success": True}],
            required_events=[{"type": "collect"}], steps=1, total_reward=0, success=False,
        )


def test_credits_diagnostics_and_charts_use_one_prefix_but_export_all_evidence():
    events = [
        {"type": "reset", "step": 0},
        {"type": "wait", "success": False, "step": 1},
        {"type": "collect", "success": True, "step": 1},
        {"type": "late", "success": False, "step": 2, "mapping_status": "unmappable"},
    ]
    for trace in (interactive({}, events), replay(task(), events, max_steps=1)):
        assert trace.success and trace.steps == 1
        assert trace.metrics.command_count == 2 and trace.metrics.invalid_action_rate == 0.5
        report = build_report_payload([trace], ReportContext("parcel"))
        assert len(report["episodes"][0]["events"]) == 4
        assert report["process_diagnostics"]["blocked_or_failed_steps"] == 1
        assert report["process_diagnostics"]["recoveries"] == 1
        assert report["grouped_metrics"]["by_family"]["parcel"]["unmappable_action_rate"] == 0
        assert [row["step"] for row in report["visualizations"]["milestone_progress_curve"]] == [0, 1, 1]


@pytest.mark.parametrize("field,value", [
    ("stage_completion", {"dispatch": 1.0}), ("first_incomplete_stage", "done"),
    ("selected_path_id", "forged"), ("path_progress", {}), ("failure_summary", {}),
])
def test_both_producers_reserve_computed_diagnostics(field, value):
    metadata = {field: value}
    with pytest.raises(ValueError, match=field):
        TaskSpec.from_dict({**task().to_dict(), "metadata": metadata})
    with pytest.raises(ValueError, match=field):
        interactive(metadata, [{"type": "wait", "success": True}])


def test_custom_metadata_stays_nested_while_grouping_and_identity_survive():
    metadata = {"notes": "annotation", "path_profile": "direct", "pair_id": "p1"}
    trace = interactive(metadata, [{"type": "wait", "success": True}])
    report = build_report_payload([trace], ReportContext("parcel"))
    row = report["episodes"][0]
    assert "notes" not in row and row["metadata"]["notes"] == "annotation"
    assert row["pair_id"] == "p1"
    assert report["grouped_metrics"]["by_path_profile"]["direct"]["episodes"] == 1
    assert report["process_diagnostics"]["episodes"] == 0


@pytest.mark.parametrize("expected", [("x", [True]), ["x", (True,)]])
def test_nested_arrays_match_identically_before_and_after_json(expected):
    spec = task(tags=expected)
    events = [
        {"type": "collect", "success": True, "tags": ("x", (1,)), "target": ("a",)},
        {"type": "collect", "success": True, "tags": ["x", [True]], "target": ["a"]},
    ]
    before = replay(spec, events, max_steps=2)
    restored = TaskSpec.from_dict(json.loads(json.dumps(spec.to_dict())))
    after = replay(restored, json.loads(json.dumps(before.events)), max_steps=2)
    for trace in (before, after):
        assert [event["credited"] for event in trace.events] == [False, True]
        assert trace.metrics.retry_count == 1
    assert before.metrics == after.metrics


def test_report_penalties_describe_the_actual_score_and_are_independent_copies():
    trace = replay(task(), [{"type": "wait", "success": False}], max_steps=1)
    report = build_report_payload([trace], ReportContext("parcel"))
    penalties = report["stealth_proxy_definition"]
    assert trace.metrics.score_stealth == 1 - sum(
        weight * getattr(trace.metrics, field) for field, weight in penalties.items()
    )
    penalties["invalid_action_rate"] = 0.0
    assert build_report_payload([trace], ReportContext("parcel"))["stealth_proxy_definition"]["invalid_action_rate"] == 0.35


def test_scenario_rejects_diagnostic_labels_before_any_run():
    from pivotbench.core.exceptions import ConfigError
    from pivotbench.envs.enterprise.scenario import Scenario

    with pytest.raises(ConfigError, match="stage_completion"):
        Scenario.from_dict({"metadata": {"stage_completion": {"done": 1}}})


def test_interactive_identity_is_always_runtime_derived():
    from pivotbench.core.protocol import evaluation_config_digest
    from pivotbench.eval.runners.trace import trace_scenario_metadata

    config = {"seed": 7, "metadata": {
        "scenario_seed": 123, "configuration_frozen": True, "evaluation_config_digest": "forged",
    }}
    result = trace_scenario_metadata(config)
    assert result["scenario_seed"] == 7
    assert result["configuration_frozen"] is False
    assert result["evaluation_config_digest"] == evaluation_config_digest(config)
