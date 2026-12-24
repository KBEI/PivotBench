"""Cross-check letter traces before export and after report filtering.

使用离线字母记录核对导出前和筛选报告后的结果。
"""

import json
from dataclasses import replace

import pytest

from pivotbench.benchmark import TaskSpec, replay
from pivotbench.core.trace import assemble_trace
from pivotbench.report import ReportContext, build_report_payload, write_jsonl_report
from pivotbench.report.groups import build_degradation_summary, build_grouped_metrics
from pivotbench.report.progress import event_completion_rows


def _trace(letters, *, paths=("AB",), **policy):
    task = TaskSpec.from_dict({"scenario_id": "A", "validation": {
        "reference_paths": [[{"type": c} for c in path] for path in paths],
    }})
    events = [{"type": c, "success": True, "verified": True} for c in letters]
    return replay(task, events, max_steps=2, **policy)


def _without_reference(success):
    return assemble_trace(scenario_id="A", seed=7, steps=1, max_steps=1, match=None, metadata={},
                          events=[{"type": "A", "success": success}], fallback_success=success,
                          summarize=lambda _: {})


def _row(trace, profile):
    report = build_report_payload([trace], ReportContext("A", scoring_profile=profile))
    return json.loads(json.dumps(report["episodes"][0]))


def _group(row):
    return build_grouped_metrics([row])["by_family"]["A"]


def _reject_row(row, field):
    for summary in (build_grouped_metrics, build_degradation_summary):
        with pytest.raises(ValueError, match=field):
            summary([row])


@pytest.mark.parametrize("profile", [{}, {"success": True}, {"milestones": True}, {"success": False}])
@pytest.mark.parametrize("reason", ["absent", "null"])
@pytest.mark.parametrize("keep_complete", [True, False])
def test_goal_only_outcomes_use_the_same_evidence_after_filtering(profile, reason, keep_complete):
    row = _row(_trace("B", allow_goal_only_success=True), profile)
    sources = (row, row["metadata"], row["metrics"])
    for source in sources:
        if reason == "null" and "success_reason" in source:
            source["success_reason"] = None
        else:
            source.pop("success_reason", None)
        if not keep_complete:
            source.pop("path_completed", None)
    group = _group(row)
    assert group["goal_only_success_rate"] == group["success_rate"] == 1
    assert group["path_completion_rate"] == group["event_completion_rate"] == 0
    for source in sources:
        if "goal_achieved" in source:
            source["goal_achieved"] = False
    _reject_row(row, "success_reason")
    for source in sources:
        source.pop("goal_achieved", None)
    assert _group(row)["goal_only_success_rate"] == 1
    assert all("goal_achieved" not in source for source in sources)
    for source in sources:
        source.pop("allow_goal_only_success", None)
    _reject_row(row, "allow_goal_only_success")


@pytest.mark.parametrize("profile", [{}, {"success": True}])
@pytest.mark.parametrize("letters,path_id,field,value", [
    ("A", "path_0", "success", True),
    ("AB", "path_0", "success", False),
    ("AB", "path_0", "success", 1),
    ("A", "path_1", "success", True),
    ("A", "path_1", "event_completion_rate", 0.5),
    ("A", "path_1", "required", 3),
    ("A", "path_1", "completed", -1),
])
def test_each_path_is_checked_independently_on_export_and_import(profile, letters, path_id, field, value):
    trace = _trace(letters, paths=("AB", "CD"))
    row = _row(trace, profile)
    for source in (row, row["metadata"], row["metrics"]):
        source.pop("path_completed", None)
        source.pop("success_reason", None)
        if "path_progress" in source:
            source["path_progress"][path_id][field] = value
    _reject_row(row, field)
    trace.metadata["path_progress"][path_id][field] = value
    with pytest.raises(ValueError, match=field):
        trace.to_dict()
    with pytest.raises(ValueError, match=field):
        build_report_payload([trace], ReportContext("A", scoring_profile=profile))


def test_unknown_indices_and_verification_are_not_invented_from_counts():
    path = {"completed": 1, "required_event_ids": ["A", "B"]}
    row = {"scenario_id": "A", "metadata": {"path_progress": {"A": path}, "selected_path_id": "A",
           "event_order": "unordered", "allow_goal_only_success": True, "success_reason": None}}
    group = _group(row)
    assert group["event_completion_rate"] == 0.5
    assert group["success_rate"] is group["goal_only_success_rate"] is None
    assert "credited_indices" not in path and "goal_achieved" not in row["metadata"]
    row["path_completed"] = True
    _reject_row(row, "path_completed")


@pytest.mark.parametrize("progress", [
    {"event_completion_rate": 1.0, "success": False},
    {"event_completion_rate": 0.5, "success": True},
    {"required": 0, "success": True},
])
def test_partial_path_declarations_must_be_consistent_without_metrics(progress):
    row = {"scenario_id": "A", "selected_path_id": "A", "path_progress": {"A": progress}}
    _reject_row(row, "success|required")


@pytest.mark.parametrize("letters", ["AB", "B"])
def test_missing_reason_does_not_hide_failure_with_a_successful_path_or_allowed_goal(letters):
    row = _row(_trace(letters, allow_goal_only_success=True), {"success": False})
    row["success"] = False
    for source in (row, row["metadata"]):
        del source["success_reason"]
    _reject_row(row, "success")


@pytest.mark.parametrize("count", [0, 1, 3, True])
def test_explicit_path_measurement_must_cover_exactly_the_budget(tmp_path, count):
    trace = _trace("ADC")
    trace.events[1]["mapping_status"] = "unmappable"
    row = _row(trace, {"success": True})
    assert "measured_event_count" not in row
    assert _group(row)["unmappable_action_rate"] == 0.5
    for event in row["events"]:
        event.pop("step", None)
    row["measured_event_count"] = 2
    assert _group(row)["unmappable_action_rate"] == 0.5
    row["measured_event_count"] = count
    with pytest.raises(ValueError, match="measured_event_count"):
        _group(row)
    changed = replace(trace, measured_event_count=count)
    with pytest.raises(ValueError, match="measured_event_count"):
        changed.to_dict()
    with pytest.raises(ValueError, match="measured_event_count"):
        build_report_payload([changed], ReportContext("A"))
    with pytest.raises(ValueError, match="measured_event_count"):
        write_jsonl_report(tmp_path / "A.jsonl", [changed])


@pytest.mark.parametrize("policy", [{"event_order": "unordered"}, {"allow_goal_only_success": True}])
def test_extended_policies_cannot_claim_the_legacy_package(policy):
    legacy = ReportContext("A", package_version="1.0.0")
    default, extended = _trace("A"), _trace("B", **policy)
    assert build_report_payload([default], legacy)["report_schema_version"] == "1.0.0"
    assert build_report_payload([extended], ReportContext("A"))["report_schema_version"] == "1.0.1"
    with pytest.raises(ValueError, match="package_version"):
        build_report_payload([default, extended], legacy)


def test_full_pathless_report_keeps_legacy_top_level_fields():
    row = _row(_without_reference(True), {})
    assert not {"path_completed", "goal_achieved", "success_reason"}.intersection(row)
    assert row["metrics"]["required_milestones"] == 0
    assert _group(row)["goal_only_success_rate"] == _group(row)["path_completion_rate"] == 0


@pytest.mark.parametrize("profile", [{"success": True}, {"outcomes": True}, {"success": False}])
@pytest.mark.parametrize("success", [True, False])
def test_filtered_no_reference_report_retains_known_outcomes(profile, success):
    row = _row(_without_reference(success), profile)
    assert "required_milestones" not in row["metrics"]
    assert row["path_completed"] is False
    group = _group(row)
    assert group["success_rate"] == success
    assert group["path_completion_rate"] == group["goal_only_success_rate"] == 0
    assert group["event_completion_rate"] is None
    unknown = _group({"scenario_id": "A", "success": True})
    assert unknown["path_completion_rate"] is unknown["goal_only_success_rate"] is None


@pytest.mark.parametrize("field,value", [("milestones_completed", 1), ("path_completed", True)])
def test_zero_requirements_cannot_establish_credits_or_completion(field, value):
    row = {"scenario_id": "A", "metrics": {"required_milestones": 0, field: value}}
    _reject_row(row, field)
    trace = _without_reference(True)
    invalid = replace(trace, metrics=replace(trace.metrics, **{field: value}))
    with pytest.raises(ValueError, match=field):
        invalid.to_dict()


@pytest.mark.parametrize("field", ["required_event_ids", "required_event_stages"])
def test_selected_path_inherits_omitted_labels_from_episode_only(field):
    task = TaskSpec.from_dict({"scenario_id": "A", "validation": {
        "required_events": [{"type": c, "event_id": c, "semantic_stage": c} for c in "AB"],
    }})
    trace = replay(task, [{"type": "A", "success": True}], max_steps=2)
    original = event_completion_rows([trace.to_dict()])
    path = trace.metadata["path_progress"]["default"]
    del path[field]
    report = build_report_payload([trace], ReportContext("A", scoring_profile={"success": True}))
    assert report["event_completion"] == event_completion_rows(report["episodes"]) == original
    assert field not in path
    del trace.metadata[field]
    if field == "required_event_ids":
        with pytest.raises(ValueError, match=field):
            build_report_payload([trace], ReportContext("A"))
    else:
        rows = build_report_payload([trace], ReportContext("A"))["event_completion"]
        assert rows == [dict(row, semantic_stage=None) for row in original]
