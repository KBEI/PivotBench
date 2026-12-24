"""Cross-path checks on letter reports before export and after field filtering.

用字母回合验证导出和筛选后汇总的跨路径一致性。
"""

import json
from copy import deepcopy
from dataclasses import replace

import pytest

from pivotbench.benchmark import TaskSpec, replay
from pivotbench.report import ReportContext, build_report_payload
from pivotbench.report.groups import build_degradation_summary, build_grouped_metrics


def _trace(letters, *, order="ordered", allow=False, paths=("AB", "CD")):
    task = TaskSpec.from_dict({"scenario_id": "letters", "validation": {
        "reference_paths": [[{"type": letter} for letter in path] for path in paths],
    }})
    events = [{"type": c, "success": True, "verified": True} for c in letters]
    return replay(task, events, max_steps=4, event_order=order, allow_goal_only_success=allow)


def _row(trace, profile):
    report = build_report_payload([trace], ReportContext("letters", scoring_profile=profile))
    return json.loads(json.dumps(report["episodes"][0]))


def _stats(row):
    return build_grouped_metrics([row])["by_family"]["letters"]


def _reject(row, field, trace=None):
    original = deepcopy(row)
    for summary in (build_grouped_metrics, build_degradation_summary):
        with pytest.raises(ValueError, match=field):
            summary([row])
    assert row == original
    if trace is not None:
        with pytest.raises(ValueError, match=field):
            trace.to_dict()
        with pytest.raises(ValueError, match=field):
            _row(trace, {"success": True})


@pytest.mark.parametrize("order", ["ordered", "unordered"])
@pytest.mark.parametrize("profile", [{}, {"success": True}])
def test_an_unselected_complete_path_cannot_be_merged_into_a_failure(order, profile):
    trace = _trace("AC", order=order)
    row = _row(trace, profile)
    complete = _trace("ACD", order=order).metadata["path_progress"]["path_1"]
    for source in (trace.metadata, row, row["metadata"]):
        source["path_progress"]["path_1"] = deepcopy(complete)
    _reject(row, "selected_path_id", trace)


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_lower_fraction_loses_even_when_credit_counts_match(order):
    trace = _trace("AC", order=order, paths=("AB", "CDEF"))
    row = _row(trace, {"success": True})
    assert _stats(row)["event_completion_rate"] == 0.5
    for source in (trace.metadata, row, row["metadata"]):
        source["selected_path_id"] = "path_1"
    metrics = replace(trace.metrics, required_milestones=4, event_completion_rate=0.25)
    _reject(row, "selected_path_id", replace(trace, metrics=metrics))


@pytest.mark.parametrize("first,other", [
    ({"completed": 0}, {"completed": 1}),
    ({"completed": 0, "required": 2}, {"completed": 1, "required": 2}),
    ({"completed": 10**10, "required": 2 * 10**10}, {"completed": 10**10 + 1, "required": 2 * 10**10}),
    ({"event_completion_rate": 0.25}, {"event_completion_rate": 0.5}),
    ({"success": False}, {"success": True}),
])
def test_only_a_strictly_better_path_disproves_selection(first, other):
    paths = {"earlier": other, "later": first}
    row = {"scenario_id": "letters", "selected_path_id": "later", "path_progress": paths}
    _reject(row, "selected_path_id")
    paths["earlier"] = deepcopy(first)
    _stats(row)
    paths["earlier"] = {}
    _stats(row)


@pytest.mark.parametrize("outcome", [{"path_completed": False}, {"success": False},
                                      {"allow_goal_only_success": True, "success_reason": "goal_only"}])
def test_missing_selection_does_not_hide_a_known_complete_path(outcome):
    row = {"scenario_id": "letters", "path_progress": {"q": {"required": 2, "completed": 2}}, **outcome}
    _reject(row, "completed path")


@pytest.mark.parametrize("profile", [{}, {"success": True}])
@pytest.mark.parametrize("allow", [False, True])
def test_goal_position_on_a_different_path_checks_both_outcomes(profile, allow):
    trace = _trace("D", allow=allow)
    row = _row(trace, profile)
    assert row["selected_path_id"] == "path_0"
    assert row["path_progress"]["path_1"]["goal_position"] == 0
    assert _stats(row)["success_rate"] == int(allow)
    for source in (trace.metadata, row, row["metadata"], row["metrics"]):
        source.update(goal_achieved=False, success_reason=None)
        if "success" in source:
            source["success"] = False
    metrics = replace(trace.metrics, goal_achieved=False, success_reason=None, success=False)
    _reject(row, "goal_position", replace(trace, metrics=metrics, success=False))
    for source in (row, row["metadata"], row["metrics"]):
        del source["goal_achieved"]
    if allow:
        _reject(row, "goal_position")
    else:
        assert _stats(row)["success_rate"] == 0


@pytest.mark.parametrize("position", [True, -1, 0.0, 1])
def test_goal_positions_must_fit_known_measurements(position):
    trace = _trace("D", allow=True)
    row = _row(trace, {})
    row["measured_event_count"] = 1
    for source in (trace.metadata, row, row["metadata"]):
        source["path_progress"]["path_1"]["goal_position"] = position
    _reject(row, "goal_position", trace)


@pytest.mark.parametrize("events", [None, [], [{"type": "A"}]])
def test_compact_logs_without_a_known_measurement_preserve_positive_goal_evidence(events):
    row = _row(_trace("AAD", allow=True), {"success": True})
    if events is None:
        del row["events"]
    else:
        row["events"] = events
    assert _stats(row)["goal_only_success_rate"] == 1
    for source in (row, row["metadata"]):
        del source["path_progress"]["path_1"]["goal_position"]
    assert _stats(row)["goal_only_success_rate"] == 1


@pytest.mark.parametrize("source", ["episode", "metadata"])
def test_selected_path_can_recover_its_size_from_the_surviving_ids(source):
    paths = {"one": {"completed": 1}, "two": {"required": 3, "completed": 1}}
    row = {"scenario_id": "letters", "selected_path_id": "one", "path_progress": paths, "metadata": {}}
    (row if source == "episode" else row["metadata"])["required_event_ids"] = ["A", "B"]
    stats = _stats(row)
    assert stats["event_completion_rate"] == 0.5
    assert stats["path_completion_rate"] == stats["success_rate"] == 0
    assert paths["one"] == {"completed": 1}
    paths["two"]["completed"] = 2
    _reject(row, "selected_path_id")
