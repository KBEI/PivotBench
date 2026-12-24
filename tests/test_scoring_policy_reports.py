"""Order and goal policies across standalone scores, summaries and reports.

用独立回放核对事件顺序、目标判定和各级汇总结果。
"""

from dataclasses import replace
import json

import pytest

from pivotbench.benchmark import TaskSpec, replay
from pivotbench.report import (
    ReportContext, align_agent_reports, build_report_payload, write_jsonl_report, write_markdown_report,
)
from pivotbench.report.groups import build_degradation_summary, build_grouped_metrics
from pivotbench.report.progress import common_event_delta, compare_suites, event_completion_rows, stage_progress
from pivotbench.score.metrics import aggregate_metrics, compute_episode_metrics
from tests.test_report_alignment import report as alignment_report


def _task(order="unordered", allow=True):
    return TaskSpec.from_dict({"scenario_id": "parcel", "validation": {
        "required_events": [{"type": name, "event_id": name, "semantic_stage": name} for name in "ABCD"],
    }}).with_scoring_policy(event_order=order, allow_goal_only_success=allow)


def _log(labels):
    return [{"type": name, "success": True, "verified": True} for name in labels]


@pytest.mark.parametrize("key", ["required_events", "reference_paths"])
def test_raw_metrics_apply_policy_and_recheck_prior_matches(key):
    task = _task()
    required = [{"type": name} for name in "ABCD"]
    options = {key: required if key == "required_events" else [required]}
    kwargs = dict(events=_log("AD"), total_reward=0, success=False, steps=2)
    metrics = compute_episode_metrics(**kwargs, **options, event_order="unordered", allow_goal_only_success=True)
    assert metrics == replay(task, kwargs["events"], max_steps=2).metrics
    assert metrics.success and metrics.success_reason == "goal_only"
    assert metrics.event_completion_rate == 0.5
    prior = task.references.replay(_log("ABCD"))
    assert compute_episode_metrics(**kwargs, match=prior) == metrics
    short = compute_episode_metrics(**kwargs, match=prior, max_steps=1)
    assert not short.success and not short.goal_achieved and short.success_reason is None
    assert short.event_completion_rate == 0.25
    with pytest.raises(ValueError, match="requirements"):
        compute_episode_metrics(**kwargs, match=prior, event_order="ordered")
    with pytest.raises(ValueError, match="requirements"):
        compute_episode_metrics(**kwargs, allow_goal_only_success=True)


def test_summary_counts_distinct_outcomes_and_actual_indices(tmp_path):
    traces = [replay(_task(), _log(labels), seed=i, max_steps=4)
              for i, labels in enumerate(("ACBD", "AD", "A"))]
    report = build_report_payload(traces, ReportContext("orders", interface="replay"))
    for data in (report["aggregate"], report["grouped_metrics"]["by_family"]["parcel"]):
        assert data["success_rate"] == 2 / 3
        assert data["goal_only_success_rate"] == data["path_completion_rate"] == 1 / 3
    assert report["failure_modes"]["total_failures"] == 1
    assert {row["event_id"]: row["completion_rate"] for row in report["event_completion"]} == {
        "A": 1, "B": 1 / 3, "C": 1 / 3, "D": 2 / 3,
    }
    assert {row["stage"]: row["average_first_step"] for row in report["stage_milestones"]} == {
        "A": 1, "B": 3, "C": 2, "D": 3,
    }
    assert [row["metrics"]["success_reason"] for row in report["episodes"]] == [
        "path_completed", "goal_only", None,
    ]
    lines = write_jsonl_report(tmp_path / "orders.jsonl", traces).read_text(encoding="utf8").splitlines()
    assert json.loads(lines[1])["metrics"] == report["episodes"][1]["metrics"]
    markdown = write_markdown_report(tmp_path / "report.md", traces).read_text(encoding="utf8")
    assert "event_order=unordered" in markdown and "allow_goal_only_success=True" in markdown
    assert "success_reason=goal_only" in markdown
    assert "path_completed=False goal_achieved=True" in markdown


def test_filtered_outcomes_and_empty_aggregate():
    trace = replay(_task(), _log("D"), max_steps=1)
    payload = build_report_payload([trace], ReportContext("parcel", scoring_profile={"outcomes": True}))
    assert payload["aggregate"] == {"episodes": 1, "path_completion_rate": 0, "goal_only_success_rate": 1}
    assert payload["episodes"][0]["metrics"] == {
        "path_completed": False, "goal_achieved": True, "success_reason": "goal_only",
    }
    empty = aggregate_metrics([])
    assert empty["path_completion_rate"] == empty["goal_only_success_rate"] == 0


@pytest.mark.parametrize("keep", ["both", "top", "metadata"])
def test_regrouping_filtered_episodes_preserves_outcomes(keep):
    traces = [replay(_task(), _log(labels), seed=i, max_steps=4) for i, labels in enumerate(("D", "ABCD", "A"))]
    report = build_report_payload(traces, ReportContext("parcel", scoring_profile={"milestones": True}))
    episodes = report["episodes"]
    for row in episodes:
        assert "path_completed" not in row["metrics"] and "success_reason" not in row["metrics"]
        if keep == "top":
            del row["metadata"]
        elif keep == "metadata":
            del row["path_completed"], row["success_reason"]
    grouped = build_grouped_metrics(episodes)
    for key in ("goal_only_success_rate", "path_completion_rate"):
        assert grouped["by_family"]["parcel"][key] == report["grouped_metrics"]["by_family"]["parcel"][key] == 1 / 3
    assert grouped["by_seed"]["0"]["goal_only_success_rate"] == 1
    assert grouped["by_seed"]["1"]["path_completion_rate"] == 1


@pytest.mark.parametrize("source", ["metrics", "metadata"])
@pytest.mark.parametrize("field,value", [("path_completed", 0), ("success_reason", None)])
def test_regrouping_rejects_conflicting_outcome_fields(source, field, value):
    row = replay(_task(), _log("D"), seed=7, max_steps=1).to_dict()
    row[source][field] = value
    with pytest.raises(ValueError, match=field):
        build_grouped_metrics([row])


def test_mixed_policies_distinguish_credits_for_the_same_task():
    traces = [replay(task, _log("AD"), max_steps=2) for task in (_task("ordered", False), _task())]
    report = build_report_payload(traces, ReportContext("parcel"))
    groups = report["grouped_metrics"]["by_scoring_policy"]
    assert groups["ordered/path_only"]["success_rate"] == 0
    assert groups["unordered/path_or_goal"]["success_rate"] == 1
    assert {row["event_order"]: row["completion_rate"] for row in report["event_completion"]
            if row["event_id"] == "D"} == {"ordered": 0, "unordered": 1}
    legacy = traces[0].to_dict()
    del legacy["path_progress"]["default"]["credited_indices"]
    assert [row["completion_rate"] for row in event_completion_rows([legacy])] == [1, 0, 0, 0]


def test_degradation_does_not_pair_different_scoring_policies():
    source = replay(_task("ordered", False), _log("AD"), max_steps=2, seed=7).to_dict()
    variant = replay(_task(), _log("AD"), max_steps=2, seed=7).to_dict()
    source["instance_kind"] = "canonical"
    variant["instance_kind"] = "perturbed"
    assert build_degradation_summary([source, variant])["degradation_gap"]["n_pairs"] == 0


@pytest.mark.parametrize("field,value", [("event_order", "unordered"), ("allow_goal_only_success", True)])
def test_alignment_refuses_different_policies(field, value):
    first = alignment_report("closed_action")
    second = alignment_report("closed_action")
    row = second["episodes"][0]
    row[field] = row["metadata"][field] = value
    with pytest.raises(ValueError, match=field):
        align_agent_reports({"first": first, "second": second})


def _compact_episode(ids="ABCD", completed=1, **fields):
    return {
        "scenario_id": "parcel", "seed": 7, "comparison_path_id": "ref", "selected_path_id": "ref",
        "path_progress": {"ref": {
            "required_event_ids": list(ids), "required_event_stages": list(ids), "completed": completed,
        }},
        "steps": completed, "metrics": {"event_completion_rate": completed / len(ids)}, **fields,
    }


@pytest.mark.parametrize("policy", [{"event_order": "unordered"}, {"metadata": {"event_order": "unordered"}}])
@pytest.mark.parametrize("indices", [{}, {"credited_indices": None}])
def test_partial_unordered_records_need_indices_for_each_diagnostic(policy, indices):
    left = _compact_episode(**policy)
    left["path_progress"]["ref"].update(indices)
    right = _compact_episode("BD", 2)
    with pytest.raises(ValueError, match="credited_indices"):
        event_completion_rows([left])
    with pytest.raises(ValueError, match="credited_indices"):
        common_event_delta(left, right)
    with pytest.raises(ValueError, match="credited_indices"):
        compare_suites([left], [right])


def test_stage_progress_requires_indices_only_for_ambiguous_counts():
    with pytest.raises(ValueError, match="credited_indices"):
        stage_progress("ABCD", 1, event_order="unordered")
    assert stage_progress("ABCD", 1, credited_indices=[3], event_order="unordered")["stage_completion"]["D"] == 1
    assert stage_progress("ABCD", 1)["stage_completion"]["A"] == 1


@pytest.mark.parametrize("completed", [0, 4])
def test_unordered_empty_or_full_paths_have_unambiguous_credit(completed):
    left = _compact_episode(completed=completed, event_order="unordered")
    assert [row["completion_rate"] for row in event_completion_rows([left])] == [completed / 4] * 4
    assert common_event_delta(left, _compact_episode("BD", 2)) == 1 - completed / 4


def test_explicit_cross_policy_comparison_uses_actual_credits():
    left = _compact_episode(metadata={"event_order": "unordered", "allow_goal_only_success": True})
    right = _compact_episode("BD", 2)
    left["path_progress"]["ref"]["credited_indices"] = [3]
    assert common_event_delta(left, right) == compare_suites([left], [right])["delta_common_completion"] == 0.5
    assert [row["completion_rate"] for row in event_completion_rows([right])] == [1, 1]


def test_compact_replay_keeps_paths_and_policy_from_metadata():
    full = replay(_task(), _log("D"), max_steps=1, seed=7).to_dict()
    compact = {key: full[key] for key in ("scenario_id", "seed", "metadata")}
    right = _compact_episode("BD", 2)
    assert common_event_delta(compact, right) == compare_suites([compact], [right])["delta_common_completion"] == 0.5
    assert event_completion_rows([compact]) == event_completion_rows([json.loads(json.dumps(full))])
    assert [row["completion_rate"] for row in event_completion_rows([compact])] == [0, 0, 0, 1]


@pytest.mark.parametrize("indices", [[0], [1, 1], [False, 1], [3, 4], [-1, 2], "02"])
def test_unordered_credit_indices_must_be_distinct_valid_indices_for_all_matches(indices):
    row = _compact_episode(completed=2, event_order="unordered")
    row["path_progress"]["ref"]["credited_indices"] = indices
    with pytest.raises(ValueError, match="credited_indices"):
        event_completion_rows([row])
    with pytest.raises(ValueError, match="credited_indices"):
        compare_suites([row], [row])


def test_comparison_honors_report_wide_policy_and_rejects_conflicts():
    row = _compact_episode()
    report = {"event_order": "unordered", "episodes": [row]}
    with pytest.raises(ValueError, match="credited_indices"):
        compare_suites(report, [row])
    row["metadata"] = {"event_order": "ordered"}
    with pytest.raises(ValueError, match="event_order"):
        compare_suites(report, [row])


def test_legacy_report_does_not_treat_custom_task_labels_as_scoring_rules():
    labels = {"event_order": "unordered", "allow_goal_only_success": True}
    row = _compact_episode(metadata=labels)
    old = {"package_version": "1.0.0", "report_schema_version": "1.0.0", "episodes": [row]}
    assert compare_suites(old, old)["canonical_common_completion"] == 0.25
    with pytest.raises(ValueError, match="credited_indices"):
        compare_suites([row], [row])
    with pytest.raises(ValueError, match="credited_indices"):
        compare_suites(dict(old, package_version="1.0.1"), old)
    left, right = alignment_report("closed_action"), alignment_report("closed_action")
    for report in (left, right):
        report.update(package_version="1.0.0", report_schema_version="1.0.0")
    left["episodes"][0]["metadata"].update(labels)
    assert len(align_agent_reports({"left": left, "right": right})["left"]) == 2


@pytest.mark.parametrize("missing", [("event_order", "allow_goal_only_success"), ("event_order",),
                                      ("allow_goal_only_success",)])
def test_versioned_policy_report_requires_both_rules_even_after_compaction(missing):
    tasks = (_task("ordered", False), _task())
    traces = [replay(task, _log("AD"), seed=i, max_steps=2) for i, task in enumerate(tasks)]
    report = build_report_payload(traces, ReportContext("parcel"))
    assert report["report_schema_version"] == "1.0.1"
    assert compare_suites(report, report)["n_pairs"] == 2
    row = report["episodes"][1]
    row.pop("metadata")
    for field in missing:
        row.pop(field)
    row["path_progress"]["default"].pop("credited_indices")
    with pytest.raises(ValueError, match=missing[0]):
        compare_suites(report, report)


def test_mixed_report_preserves_defaults_for_a_trace_without_policy_fields():
    legacy = replay(_task("ordered", False), _log("AD"), seed=1, max_steps=2)
    legacy = replace(legacy, metadata={k: v for k, v in legacy.metadata.items()
                                       if k not in ("event_order", "allow_goal_only_success")})
    current = replay(_task(), _log("AD"), seed=2, max_steps=2)
    report = build_report_payload([legacy, current], ReportContext("parcel"))
    assert report["report_schema_version"] == "1.0.1"
    assert report["episodes"][0]["event_order"] == "ordered"
    assert report["episodes"][0]["allow_goal_only_success"] is False
    assert compare_suites(report, report)["n_pairs"] == 2
    assert "event_order" not in legacy.metadata


def test_versioned_report_accepts_rules_in_metadata_or_report():
    row = _compact_episode(metadata={"event_order": "unordered"})
    row["path_progress"]["ref"]["credited_indices"] = [3]
    report = {"report_schema_version": "1.0.1", "allow_goal_only_success": True, "episodes": [row]}
    assert compare_suites(report, [_compact_episode("BD", 2)])["delta_common_completion"] == 0.5


@pytest.mark.parametrize("policy,group", [
    ({"event_order": "unordered"}, "unordered/path_only"),
    ({"allow_goal_only_success": True}, "ordered/path_or_goal"),
])
def test_metadata_only_policies_keep_groups_and_degradation_pairs_separate(policy, group):
    left = _compact_episode(instance_kind="canonical")
    right = _compact_episode(instance_kind="perturbed", metadata=policy)
    right["path_progress"]["ref"]["credited_indices"] = [0]
    groups = build_grouped_metrics([left, right])["by_scoring_policy"]
    assert {name: row["episodes"] for name, row in groups.items()} == {"ordered/path_only": 1, group: 1}
    rows = event_completion_rows([left, right])
    assert len(rows) == 8 and all(row["episodes"] == 1 for row in rows)
    assert build_degradation_summary([left, right])["degradation_gap"]["n_pairs"] == 0


@pytest.mark.parametrize("field,value,nested", [
    ("event_order", "unordered", "ordered"), ("allow_goal_only_success", True, False),
    ("event_order", "other", "other"), ("event_order", None, None),
    ("allow_goal_only_success", True, 1), ("allow_goal_only_success", "false", "false"),
    ("allow_goal_only_success", None, None),
])
def test_invalid_or_conflicting_policy_is_never_silently_defaulted(field, value, nested):
    row = _compact_episode(instance_kind="canonical", **{field: value}, metadata={field: nested})
    for diagnostic in (event_completion_rows, build_grouped_metrics, build_degradation_summary):
        with pytest.raises(ValueError, match=field):
            diagnostic([row])
    with pytest.raises(ValueError, match=field):
        common_event_delta(row, row)
    with pytest.raises(ValueError, match=field):
        compare_suites([row], [row])


def test_alignment_resolves_single_policy_declarations_and_rejects_conflicts():
    left, right = alignment_report("closed_action"), alignment_report("closed_action")
    left["episodes"][0].update(event_order="unordered", allow_goal_only_success=True)
    metadata = right["episodes"][0]["metadata"]
    metadata.update(event_order="unordered", allow_goal_only_success=True)
    assert len(align_agent_reports({"left": left, "right": right})["left"]) == 2
    right["episodes"][0]["event_order"] = "ordered"
    with pytest.raises(ValueError, match="event_order"):
        align_agent_reports({"right": right})
