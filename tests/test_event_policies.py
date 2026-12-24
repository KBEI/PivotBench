"""Offline scoring policies for synthetic event logs.

用合成事件记录验证独立任务的计分策略。
"""

from collections import deque
from copy import deepcopy
import json
import pickle

import pytest

from pivotbench.benchmark import Episode, MatchResult, PathTracker, ReferenceSet, TaskSpec, replay
from pivotbench.validation.events import (
    is_required_sequence_success, ordered_completion_count, ordered_credit_indices, unordered_completion_rate,
)


def requirements(labels):
    return [
        {"type": label, "event_id": label, "semantic_stage": "start" if label in "AB" else "finish"}
        for label in labels
    ]


def evidence(label, **fields):
    return {"type": label, "verified": True, "success": True, **fields}


def records(labels):
    return [evidence(label) for label in labels]


def task(*, event_order=None, allow_goal_only_success=None, **validation):
    if "reference_paths" not in validation:
        validation.setdefault("required_events", requirements("ABCD"))
    spec = TaskSpec.from_dict({"scenario_id": "letters", "validation": validation})
    return spec.with_scoring_policy(event_order=event_order, allow_goal_only_success=allow_goal_only_success)


@pytest.mark.parametrize("order,allow_goal,reason,indices", [
    ("ordered", False, None, [0, 1]),
    ("ordered", True, "goal_only", [0, 1]),
    ("unordered", False, "path_completed", [0, 2, 1, 3]),
    ("unordered", True, "path_completed", [0, 2, 1, 3]),
])
def test_policy_combinations_preserve_the_observed_sequence(order, allow_goal, reason, indices):
    spec = task(event_order=order, allow_goal_only_success=allow_goal)
    restored = TaskSpec.from_dict(json.loads(json.dumps(spec.to_dict())))
    log = records("ACBD")
    episode = Episode(restored, max_steps=4)
    for record in log:
        episode.observe(record)
    trace = replay(spec, log, max_steps=4)
    row = trace.to_dict()
    assert episode.trace().to_dict() == row
    assert replay(spec, trace.events, max_steps=4).to_dict() == row
    assert row["event_order"] == order
    assert row["allow_goal_only_success"] is allow_goal
    assert row["success_reason"] == reason
    assert row["path_completed"] is (len(indices) == 4)
    assert row["goal_achieved"] is True
    assert episode.result.success == trace.success == trace.metrics.success == (reason is not None)
    assert episode.result.completion == trace.metrics.event_completion_rate == len(indices) / 4
    assert [event["type"] for event in trace.events] == list("ACBD")
    assert [event["matched_required_event_index"] for event in trace.events if event["credited"]] == indices
    progress = row["path_progress"]["default"]
    assert progress["credited_indices"] == indices
    assert progress["missing_event_ids"] == ([] if len(indices) == 4 else ["C", "D"])
    assert progress["success"] == row["path_completed"]


def test_default_still_requires_the_full_ordered_path():
    log = records("ACBD")
    trace = replay(task(), log, max_steps=4)
    assert not trace.success
    assert trace.to_dict() == replay(
        task(event_order="ordered", allow_goal_only_success=False), log, max_steps=4
    ).to_dict()
    assert replay(task(), records("ABCD"), max_steps=4).success


def test_goal_only_can_be_superseded_by_a_complete_path_in_the_same_log():
    episode = Episode(task(allow_goal_only_success=True), max_steps=5)
    assert episode.observe(evidence("D")).success
    initial = episode.trace().to_dict()
    assert initial["success_reason"] == "goal_only"
    assert initial["metrics"]["event_completion_rate"] == 0
    for record in records("ABCD"):
        episode.observe(record)
    full = episode.trace().to_dict()
    assert full["success_reason"] == "path_completed"
    assert [event["type"] for event in full["events"]] == list("DABCD")
    assert full["path_progress"]["default"]["credited_positions"] == [1, 2, 3, 4]


def test_unordered_stage_progress_tracks_actual_requirements_even_on_goal_only_success():
    spec = task(event_order="unordered", allow_goal_only_success=True)
    row = replay(spec, records("CAD"), max_steps=3).to_dict()
    assert row["success"] and row["goal_achieved"] and not row["path_completed"]
    assert row["success_reason"] == "goal_only"
    assert row["stage_completion"] == {"start": 0.5, "finish": 1.0}
    assert row["first_incomplete_stage"] == "start"
    assert row["path_progress"]["default"]["missing_event_ids"] == ["B"]
    assert row["metrics"]["event_completion_rate"] == 0.75
    assert [e["credited_event_id"] for e in row["events"]] == list("CAD")


def test_unordered_repeat_requires_a_distinct_record_for_each_occurrence():
    required = [{"type": label} for label in "AAB"]
    refs = ReferenceSet.from_validation({"event_order": "unordered", "required_events": required})
    for labels, rate in [("BA", 2 / 3), ("BAA", 1), ("BBB", 1 / 3)]:
        log = records(labels)
        result = refs.replay(log)
        assert result.completion == unordered_completion_rate(log, required) == rate
        assert result.success == (rate == 1)


def test_overlapping_conditions_can_be_reassigned_without_reusing_a_record():
    required = [{"type": "A", "event_id": "any"}, {"type": "A", "event_id": "specific", "value": 1}]
    spec = task(event_order="unordered", required_events=required)
    log = [evidence("A", value=1), evidence("A", value=2)]
    assert unordered_completion_rate(log[:1], required) == 0.5
    assert unordered_completion_rate(log, required) == 1
    episode = Episode(spec, max_steps=2)
    first = episode.observe(log[0])
    assert episode.observe(log[1]).success
    assert not first.success and first.completion == 0.5
    trace = episode.trace()
    assert [e["credited_event_id"] for e in trace.events] == ["specific", "any"]
    assert trace.to_dict()["path_progress"]["default"]["credited_indices"] == [1, 0]


def test_unordered_matching_can_reassign_multiple_overlapping_conditions():
    required = [{"type": "A", key: True} for key in ("x", "y", "z")]
    log = [evidence("A", x=True, y=True), evidence("A", y=True, z=True), evidence("A", x=True)]
    spec = task(event_order="unordered", required_events=required)
    row = replay(spec, log, max_steps=3).to_dict()
    assert row["success"] and unordered_completion_rate(log, required) == 1
    assert row["path_progress"]["default"]["credited_indices"] == [1, 2, 0]


def test_alternative_paths_cannot_pool_credit_but_either_goal_can_succeed():
    paths = [
        {"path_id": "main", "required_events": requirements("ABCD")},
        {"path_id": "alternative", "required_events": requirements("AXYZ")},
    ]
    log = records("BAZC")
    strict = task(event_order="unordered", reference_paths=paths)
    assert not replay(strict, log, max_steps=4).success
    flexible = task(event_order="unordered", allow_goal_only_success=True, reference_paths=paths)
    row = replay(flexible, log, max_steps=4).to_dict()
    assert row["success_reason"] == "goal_only" and row["goal_achieved"]
    assert row["path_progress"]["main"]["missing_event_ids"] == ["D"]
    assert row["path_progress"]["alternative"]["missing_event_ids"] == ["X", "Y"]
    assert row["events"][1]["path_credits"] == {"main": 0, "alternative": 0}
    complete = replay(flexible, records("ZAYX"), max_steps=4).to_dict()
    assert complete["selected_path_id"] == "alternative"
    assert complete["success_reason"] == "path_completed"


@pytest.mark.parametrize("event", [
    {"success": True},
    {"type": "D", "success": True},
    evidence("D", success=False),
    evidence("D", verified=False),
    evidence("D", blocked=True),
    evidence("D", scoring_eligible=False),
    evidence("D", provenance="agent_submission"),
    evidence("D", verification_status="pending"),
    evidence("X"),
])
def test_goal_only_requires_explicit_verification_and_eligible_evidence(event):
    row = replay(task(allow_goal_only_success=True), [event], max_steps=1).to_dict()
    assert not row["success"] and not row["goal_achieved"]
    assert row["success_reason"] is None


def test_goal_must_match_all_conditions_within_budget_and_late_records_are_kept():
    required = requirements("ABCD")
    required[-1]["value"] = 7
    spec = task(allow_goal_only_success=True, required_events=required)
    log = [evidence("D", value=6, step=1), evidence("D", value=7, step=2)]
    late = replay(spec, log, max_steps=1).to_dict()
    assert not late["success"] and not late["goal_achieved"]
    assert [e["value"] for e in late["events"]] == [6, 7]
    exact = replay(spec, log, max_steps=2).to_dict()
    assert exact["success_reason"] == "goal_only"
    assert exact["metrics"]["event_completion_rate"] == 0


@pytest.mark.parametrize("invalid", [
    {"event_order": "partial"},
    {"event_order": False},
    {"event_order": None},
    {"allow_goal_only_success": "false"},
    {"allow_goal_only_success": 1},
    {"allow_goal_only_success": None},
    {"allow_goal_only_success": True, "reference_paths": [requirements("AB"), [{"value": 7}]]},
    {"allow_goal_only_success": True, "required_events": [{"type": " "}]},
    {"allow_goal_only_success": True, "required_events": [{"type": "reset"}]},
])
def test_invalid_policies_and_ambiguous_goals_are_rejected(invalid):
    # Null in serialized data must still fail, while None in Python means no override.
    config = {"required_events": requirements("ABCD"), **invalid}
    if "reference_paths" in invalid:
        config.pop("required_events")
    with pytest.raises(ValueError):
        ReferenceSet.from_validation(config)
    with pytest.raises(ValueError):
        TaskSpec.from_dict({"scenario_id": "letters", "validation": config})
    if None not in invalid.values():
        with pytest.raises(ValueError):
            task(**invalid)


def test_frozen_stream_matches_batch_replay_across_the_goal(tmp_path):
    from pivotbench.cli import replay as batch, stream
    from pivotbench.suite import freeze_suite_instances

    suite = tmp_path / "suite.yaml"
    suite.write_text("suite_id: letters\ninterface: replay\nseeds: [7]\nmax_steps: 3\n"
                     "validation: {event_order: unordered, allow_goal_only_success: true}\n"
                     "scenarios: [letters.yaml]\n", encoding="utf-8")
    (tmp_path / "letters.yaml").write_text(
        "scenario_id: letters\nvalidation:\n  required_events: [{type: A}, {type: B}, {type: C}, {type: D}]\n",
        encoding="utf-8",
    )
    frozen = freeze_suite_instances(suite, tmp_path / "frozen")
    assert frozen["schema_version"] == "1.0.1"
    assert frozen["instances"][0]["event_order"] == "unordered"
    assert frozen["instances"][0]["allow_goal_only_success"] is True
    assert freeze_suite_instances(suite, tmp_path / "frozen") == frozen
    identity = {"scenario_id": "letters", "seed": 7}
    log = records("DACB")
    messages = [dict(identity, kind="event", event=event) for event in log]
    messages.append(dict(identity, kind="end"))
    (tmp_path / "stream.jsonl").write_text("\n".join(map(json.dumps, messages)), encoding="utf-8")
    (tmp_path / "batch.jsonl").write_text(json.dumps(dict(identity, events=log)), encoding="utf-8")
    batch.main(["--suite", str(suite), "--episodes", str(tmp_path / "batch.jsonl"),
                "--output-dir", str(tmp_path / "batch")])
    stream.main(["--suite", str(tmp_path / "frozen" / "suite.yaml"), "--input", str(tmp_path / "stream.jsonl"),
                 "--output-dir", str(tmp_path / "stream")])
    outputs = [json.loads((tmp_path / name / "benchmark_report.json").read_text(encoding="utf-8"))
               for name in ("batch", "stream")]
    assert outputs[0]["episodes"] == outputs[1]["episodes"]
    episode = outputs[1]["episodes"][0]
    assert episode["success_reason"] == "goal_only"
    assert episode["metrics"]["event_completion_rate"] == 0.75
    assert episode["path_progress"]["default"]["goal_position"] == 0
    assert episode["path_progress"]["default"]["missing_event_ids"] == ["default:1"]
    assert [event["type"] for event in episode["events"]] == list("DACB")
    assert not episode["events"][-1]["credited"]


def test_common_event_comparison_counts_the_credited_ids():
    from pivotbench.report.progress import common_event_delta

    # Shared IDs are B and D. Only D is credited on the left.
    left = replay(task(event_order="unordered"), records("D"), max_steps=1)
    right = replay(task(required_events=requirements("BD")), records("BD"), max_steps=2)
    assert common_event_delta(left.to_dict(), right.to_dict()) == 0.5


@pytest.mark.parametrize("goal_fields", [
    {}, {"verified": True, "success": True}, {"scoring_eligible": True, "trusted": True},
    {"verification_status": "verified", "blocked": False}, {"state": "ready"},
    {"self_reported_events_credit": False}, {"tool_stats": {"self_reported_events_credit": False}},
])
def test_goal_must_distinguish_an_earlier_check(goal_fields):
    earlier = {"type": "check", "event_id": "prepare", "state": "ready", "semantic_stage": "start"}
    final = {"type": "check", "event_id": "confirm", "semantic_stage": "end", **goal_fields}
    with pytest.raises(ValueError, match="ambiguous.*prepare"):
        task(required_events=[earlier, final], allow_goal_only_success=True)
    # Event repetition is legal with the default success rule.
    log = [evidence("check", state="ready"), evidence("check", **goal_fields)]
    assert replay(task(required_events=[earlier, final]), log, max_steps=2).success


def test_goal_checks_all_alternative_paths_and_uses_normalized_conditions():
    paths = [[{"type": "A"}, {"type": "http_request", "port": 80}],
             [{"type": "http_request", "port": "80", "state": "draft"}, {"type": "D"}]]
    with pytest.raises(ValueError, match="ambiguous.*path_1"):
        task(reference_paths=paths, allow_goal_only_success=True)
    paths[0][-1]["state"] = "confirmed"
    spec = task(reference_paths=paths, allow_goal_only_success=True)
    assert not replay(spec, [evidence("http_request", port=80, state="draft")], max_steps=1).success
    result = replay(spec, [evidence("http_request", port=80, state="confirmed")], max_steps=1)
    assert result.metrics.success_reason == "goal_only"


def test_stricter_goal_is_valid_and_uses_typed_json_equality():
    for earlier in ({"type": "check"}, {"type": "check", "flag": 1}):
        spec = task(required_events=[earlier, {"type": "check", "flag": True}], allow_goal_only_success=True)
        assert not replay(spec, [evidence("check", flag=1)], max_steps=1).success
        assert replay(spec, [evidence("check", flag=True)], max_steps=1).metrics.success_reason == "goal_only"


@pytest.mark.parametrize("final", [{"value": 7}, {"type": 42, "value": 7}])
def test_goal_diagnostics_include_valid_legacy_requirements(final):
    spec = task(required_events=[{"type": "A"}, final])
    trace = replay(spec, [evidence("A"), evidence(42, value=7)], max_steps=2)
    assert trace.metrics.path_completed and trace.metrics.goal_achieved
    assert trace.metadata["path_progress"]["default"]["goal_position"] == 1
    assert not replay(spec, [evidence(42, value=7, verified=False)], max_steps=1).metrics.goal_achieved


def test_metadata_collision_keeps_original_values_separate_from_results():
    from pivotbench.eval.runners.trace import trace_scenario_metadata

    old = dict(event_order="unordered", allow_goal_only_success=True, goal_achieved=True,
               success_reason="custom", path_completed=True, legacy_metadata="existing")
    raw = {"scenario_id": "letters", "validation": {"required_events": requirements("ABCD")},
           "metadata": dict(old, notes="keep")}
    original = deepcopy(raw)
    spec = TaskSpec.from_dict(raw)
    assert raw == original
    assert spec.metadata == {"notes": "keep", "legacy_metadata": old}
    assert trace_scenario_metadata({"metadata": raw["metadata"]})["legacy_metadata"] == old
    restored = TaskSpec.from_dict(spec.to_dict())
    assert restored.metadata == spec.metadata
    result = replay(restored, [], max_steps=1).to_dict()
    assert result["event_order"] == "ordered" and result["allow_goal_only_success"] is False
    assert not result["success"] and not result["path_completed"] and not result["goal_achieved"]
    assert result["success_reason"] is None and result["metadata"]["legacy_metadata"] == old


def test_legacy_sequences_and_reference_set_state():
    log, required = deque(records("A")), deque([{"type": "A"}])
    assert unordered_completion_rate(log, required) == 1
    assert ordered_completion_count(log, required) == 1
    assert ordered_credit_indices(log, required) == [0]
    assert is_required_sequence_success(log, required)
    refs = task().references
    old = ReferenceSet.__new__(ReferenceSet)
    old.__setstate__([refs.paths, refs.comparison_path_id])
    assert old == refs
    assert not old.replay(records("ACBD")).success
    new = task(event_order="unordered", allow_goal_only_success=True).references
    assert pickle.loads(pickle.dumps(new)) == new


def test_legacy_task_state_preserves_custom_tags_and_rechecks_policy():
    old = TaskSpec.__new__(TaskSpec)
    old.__setstate__({"scenario_id": "letters", "references": task().references,
                      "metadata": {"event_order": "unordered"}})
    assert old.metadata == {"legacy_metadata": {"event_order": "unordered"}}
    assert not replay(old, records("ACBD"), max_steps=4).success
    spec = task(event_order="unordered", allow_goal_only_success=True)
    assert pickle.loads(pickle.dumps(spec)) == spec
    trace = replay(spec, records("AD"), max_steps=2)
    assert pickle.loads(pickle.dumps(trace)).to_dict() == trace.to_dict()
    with pytest.raises(ValueError, match="JSON report"):
        trace.metrics.__setstate__(trace.metrics.__getstate__()[:-3])


def test_unordered_manual_match_cannot_invent_an_ordered_prefix():
    refs = task(event_order="unordered").references
    assert MatchResult(refs, ((),), 0).indices_for_path(0) == ()
    assert MatchResult(task().references, ((0,),), 0).indices_for_path(0) == (0,)
    assert MatchResult(refs, ((0,),), 0, requirement_indices=((3,),)).indices_for_path(0) == (3,)
    for missing in [(), ((),)]:
        with pytest.raises(ValueError, match="requirement_indices"):
            MatchResult(refs, ((0,),), 0, requirement_indices=missing).indices_for_path(0)


def test_final_indices_are_the_authority_after_reassignment():
    tracker = PathTracker(task(event_order="unordered", required_events=[
        {"type": "X"}, {"type": "X", "value": 1}]).references)
    assert tracker.advance(evidence("X", value=1)) == {"default": 0}
    assert tracker.advance(evidence("X", value=2)) == {"default": 0}
    assert tracker.result().indices_for_path(0) == (1, 0)


@pytest.mark.parametrize("options", [
    {"event_order": "unordered"}, {"allow_goal_only_success": True},
    {"event_order": "unordered", "allow_goal_only_success": True},
])
def test_nondefault_exports_are_versioned_and_cannot_be_silently_downgraded(options):
    from pivotbench.report import build_report_payload, ReportContext

    spec = task(**options)
    definition = spec.to_dict()
    exported = definition["validation"]["reference_paths"]
    assert exported["schema_version"] == "1.0.1"
    assert isinstance(task().to_dict()["validation"]["reference_paths"], list)
    assert TaskSpec.from_dict(definition) == spec
    traces = [replay(t, records("AD"), max_steps=2, seed=i) for i, t in enumerate([task(), spec])]
    assert build_report_payload(traces, ReportContext("letters"))["report_schema_version"] == "1.0.1"
    assert build_report_payload(traces[:1], ReportContext("letters"))["report_schema_version"] == "1.0.0"
    broken = deepcopy(definition)
    del broken["validation"]["event_order"]
    with pytest.raises(ValueError, match="event_order"):
        TaskSpec.from_dict(broken)
    exported["schema_version"] = "9.9.9"
    with pytest.raises(ValueError, match="schema_version"):
        TaskSpec.from_dict(definition)
