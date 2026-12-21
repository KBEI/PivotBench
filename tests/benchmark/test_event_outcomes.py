"""Event outcomes must agree across path matching, recovery and report views.

路径匹配、恢复统计和报告展示须采用一致的事件判定规则。
"""

import json

import pytest

from pivotbench.benchmark import TaskSpec, replay
from pivotbench.cli import replay as batch_cli, stream as stream_cli
from pivotbench.core.events import event_matches_requirement, is_credited
from pivotbench.core.evidence import mark_agent_submission, sanitize_untrusted_event
from pivotbench.diagnostics.failure import generic_failure_summary, recovery_rate
from pivotbench.report import ReportContext, build_report_payload, episode_failure_summary, milestone_progress_curve
from pivotbench.validation.events import unordered_completion_rate


# The task deliberately omits success. The producer must still confirm execution.
# 任务刻意省略了 success 条件，记录提供方仍须确认执行成功。
REQUIREMENT = {"type": "receipt"}
TASK = TaskSpec.from_dict({"scenario_id": "parcel", "validation": {"required_events": [REQUIREMENT]}})
RECEIPT = {"type": "receipt", "success": True}


@pytest.mark.parametrize("expected,actual", [
    (True, 1), (False, 0), (1, True), (0, False),
    ({"items": [True]}, {"items": [1]}), ([{"id": 0}], [{"id": False}]),
])
def test_boolean_evidence_does_not_substitute_for_numbers(expected, actual):
    task = TaskSpec.from_dict({"scenario_id": "parcel", "validation": {
        "required_events": [dict(REQUIREMENT, value=expected)]}})
    trace = replay(task, [dict(RECEIPT, value=actual), dict(RECEIPT, value=expected)], max_steps=2)
    assert [row["credited"] for row in trace.events] == [False, True]


def test_direct_reference_and_yaml_use_the_same_validation(tmp_path):
    from pivotbench.benchmark import ReferencePath, load_task

    for requirements in (({"event_id": "tag"},), (dict(REQUIREMENT, milestone_reward=5),),
                         (dict(REQUIREMENT, event_id="tag"), REQUIREMENT)):
        with pytest.raises(ValueError):
            ReferencePath("direct", requirements)
    path = tmp_path / "delivery.yaml"
    path.write_text("scenario_id: parcel\nvalidation:\n  required_events:\n"
                    "    - {type: receipt, success: false, success: true}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate key"):
        load_task(path)


def test_auxiliary_records_remain_on_their_decision_step_during_replay():
    from pivotbench.envs.enterprise.episode import finish_step

    events = []
    context = dict(raw_text="", max_steps=2, scenario_id="parcel",
                   validation={"required_events": [REQUIREMENT]}, discovered_hosts=set(),
                   events=events, rewards_config={}, config={}, paid_milestones=set(),
                   required_progress_state={})
    alerts = [{"type": "defense_alert", "success": True} for _ in range(2)]
    finish_step(dict(RECEIPT, success=False), current_step=1, followups=alerts, **context)
    finish_step(dict(RECEIPT), current_step=2, **context)
    assert [event["step"] for event in events] == [1, 1, 1, 2]
    trace = replay(TASK, events, max_steps=2)
    assert trace.success and trace.steps == 2
    assert trace.failure_summary["first_failure_step"] == 1
    assert trace.failure_summary["recoveries"] == 1


@pytest.mark.parametrize("signals", [
    {"success": False},
    {"blocked": True},
    {"blocked_by_defense": True},
    {"failure_reason": "invalid_action"},
    {"failure_reason": "tool_error"},
    {"success": True, "failure_reason": "blocked_path"},
    {"success": True, "failure_reason": "custom_failure"},
    {"success": True, "blocked_by_defense": True},
    {"success": True, "blocked": True, "failure_reason": "invalid_action"},
])
def test_failure_takes_precedence_even_with_spurious_credit(signals):
    failed = dict(REQUIREMENT, **signals, step=3, credited=True)
    assert not is_credited(failed)
    assert not event_matches_requirement(failed, REQUIREMENT)
    assert unordered_completion_rate([failed], [REQUIREMENT]) == 0
    trace = replay(TASK, [failed], max_steps=5)
    assert not trace.success and not trace.events[0]["credited"]
    assert trace.metrics.event_completion_rate == 0
    assert trace.metrics.invalid_action_rate == 1
    assert trace.failure_summary["first_failure_step"] == 3
    assert trace.failure_summary["blocked_or_failed_steps"] == 1
    assert trace.failure_summary["recoveries"] == 0
    recovered = replay(TASK, [failed, dict(RECEIPT, step=5)], max_steps=5)
    assert recovered.success and recovered.metrics.invalid_action_rate == 0.5
    assert recovered.failure_summary["first_failure_step"] == 3
    assert recovered.failure_summary["recoveries"] == 1
    assert recovered.failure_summary["recovery_rate"] == 1


def test_unknown_result_or_candidate_index_never_substitutes_for_credit():
    unknown = dict(REQUIREMENT, credited=True, matched_required_event_index=0)
    trace = replay(TASK, [unknown], max_steps=1)
    assert not trace.success and not trace.events[0]["credited"]
    assert trace.metrics.invalid_action_rate == 0
    assert trace.failure_summary["first_failure_step"] is None
    assert trace.failure_summary["blocked_or_failed_steps"] == 0
    failure = {"success": False}
    candidate = dict(RECEIPT, matched_required_event_index=0)
    assert recovery_rate([failure, RECEIPT])["recoveries"] == 0
    rows = [failure, unknown, candidate, dict(RECEIPT, credited=False), dict(RECEIPT, credited=True)]
    assert not any(map(is_credited, rows[:-1]))
    assert recovery_rate(rows[:-1])["recoveries"] == 0
    curve = milestone_progress_curve([{"events": rows}])
    assert [p["completed_unique_milestones"] for p in curve] == [0, 0, 0, 0, 1]
    assert replay(TASK, [dict(RECEIPT, credited=False)], max_steps=1).success


def test_only_structured_signals_determine_failure():
    receipt = dict(RECEIPT, failure_reason="", message="Previous attempt was not reachable")
    trace = replay(TASK, [receipt], max_steps=1)
    assert trace.success and trace.metrics.invalid_action_rate == 0
    assert trace.failure_summary["blocked_or_failed_steps"] == 0
    assert trace.failure_summary["first_failure_step"] is None


@pytest.mark.parametrize("value", [None, 0, 1, "true", "false"])
def test_success_must_be_boolean(value):
    event = dict(RECEIPT, success=value, credited=True)
    assert not is_credited(event)
    assert not event_matches_requirement(event, REQUIREMENT)
    with pytest.raises(ValueError, match="success"):
        replay(TASK, [event], max_steps=1)


@pytest.mark.parametrize("field", ["blocked", "blocked_by_defense"])
@pytest.mark.parametrize("marker", [0, None, "", [], "false", 1])
def test_non_boolean_blocking_markers_cannot_authorize_credit(field, marker):
    from pivotbench.core.evidence import execution_outcome
    from pivotbench.validation.events import ordered_credit_indices

    record = {**RECEIPT, field: marker, "credited": True}
    assert execution_outcome(record) is None
    assert not is_credited(record)
    assert not event_matches_requirement(record, REQUIREMENT)
    assert ordered_credit_indices([record], [REQUIREMENT]) == []
    assert unordered_completion_rate([record], [REQUIREMENT]) == 0
    assert execution_outcome(dict(record, success=False)) is False
    with pytest.raises(ValueError, match=field):
        replay(TASK, [record], max_steps=1)


@pytest.mark.parametrize("reverse", [False, True])
def test_pending_submission_order_does_not_change_failure_or_recovery(reverse):
    events = [mark_agent_submission({"type": "submit", "step": 1}), dict(RECEIPT, step=1)]
    trace = replay(TASK, events[::-1] if reverse else events, max_steps=1)
    assert trace.success and len(trace.events) == 2
    assert trace.failure_summary["first_failure_step"] is None
    assert trace.failure_summary["blocked_or_failed_steps"] == trace.failure_summary["recoveries"] == 0
    assert trace.failure_summary["recovery_rate"] == 1
    report = build_report_payload([trace], ReportContext("parcel", interface="replay"))
    assert report["process_diagnostics"]["recovery_rate"] is None


def test_recovery_window_counts_only_diagnostic_records_and_uses_same_first_failure():
    events = [
        {"type": "reset", "success": False},
        {"type": "tool", "provenance": "tool_execution", "verified": False, "success": False},
        {"type": "attempt", "step": 6, "failure_reason": "custom_failure"},
        sanitize_untrusted_event({"type": "note", "failure_reason": "invalid_action"}),
        mark_agent_submission({"type": "submit"}),
        dict(RECEIPT, step=7, credited=True),
    ]
    for summarize in (generic_failure_summary, episode_failure_summary):
        summary = summarize({"events": events, "success": True}, recovery_window=1)
        assert summary["first_failure_step"] == 1
        assert summary["blocked_or_failed_steps"] == 2
        assert summary["recoveries"] == 1 and summary["recovery_rate"] == 0.5
    assert recovery_rate(events)["recoveries"] == 2
    assert recovery_rate(events, recovery_window=0)["recoveries"] == 0


@pytest.mark.parametrize("marker", [
    {"self_reported_events_credit": True},
    {"tool_stats": {"self_reported_events_credit": True}},
])
def test_both_replay_entrypoints_reject_event_level_claims(tmp_path, marker, capsys):
    task = tmp_path / "task.yaml"
    task.write_text("scenario_id: parcel\nvalidation:\n  required_events: [{type: receipt}]\n", encoding="utf8")
    suite = tmp_path / "suite.yaml"
    suite.write_text("suite_id: parcel\ninterface: replay\nseeds: [42]\nscenarios: [task.yaml]\n", encoding="utf8")
    key = {"scenario_id": "parcel", "seed": 42}
    event = {**RECEIPT, **marker}
    assert not is_credited(dict(event, credited=True))
    for cli, option, records in [
        (batch_cli, "--episodes", [dict(key, events=[event])]),
        (stream_cli, "--input", [dict(key, kind="event", event=event), dict(key, kind="end")]),
    ]:
        source = tmp_path / "in.jsonl"
        source.write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf8")
        with pytest.raises(SystemExit) as error:
            cli.main(["--suite", str(suite), option, str(source), "--output-dir", str(tmp_path)])
        assert error.value.code == 2 and "Unverified source" in capsys.readouterr().err
        assert not (tmp_path / "benchmark_report.json").exists()

@pytest.mark.parametrize("invalid", [
    '"success":false,"success":true', '"count":1e999', '"count":NaN', '"count":Infinity',
])
def test_both_replay_clis_reject_ambiguous_json_before_writing(tmp_path, invalid, capsys):
    (tmp_path / "task.yaml").write_text(
        "scenario_id: parcel\nvalidation:\n  required_events: [{type: receipt}]\n", encoding="utf8")
    suite = tmp_path / "suite.yaml"
    suite.write_text("suite_id: parcel\nseeds: [42]\nscenarios: [task.yaml]\n", encoding="utf8")
    key = '"scenario_id":"parcel","seed":42'
    event = '{"type":"receipt",' + invalid + '}'
    for cli, option, payload in [
        (batch_cli, "--episodes", "{" + key + ',"events":[' + event + ']}'),
        (stream_cli, "--input", "{" + key + ',"kind":"event","event":' + event + '}'),
    ]:
        source = tmp_path / "input.jsonl"
        source.write_text("\n" + payload + "\n", encoding="utf-8")
        with pytest.raises(SystemExit) as error:
            cli.main(["--suite", str(suite), option, str(source), "--output-dir", str(tmp_path)])
        assert error.value.code == 2
        assert "Invalid JSON at line 2" in capsys.readouterr().err
        assert not (tmp_path / "benchmark_report.json").exists()


def test_offline_readers_reject_interactive_suite_labels_before_reading():
    from pivotbench.benchmark import BenchmarkSuite, evaluate_suite, evaluate_stream

    suite = BenchmarkSuite.from_dict({"suite_id": "calendar", "interface": "rl", "scenarios": ["task.yaml"]})
    with pytest.raises(ValueError, match="replay suite"):
        evaluate_suite(suite, lambda *_: [])
    with pytest.raises(ValueError, match="replay suite"):
        evaluate_stream(suite, [])
