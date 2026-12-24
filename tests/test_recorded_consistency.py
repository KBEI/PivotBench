"""Evaluate the same recorded evidence at every public reporting boundary.

对照报告导入、重新分组、逐事件统计与配对比较中的同一份证据。
"""

from copy import deepcopy
import json

import pytest

from pivotbench import __version__
from pivotbench.benchmark import EpisodeTrace, TaskSpec, replay
from pivotbench.report import ReportContext, build_report_payload
from pivotbench.report.groups import build_degradation_summary, build_grouped_metrics
from pivotbench.report.progress import common_event_delta, compare_suites, event_completion_rows


def _episode(letters="A", order="ordered", paths=("AB", "CD"), *, seed=0, stage_prefix=""):
    task = TaskSpec.from_dict({"scenario_id": "letters", "validation": {
        "comparison_path_id": "main",
        "reference_paths": [
            {"path_id": name, "required_events": [
                {"type": c, "event_id": c, "semantic_stage": stage_prefix + c} for c in path]}
            for name, path in zip(("main", "other"), paths)
        ],
    }})
    log = [{"type": c, "verified": True, "success": True} for c in letters]
    trace = replay(task, log, seed=seed, max_steps=4, event_order=order, allow_goal_only_success=True)
    report = build_report_payload([trace], ReportContext("letters"))
    return json.loads(json.dumps(report["episodes"][0]))


def _reject(row, match):
    original = deepcopy(row)
    for read in (
        lambda: EpisodeTrace.from_report_row(row, source_version=__version__),
        lambda: build_grouped_metrics([row]),
        lambda: build_degradation_summary([row]),
        lambda: event_completion_rows([row]),
        lambda: compare_suites([row], [row]),
        lambda: common_event_delta(row, row),
    ):
        with pytest.raises(ValueError, match=match):
            read()
    assert row == original


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_explicitly_absent_goal_disproves_success_but_omission_remains_unknown(order):
    row = _episode("D", order=order)
    for source in (row, row["metadata"]):
        source["path_progress"]["other"]["goal_position"] = None
    _reject(row, "goal_position")
    for source in (row, row["metadata"]):
        del source["path_progress"]["other"]["goal_position"]
    assert build_grouped_metrics([row])["by_family"]["letters"]["success_rate"] == 1


@pytest.mark.parametrize("sequence,position", [("D", 10), ("AAADD", 4)])
def test_native_path_budget_limits_goal_positions_without_explicit_count(sequence, position):
    row = _episode(sequence)
    assert "measured_event_count" not in row
    for source in (row, row["metadata"]):
        source["path_progress"]["other"]["goal_position"] = position
    _reject(row, "goal_position")


def test_gaps_in_recorded_steps_do_not_erase_the_budget_boundary_during_grouping():
    row = _episode("AD")
    row["events"][1]["step"] = 6
    row["steps"] = row["metrics"]["steps"] = row["max_steps"]
    row["metrics"] = {"success": True}
    original = deepcopy(row)
    with pytest.raises(ValueError, match="goal_position"):
        build_grouped_metrics([row])
    assert row == original


def test_compact_path_table_does_not_claim_a_complete_goal_history():
    row = _episode("D")
    assert row["selected_path_id"] == "main"
    compact = {"scenario_id": "letters", "selected_path_id": "main", "allow_goal_only_success": True,
               "path_progress": {"main": {"goal_position": None, "completed": 0, "required": 2}},
               "goal_achieved": True, "success": True}
    assert build_grouped_metrics([compact])["by_family"]["letters"]["goal_only_success_rate"] == 1
    for source in (row, row["metadata"]):
        source["comparison_path_id"] = None
        del source["path_progress"]["other"]
    assert build_grouped_metrics([row])["by_family"]["letters"]["goal_only_success_rate"] == 1


@pytest.mark.parametrize("updates", [
    {"success": False}, {"verified": False}, {"type": "reset"}, {"blocked": True},
    {"trusted": False}, {"scoring_eligible": False}, {"failure_reason": "failed"},
    {"provenance": "agent_self_report"}, {"verification_status": "pending"},
])
def test_goal_position_requires_admissible_evidence_on_every_path(updates):
    row = _episode("D")
    assert row["selected_path_id"] == "main"
    assert row["path_progress"]["other"]["goal_position"] == 0
    row["events"][0].update(updates)
    _reject(row, "goal_position")


@pytest.mark.parametrize("field", ["success", "verified"])
def test_goal_position_requires_explicit_verification_in_an_intact_log(field):
    row = _episode("D")
    del row["events"][0][field]
    _reject(row, "goal_position")


@pytest.mark.parametrize("field", ["success", "credited", "out_of_order_required_event"])
def test_annotated_credit_cannot_disappear_from_the_progress_curve(field):
    row = _episode("A")
    if field == "out_of_order_required_event":
        row["events"][0][field] = True
    else:
        del row["events"][0][field]
    _reject(row, "credited|ineligible evidence")


@pytest.mark.parametrize("keep", ["both", "positions", "annotations"])
def test_credited_positions_and_annotations_both_check_evidence(keep):
    row = _episode("A")
    event = row["events"][0]
    del event["verified"]
    # Bare successful evidence can advance an ordinary requirement.
    # 普通进度项允许仅标明成功的简式记录。
    assert EpisodeTrace.from_report_row(row, source_version=__version__).metrics.milestones_completed == 1
    if keep == "positions":
        for name in ("path_credits", "credited", "matched_required_event_index"):
            del event[name]
    if keep == "annotations":
        for source in (row, row["metadata"]):
            del source["path_progress"]["main"]["credited_positions"]
    event["success"] = False
    _reject(row, "ineligible evidence")


@pytest.mark.parametrize("order,letters", [("ordered", "A"), ("unordered", "B")])
@pytest.mark.parametrize("name,value", [
    ("stage_completion", {"A": 0.5, "B": 0.5}), ("stage_completion", {"A": True, "B": 0}),
    ("stage_completion", {"A": 1, "B": 404}), ("first_incomplete_stage", "done"),
])
def test_stage_summaries_must_agree_even_if_all_copies_are_altered(order, letters, name, value):
    row = _episode(letters, order=order)
    for source in (row, row["metadata"]):
        source[name] = source["path_progress"]["main"][name] = value
    _reject(row, name)


def test_stage_checks_use_each_paths_own_schema_and_only_available_evidence():
    row = _episode("A")
    for source in (row, row["metadata"]):
        source["path_progress"]["other"]["stage_completion"]["D"] = 1
    _reject(row, "stage_completion")
    row = _episode("A")
    for source in (row, row["metadata"]):
        source["first_incomplete_stage"] = "done"
    _reject(row, "first_incomplete_stage")
    compact = {"scenario_id": "letters", "success": False, "stage_completion": {"A": 0.5}}
    assert build_grouped_metrics([compact])["by_family"]["letters"]["success_rate"] == 0
    for rate in (float("nan"), float("inf"), -1, 404, True, "0"):
        compact["stage_completion"]["A"] = rate
        with pytest.raises(ValueError, match="stage_completion"):
            build_grouped_metrics([compact])


@pytest.mark.parametrize("field, value", [("steps", -1), ("total_reward", float("inf"))])
def test_top_level_measures_remain_validated_after_metric_filtering(field, value):
    row = _episode()
    del row["metrics"][field]
    row[field] = value
    with pytest.raises(ValueError, match=field):
        build_grouped_metrics([row])


def test_unknown_explicit_selection_cannot_silently_empty_the_event_table():
    row = _episode("AB")
    for source in (row, row["metadata"]):
        source["selected_path_id"] = "ghost"
    _reject(row, "selected_path_id")


def test_contradictory_path_counts_cannot_change_comparisons_or_event_tables():
    row = _episode()
    for source in (row, row["metadata"]):
        source["path_progress"]["main"].update(completed=2, credited_indices=[0, 1])
    _reject(row, "completed")


@pytest.mark.parametrize("retain", ["missing_event_ids", "path_credits", "matched_required_event_index"])
def test_unordered_credit_must_agree_with_each_surviving_source(retain):
    row = _episode("B", order="unordered")
    for source in (row, row["metadata"]):
        path = source["path_progress"]["main"]
        path["credited_indices"] = [0]
        if retain != "missing_event_ids":
            del path["missing_event_ids"]
    for key in ("path_credits", "matched_required_event_index", "credited_event_id"):
        if key != retain:
            del row["events"][0][key]
    _reject(row, "credited_indices")


@pytest.mark.parametrize("positions", [[1], [False], [0, 1]])
def test_position_must_fit_both_the_log_and_number_of_credits(positions):
    row = _episode("AX")
    for source in (row, row["metadata"]):
        source["path_progress"]["main"]["credited_positions"] = positions
    _reject(row, "position")


def test_complete_unordered_credit_without_indices_does_not_impose_order():
    row = _episode("BA", order="unordered")
    for source in (row, row["metadata"]):
        del source["path_progress"]["main"]["credited_indices"]
    assert compare_suites([row], [row])["canonical_common_completion"] == 1
    assert [r["completion_rate"] for r in event_completion_rows([row])] == [1, 1]


@pytest.mark.parametrize("changed", ["ids", "stages"])
def test_event_rows_carry_the_complete_schema_only_for_ambiguous_paths(changed):
    first = _episode(paths=("AC", "DE"))
    second = _episode("B", paths=("AB" if changed == "ids" else "AC", "DE"), seed=1,
                      stage_prefix="" if changed == "ids" else "second_")
    ordinary = event_completion_rows([first])
    assert all("required_event_ids" not in row and "required_event_stages" not in row for row in ordinary)
    rows = [row for row in event_completion_rows([first, second]) if row["event_id"] == "A"]
    assert [row["completion_rate"] for row in rows] == [1, 0]
    assert [row["required_event_ids"] for row in rows] == [first["required_event_ids"], second["required_event_ids"]]
    assert [row["required_event_stages"] for row in rows] == [
        first["required_event_stages"], second["required_event_stages"],
    ]
