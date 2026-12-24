"""Recompute group and pair summaries from full and filtered letter traces.

使用完整和经过筛选的字母回合重新计算分组与配对统计。
"""

import json

import pytest

from pivotbench.benchmark import TaskSpec, replay
from pivotbench.report import ReportContext, build_report_payload
from pivotbench.report.groups import build_degradation_summary, build_family_summary, build_grouped_metrics


def _trace(kind, labels, *, scenario="A", family=None, seed=7):
    metadata = {"instance_kind": kind, "pair_id": "pair"}
    if family is not None:
        metadata["family_id"] = family
    task = TaskSpec.from_dict({
        "scenario_id": scenario, "metadata": metadata,
        "validation": {
            "required_events": [{"type": c, "event_id": c} for c in "ABCD"],
        },
    })
    log = [{"type": c, "success": True, "verified": True} for c in labels]
    return replay(task, log, max_steps=4, seed=seed, event_order="unordered", allow_goal_only_success=True)


@pytest.mark.parametrize("canonical,variant,scenario,expected", [
    (None, None, "A", 1),
    ("A", None, "A", 1),
    (None, "A", "A", 1),
    ("A", "A", "A", 1),
    (None, None, "B", 0),
    ("F", "F", "B", 1),
])
def test_degradation_pairs_within_the_reported_family(canonical, variant, scenario, expected):
    traces = [_trace("canonical", "ABCD", family=canonical),
              _trace("perturbed", "A", scenario=scenario, family=variant)]
    report = build_report_payload(traces, ReportContext("letters"))
    groups = report["grouped_metrics"]["by_family"]
    summary = report["degradation"]
    assert set(groups) == {point["family_id"] for point in summary["perturbation_curve"]}
    assert len(groups) == summary["families"] == report["family_summary"]["families"] == 2 - expected
    assert summary["degradation_gap"]["n_pairs"] == expected
    assert summary["success_drop"] == (1 if expected else None)
    assert summary["milestone_drop"] == (0.75 if expected else None)


def test_metadata_labels_survive_removing_the_top_level_copies():
    rows = [_trace("canonical", "ABCD", family="F").to_dict(),
            _trace("perturbed", "A", scenario="B", family="F").to_dict()]
    for row in rows:
        del row["family_id"], row["instance_kind"]
    assert build_grouped_metrics(rows)["by_family"]["F"]["episodes"] == 2
    assert build_family_summary(rows)["canonical_instances"] == 1
    assert build_degradation_summary(rows)["degradation_gap"]["n_pairs"] == 1


@pytest.mark.parametrize("profile", [{"outcomes": True}, {"success": True}, {"success": False}])
def test_filtered_report_recovers_outcomes_completion_and_no_progress(profile):
    traces = [_trace("canonical", "ABCD"), _trace("perturbed", "D"), _trace("seed", "", seed=8)]
    report = build_report_payload(traces, ReportContext("letters", scoring_profile=profile))
    rows = json.loads(json.dumps(report["episodes"]))
    assert all("event_completion_rate" not in row["metrics"] for row in rows)
    grouped = build_grouped_metrics(rows)
    assert grouped["by_instance_kind"]["perturbed"]["event_completion_rate"] == 0.25
    assert grouped["by_instance_kind"]["perturbed"]["goal_only_success_rate"] == 1
    assert grouped["by_seed"]["8"]["no_progress_rate"] == 1
    for group, values in grouped.items():
        for label, stats in values.items():
            for key, value in stats.items():
                if key in {"invalid_action_rate", "average_attack_score", "average_wall_clock_seconds",
                           "average_command_count"}:
                    assert value is None
                else:
                    assert value == report["grouped_metrics"][group][label][key]
    assert build_degradation_summary(rows) == report["degradation"]
    assert rows == report["episodes"]


@pytest.mark.parametrize("nested", [True, False])
def test_legacy_counts_use_the_selected_path_even_without_events(nested):
    progress = {
        "comparison_path_id": "first", "selected_path_id": "other",
        "path_progress": {
            "first": {"completed": 0, "required": 2},
            "other": {"completed": 2, "required_event_ids": ["A", "B"]},
        },
    }
    row = {"scenario_id": "A", **({"metadata": progress} if nested else progress)}
    result = build_grouped_metrics([row])["by_family"]["A"]
    assert result["event_completion_rate"] == result["path_completion_rate"] == result["success_rate"] == 1
    assert result["goal_only_success_rate"] == result["no_progress_episode_count"] == 0
    assert result["unmappable_action_rate"] is None
    point = build_degradation_summary([row])["perturbation_curve"][0]
    assert point["event_completion_rate"] == point["success"] == 1
    assert point["steps"] is None


def test_unknowns_do_not_shrink_a_group_or_the_paired_denominator():
    rows = [_trace(kind, labels, seed=seed).to_dict() for seed in (7, 8)
            for kind, labels in (("canonical", "ABCD"), ("perturbed", "A"))]
    rows[-1] = {"scenario_id": "A", "seed": 8, "instance_kind": "perturbed", "pair_id": "pair",
                "event_order": "unordered", "allow_goal_only_success": True,
                "success": False, "steps": 5, "metrics": {"event_completion_rate": None}}
    groups = build_grouped_metrics(rows)
    assert groups["by_seed"]["7"]["event_completion_rate"] == 0.625
    family = groups["by_family"]["A"]
    assert family["episodes"] == family["total_episode_count"] == 4
    assert family["success_rate"] == 0.5
    assert family["average_steps"] == 3.5
    for field in ("event_completion_rate", "average_reward", "average_attack_score", "average_command_count",
                  "average_wall_clock_seconds", "invalid_action_rate", "unmappable_action_rate",
                  "no_progress_episode_count", "no_progress_rate"):
        assert family[field] is None
    summary = build_degradation_summary(rows)
    assert summary["degradation_gap"]["n_pairs"] == 2
    assert summary["success_drop"] == 1
    assert summary["milestone_drop"] is summary["degradation_gap"]["event_completion_gap"] is None
    assert summary["perturbation_curve"][-1]["event_completion_rate"] is None
    assert summary["step_increase"] == 0


def test_missing_outcomes_and_steps_are_distinct_from_zero():
    left = _trace("canonical", "ABCD").to_dict()
    right = {"scenario_id": "A", "instance_kind": "perturbed", "pair_id": "pair",
             "seed": 7, "event_order": "unordered", "allow_goal_only_success": True}
    result = build_grouped_metrics([left, right])["by_family"]["A"]
    for key in ("success_rate", "path_completion_rate", "goal_only_success_rate", "average_steps"):
        assert result[key] is None
    summary = build_degradation_summary([left, right])
    assert summary["degradation_gap"]["n_pairs"] == 1
    assert summary["success_drop"] is summary["step_increase"] is None


def test_regrouping_does_not_include_over_budget_evidence():
    row = _trace("perturbed", "A").to_dict()
    row["events"].append({"type": "B", "step": 5, "success": False, "mapping_status": "unmappable"})
    assert build_grouped_metrics([row])["by_family"]["A"]["unmappable_action_rate"] == 0


@pytest.mark.parametrize("summary", [build_grouped_metrics, build_degradation_summary])
@pytest.mark.parametrize("order,indices", [("ordered", [3]), ("unordered", [4])])
def test_recomputing_counts_checks_explicit_credit_indices(summary, order, indices):
    progress = {"completed": 1, "required": 4, "credited_indices": indices}
    row = {"scenario_id": "A", "selected_path_id": "p", "event_order": order, "path_progress": {"p": progress}}
    with pytest.raises(ValueError, match="credited_indices"):
        summary([row])
    del progress["credited_indices"]
    assert build_grouped_metrics([row])["by_family"]["A"]["event_completion_rate"] == 0.25
    assert build_degradation_summary([row])["perturbation_curve"][0]["event_completion_rate"] == 0.25


def test_incomplete_legacy_progress_and_filtered_metrics_preserve_known_zeros():
    row = {"scenario_id": "A", "metrics": {"required_milestones": 4, "milestones_completed": 0,
           "success": False, "steps": 0, "total_reward": 0, "invalid_action_rate": 0, "command_count": 0}}
    stats = build_grouped_metrics([row])["by_family"]["A"]
    for field in ("success_rate", "path_completion_rate", "event_completion_rate", "goal_only_success_rate",
                  "average_steps", "average_reward", "invalid_action_rate", "average_command_count"):
        assert stats[field] == 0
    assert stats["no_progress_episode_count"] == stats["no_progress_rate"] == 1
    assert stats["average_wall_clock_seconds"] is None
    assert build_degradation_summary([row])["perturbation_curve"][0]["steps"] == 0


def test_no_selection_cannot_substitute_the_comparison_path():
    row = {"scenario_id": "A", "comparison_path_id": "p", "path_progress": {
        "p": {"required": 4, "completed": 0}, "q": {"required": 4, "completed": 2},
    }}
    stats = build_grouped_metrics([row])["by_family"]["A"]
    assert stats["event_completion_rate"] is stats["path_completion_rate"] is stats["no_progress_rate"] is None
    assert build_degradation_summary([row])["perturbation_curve"][0]["event_completion_rate"] is None


def test_absent_credit_annotations_cannot_establish_zero_progress():
    row = {"scenario_id": "A", "events": [{"type": "B", "success": True}]}
    stats = build_grouped_metrics([row])["by_family"]["A"]
    assert stats["no_progress_episode_count"] is stats["no_progress_rate"] is None
    row["events"][0]["credited"] = False
    assert build_grouped_metrics([row])["by_family"]["A"]["no_progress_rate"] == 1
    row["events"][0]["credited"] = True
    assert build_grouped_metrics([row])["by_family"]["A"]["no_progress_rate"] == 0


@pytest.mark.parametrize("summary", [build_grouped_metrics, build_degradation_summary])
def test_conflicting_family_labels_cannot_change_the_pair(summary):
    rows = [_trace("canonical", "ABCD", family="A").to_dict(),
            _trace("perturbed", "A", scenario="B", family="B").to_dict()]
    rows[1]["family_id"] = "A"
    with pytest.raises(ValueError, match="family_id"):
        summary(rows)


@pytest.mark.parametrize("summary", [build_grouped_metrics, build_degradation_summary])
@pytest.mark.parametrize("field,value", [
    ("event_completion_rate", 1.5), ("event_completion_rate", 0.75),
    ("event_completion_rate", True), ("required", 2), ("completed", 2),
])
def test_reject_contradictory_progress_in_filtered_reports(summary, field, value):
    trace = _trace("perturbed", "A")
    report = build_report_payload([trace], ReportContext("letters", scoring_profile={"outcomes": True}))
    row = json.loads(json.dumps(report["episodes"][0]))
    for source in (row, row["metadata"]):
        path = source["path_progress"]["default"]
        path.pop("event_completion_rate")
        path[field] = value
    with pytest.raises(ValueError):
        summary([row])
