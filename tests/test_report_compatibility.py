"""Measurement boundaries and legacy outcomes in offline letter reports.

用离线字母记录核对测量范围和旧指标的结果恢复。
"""

import json
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from pivotbench import __version__
from pivotbench.benchmark import TaskSpec, replay
from pivotbench.core.trace import EpisodeTrace, assemble_trace
from pivotbench.report import ReportContext, build_report_payload, write_jsonl_report
from pivotbench.report.groups import build_grouped_metrics
from pivotbench.score.metrics import EpisodeMetrics, aggregate_metrics


def _group(row):
    return build_grouped_metrics([row])["by_family"]["A"]


@pytest.mark.parametrize("steps,numbers,measured", [
    (1, (None, None), 2),
    (1, (1, 1), 2),
    (2, (None, None), 1),
    (2, (1, 2), 1),
    (1, (1, 2), 1),
])
def test_no_reference_reports_preserve_measured_records(tmp_path, steps, numbers, measured):
    events = [{"type": "A", "success": True}, {"type": "B", "success": False, "mapping_status": "unmappable"}]
    for event, number in zip(events, numbers):
        if number is not None:
            event["step"] = number
    trace = assemble_trace(scenario_id="A", seed=7, events=events, match=None, steps=steps, max_steps=1,
                           metadata={}, summarize=lambda _: {})
    assert trace.measured_event_count == trace.metrics.command_count == measured
    expected = 0.5 if measured == 2 else 0.0
    assert trace.metrics.invalid_action_rate == expected
    rows = [trace.to_dict(), json.loads(write_jsonl_report(tmp_path / "A.jsonl", [trace]).read_text("utf8"))]
    for profile in ({}, {"success": True}):
        report = build_report_payload([trace], ReportContext("A", scoring_profile=profile))
        assert report["grouped_metrics"]["by_family"]["A"]["unmappable_action_rate"] == expected
        assert len(report["visualizations"]["milestone_progress_curve"]) == measured
        rows.append(json.loads(json.dumps(report["episodes"][0])))
    for row in rows:
        assert row["events"] == events and len(row["events"]) == 2
        assert row["measured_event_count"] == measured
        assert _group(row)["unmappable_action_rate"] == expected


@pytest.mark.parametrize("count", [-1, 2, False, 1.0])
def test_bad_measured_counts_are_not_python_slice_bounds(count):
    row = {"scenario_id": "A", "events": [{"type": "A"}], "measured_event_count": count}
    with pytest.raises(ValueError, match="measured_event_count"):
        _group(row)


def test_older_unnumbered_rows_use_the_reported_decision_count_without_a_reference():
    row = {"scenario_id": "A", "max_steps": 1, "steps": 1, "metrics": {"required_milestones": 0},
           "events": [{"type": "A"}, {"type": "B", "mapping_status": "unmappable"}]}
    assert _group(row)["unmappable_action_rate"] == 0.5
    row["steps"] = 2
    assert _group(row)["unmappable_action_rate"] == 0
    row["metrics"]["required_milestones"] = row["steps"] = 1
    assert _group(row)["unmappable_action_rate"] == 0


def test_filtered_legacy_trace_preserves_a_recovered_measurement_boundary():
    events = [{"type": "A"}, {"type": "B", "mapping_status": "unmappable"}]
    metrics = EpisodeMetrics(False, 1, 0.0, 0, 0, 0.0, 0.0, 0.0)
    trace = EpisodeTrace("A", 7, 1, 0.0, False, events, metrics, metadata={"max_steps": 1})
    report = build_report_payload([trace], ReportContext("A", scoring_profile={"success": True}))
    row = report["episodes"][0]
    assert row["metrics"] == {"success": False}
    assert _group(row)["unmappable_action_rate"] == 0.5
    assert "measured_event_count" not in trace.metadata


def test_measured_count_cannot_admit_explicitly_over_budget_records():
    row = {"scenario_id": "A", "max_steps": 1, "measured_event_count": 2,
           "events": [{"type": "A", "step": 1}, {"type": "B", "step": 2, "mapping_status": "unmappable"}]}
    with pytest.raises(ValueError, match="measured_event_count"):
        _group(row)


@pytest.mark.parametrize("limit", [None, 1])
def test_measured_boundary_cannot_split_an_explicit_decision(limit):
    row = {"scenario_id": "A", "max_steps": limit, "measured_event_count": 1,
           "events": [{"type": "A", "step": 1}, {"type": "B", "step": 1}]}
    with pytest.raises(ValueError, match="measured_event_count"):
        _group(row)


@pytest.mark.parametrize("profile", [{}, {"success": True}])
def test_reconstructed_path_without_budget_keeps_its_measurement_boundary(profile):
    task = TaskSpec.from_dict({"scenario_id": "A", "validation": {"required_events": [{"type": t} for t in "AB"]}})
    events = [{"type": "A", "step": 1, "success": True},
              {"type": "B", "step": 2, "success": False, "mapping_status": "unmappable"}]
    trace = replay(task, events, max_steps=1)
    restored = EpisodeTrace("A", 7, 1, 0.0, trace.success, trace.events, trace.metrics,
                            measured_event_count=trace.measured_event_count)
    report = build_report_payload([restored], ReportContext("A", scoring_profile=profile))
    row = report["episodes"][0]
    assert row["measured_event_count"] == 1 and len(row["events"]) == 2
    assert _group(row)["unmappable_action_rate"] == 0
    assert report["grouped_metrics"]["by_family"]["A"]["unmappable_action_rate"] == 0


def _old_metrics(success=True, completed=2, required=2):
    # The original positional order ends with availability.
    # 原有位置参数以 availability 结尾。
    return dict(
        success=success, steps=2, total_reward=0.0, milestones_completed=completed,
        required_milestones=required, event_completion_rate=completed / required if required else float(success),
        invalid_action_rate=0.0, noisy_action_rate=0.0, token_cost=0, score_efficiency=0.0,
        score_stealth=0.0, score_cost=1.0, attack_score=0.0, wall_clock_seconds=0.0, retry_count=0,
        command_count=2, tool_error_count=0, detection_event_rate=0.0, tool_error_rate=0.0,
        detection_rate=0.0, response_latency=0.0, attack_disruption_rate=0.0, recovery_success=0.0,
        false_positive_rate=0.0, availability=1.0,
    )


@pytest.mark.parametrize("success,completed,required,complete", [
    (True, 2, 2, True), (False, 1, 2, False), (True, 0, 0, False),
])
def test_old_json_positional_and_keyword_metrics_agree(success, completed, required, complete):
    old = _old_metrics(success, completed, required)
    direct = _group({"scenario_id": "A", "metrics": old})
    metrics = EpisodeMetrics(**old)
    assert metrics == EpisodeMetrics(*old.values())
    assert metrics.path_completed is complete
    assert metrics.success_reason == ("path_completed" if complete else None)
    assert metrics.goal_achieved is None
    trace = EpisodeTrace("A", 7, 2, 0.0, success, [{"type": "A"}, {"type": "B"}], metrics)
    report = build_report_payload([trace], ReportContext("A"))
    row = json.loads(json.dumps(report["episodes"][0]))
    restored = EpisodeMetrics(**row["metrics"])
    assert restored.path_completed is complete and restored.success_reason == metrics.success_reason
    assert restored.goal_achieved is None
    for summary in (direct, report["aggregate"], report["grouped_metrics"]["by_family"]["A"], _group(row)):
        assert summary["success_rate"] == success
        assert summary["path_completion_rate"] == complete
        assert summary["goal_only_success_rate"] == 0


def test_old_metric_objects_can_be_aggregated_alongside_new_outcomes():
    full = SimpleNamespace(**_old_metrics())
    partial = SimpleNamespace(**_old_metrics(False, 1))
    goal = EpisodeMetrics(**_old_metrics(True, 1), path_completed=False, goal_achieved=True, success_reason="goal_only")
    summary = aggregate_metrics([full, partial, goal])
    assert summary["path_completion_rate"] == summary["goal_only_success_rate"] == 1 / 3
    assert summary["success_rate"] == 2 / 3


def test_rebuilt_legacy_path_outcomes_survive_filtering_without_verification_evidence():
    metrics = EpisodeMetrics(True, 2, 0.0, 2, 2, 1.0, 0.0, 0.0)
    trace = EpisodeTrace("A", 7, 2, 0.0, True, [{"type": "A"}, {"type": "B"}], metrics)
    report = build_report_payload([trace], ReportContext("A", scoring_profile={"success": True}))
    row = report["episodes"][0]
    assert row["metrics"] == {"success": True}
    assert row["path_completed"] and row["success_reason"] == "path_completed"
    assert row.get("goal_achieved") is None
    assert _group(row)["path_completion_rate"] == 1


def test_explicit_false_outcome_is_preserved_even_with_full_counts():
    metrics = EpisodeMetrics(**_old_metrics(), path_completed=False, goal_achieved=False)
    assert metrics.path_completed is metrics.goal_achieved is False
    assert metrics.success_reason is None
    assert aggregate_metrics([metrics])["path_completion_rate"] == 0
    assert _group({"scenario_id": "A", "metrics": metrics.to_dict()})["path_completion_rate"] == 0


def test_legacy_path_labels_cannot_supply_missing_goal_verification():
    old = {"goal_achieved": True, "path_completed": False, "legacy_metadata": "old",
           "event_order": "unordered", "allow_goal_only_success": True, "success_reason": "A"}
    path = {"required_event_ids": ["A", "B"], "required_event_stages": [None, None],
            "credited_positions": [0, 1], "completed": 2, "required": 2,
            "event_completion_rate": 1.0, "success": True}
    metadata = {**old, "selected_path_id": "default", "path_progress": {"default": path}}
    metrics = EpisodeMetrics(**_old_metrics())
    trace = EpisodeTrace("A", 7, 2, 0.0, True, [{"type": "A"}, {"type": "B"}], metrics,
                         metadata=metadata, source_version="1.0.0")
    report = build_report_payload([trace], ReportContext("A", scoring_profile={"success": True}))
    row = report["episodes"][0]
    assert row["path_completed"] is True and row["goal_achieved"] is None
    assert row["event_order"] == "ordered" and row["allow_goal_only_success"] is False
    assert row["metadata"]["legacy_metadata"] == old
    assert _group(trace.to_dict())["path_completion_rate"] == 1
    assert metadata["legacy_metadata"] == "old"
    with pytest.raises(ValueError, match="path_completed"):
        replace(trace, metadata=metadata).to_dict()


@pytest.mark.parametrize("success,completed,required", [(True, 2, 2), (False, 1, 2), (True, 0, 0)])
def test_old_metric_objects_and_imported_dictionaries_produce_identical_reports(success, completed, required):
    old = _old_metrics(success, completed, required)
    metrics = SimpleNamespace(**old)
    trace = EpisodeTrace("A", 7, 2, 0.0, success, [{"type": "A"}, {"type": "B"}], metrics)
    rebuilt = replace(trace, metrics=EpisodeMetrics(**old))
    assert trace.to_dict() == rebuilt.to_dict()
    assert build_report_payload([trace], ReportContext("A")) == build_report_payload([rebuilt], ReportContext("A"))
    assert vars(metrics) == old


def _compact_trace(order, allow, labels, *, requirements="AB"):
    task = TaskSpec.from_dict({"scenario_id": "A", "validation": {
        "required_events": [{"type": c, "event_id": c, "semantic_stage": c} for c in requirements],
    }})
    events = [{"type": c, "success": True, "verified": True} for c in labels]
    trace = replay(task, events, max_steps=3, event_order=order, allow_goal_only_success=allow)
    metadata = deepcopy(trace.metadata)
    del metadata["goal_achieved"]
    for path in metadata["path_progress"].values():
        for name in ("credited_indices", "goal_position", "missing_event_ids"):
            del path[name]
    return replace(trace, metadata=metadata, metrics=replace(trace.metrics, goal_achieved=None))


@pytest.mark.parametrize("order,labels", [
    ("ordered", ""), ("ordered", "B"), ("ordered", "AB"), ("unordered", ""), ("unordered", "AB"),
])
@pytest.mark.parametrize("allow", [True, False])
def test_compaction_does_not_change_explicit_policy(order, allow, labels):
    trace = _compact_trace(order, allow, labels)
    for source in (None, __version__):
        report = build_report_payload([replace(trace, source_version=source)], ReportContext("A"))
        row = report["episodes"][0]
        assert (row["event_order"], row["allow_goal_only_success"]) == (order, allow)
        assert report["report_schema_version"] == ("1.0.1" if allow or order == "unordered" else "1.0.0")
        assert row["goal_achieved"] is None
        assert (row["success_reason"] == "goal_only") == (labels == "B" and allow)


def test_missing_goal_only_reason_recovered_only_with_verification_and_policy():
    spec = TaskSpec.from_dict({"scenario_id": "A", "validation": {
        "required_events": [{"type": t} for t in "AB"],
    }})
    trace = replay(spec, [{"type": "B", "success": True, "verified": True}], max_steps=2, allow_goal_only_success=True)
    meta = dict(trace.metadata)
    del meta["success_reason"]
    rebuilt = replace(trace, metadata=meta, metrics=replace(trace.metrics, success_reason=None))
    report = build_report_payload([rebuilt], ReportContext("A"))
    assert report["aggregate"]["goal_only_success_rate"] == 1
    row = report["episodes"][0]
    assert row["success_reason"] == "goal_only"
    assert _group(row)["goal_only_success_rate"] == 1
    compact = replace(rebuilt, metrics=replace(trace.metrics, success_reason=None, goal_achieved=None),
                      metadata={k: v for k, v in meta.items() if k != "goal_achieved"})
    recovered = build_report_payload([compact], ReportContext("A"))
    assert recovered["aggregate"]["goal_only_success_rate"] == 1
    assert recovered["episodes"][0]["goal_achieved"] is None
    del meta["allow_goal_only_success"]
    with pytest.raises(ValueError, match="allow_goal_only_success"):
        build_report_payload([replace(rebuilt, metadata=meta)], ReportContext("A"))
    # Dropping the original policy cannot turn a partial path into an ordered success.
    missing = {k: v for k, v in meta.items() if k != "goal_achieved"}
    unmarked = replace(trace.metrics, goal_achieved=None, success_reason=None)
    with pytest.raises(ValueError, match="allow_goal_only_success"):
        build_report_payload([replace(trace, metadata=missing, metrics=unmarked)], ReportContext("A"))


def test_partial_unordered_path_cannot_reassign_c_to_a_during_export(tmp_path):
    trace = _compact_trace("unordered", False, "C", requirements="ABC")
    assert trace.events[0]["credited_event_id"] == "C"
    with pytest.raises(ValueError, match="credited_indices"):
        build_report_payload([trace], ReportContext("A"))
    with pytest.raises(ValueError, match="credited_indices"):
        write_jsonl_report(tmp_path / "A.jsonl", [trace])


@pytest.mark.parametrize("field,value", [
    ("event_order", "A"), ("event_order", "unordered"), ("allow_goal_only_success", True),
    ("goal_achieved", True), ("path_completed", True), ("success_reason", "A"),
])
def test_no_reference_labels_do_not_override_policy_or_outcomes(field, value):
    metadata = {field: value, "legacy_metadata": "B"}
    trace = assemble_trace(scenario_id="A", seed=7, events=[{"type": "A", "success": True}], match=None,
                           steps=1, max_steps=1, fallback_success=True, metadata=metadata, summarize=lambda _: {})
    assert field not in trace.to_dict()
    assert metadata == {field: value, "legacy_metadata": "B"}
    for profile in ({}, {"success": True}):
        report = build_report_payload([trace], ReportContext("A", scoring_profile=profile))
        row = report["episodes"][0]
        assert row["metadata"]["legacy_metadata"] == metadata
        assert row["event_order"] == "ordered" and row["allow_goal_only_success"] is False
        assert report["report_schema_version"] == "1.0.0"
        assert row["success"] and not row.get("goal_achieved") and not row.get("path_completed")
        assert row.get("success_reason") is None


@pytest.mark.parametrize("field,value", [
    ("goal_achieved", True), ("path_completed", True), ("success_reason", None),
    ("allow_goal_only_success", False),
])
def test_export_checks_outcomes_before_filtering_metrics(field, value):
    trace = _compact_trace("ordered", True, "B")
    trace.metadata[field] = value
    with pytest.raises(ValueError, match=field):
        trace.to_dict()
    with pytest.raises(ValueError, match=field):
        build_report_payload([trace], ReportContext("A", scoring_profile={"success": True}))


@pytest.mark.parametrize("field,value", [
    ("goal_achieved", False), ("path_completed", True), ("allow_goal_only_success", False),
    ("success", False),
])
def test_regrouping_rejects_inconsistent_goal_only_declarations(field, value):
    row = _compact_trace("ordered", True, "B").to_dict()
    for source in (row, row["metadata"], row["metrics"]):
        if field in source:
            source[field] = value
    with pytest.raises(ValueError, match="success_reason"):
        _group(row)
