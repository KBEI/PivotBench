"""Exercise the same assignment rules at the live, replay and report boundaries.

核对增量匹配、离线回放及报告读取时的计分约束。
"""

from copy import deepcopy
import json

import pytest

from pivotbench.benchmark import Episode, MatchResult, PathTracker, TaskSpec, replay
from pivotbench.core.trace import annotate_trace
from pivotbench.report.progress import common_event_delta, compare_suites, event_completion_rows, stage_progress


def task(labels="AB", *, event_order=None, allow_goal_only_success=None, **options):
    items = [{"type": c, "event_id": c, "semantic_stage": c} for c in labels]
    if "reference_paths" not in options:
        options.setdefault("required_events", items)
    spec = TaskSpec.from_dict({"scenario_id": "letters", "validation": options})
    return spec.with_scoring_policy(event_order=event_order, allow_goal_only_success=allow_goal_only_success)


def log(labels):
    return [{"type": c, "success": True, "verified": True} for c in labels]


@pytest.mark.parametrize("order", ["ordered", "unordered"])
@pytest.mark.parametrize("step", [1, 2])
def test_step_alone_cannot_establish_a_distinct_goal(order, step):
    first = {"type": "A", "event_id": "prepare"}
    last = {"type": "A", "event_id": "confirm", "step": step}
    with pytest.raises(ValueError, match="ambiguous.*prepare"):
        task(required_events=[first, last], event_order=order, allow_goal_only_success=True)
    # Ordinary step matching still works. A distinct outcome must also meet its time constraint.
    assert replay(task(required_events=[first, last]), [dict(e, step=s) for e, s in
                  zip(log("AA"), (1, step))], max_steps=2).success
    last["state"] = "confirmed"
    spec = task(required_events=[first, last], event_order=order, allow_goal_only_success=True)
    assert not replay(spec, log("A"), max_steps=2).success
    event = dict(log("A")[0], state="confirmed")
    assert not replay(spec, [dict(event, step=3-step)], max_steps=2).success
    assert replay(spec, [dict(event, step=step)], max_steps=2).metrics.success_reason == "goal_only"


def test_step_cannot_distinguish_intermediate_events_on_another_path():
    with pytest.raises(ValueError, match="ambiguous"):
        task(reference_paths=[[{"type": "B"}, {"type": "A", "step": 1}],
                              [{"type": "A", "step": 2}, {"type": "D"}]], allow_goal_only_success=True)


@pytest.mark.parametrize("indices", [[3], [1, 0], [0, 2], [0, True], [0, 0], [-1], [4]])
def test_all_ordered_readers_require_a_real_prefix(indices):
    left = replay(task("ABCD"), log("AB"[:len(indices)]), max_steps=4, seed=7).to_dict()
    right = replay(task("BD"), log("BD"), max_steps=4, seed=7).to_dict()
    for src in (left, left["metadata"]):
        src["path_progress"]["default"]["credited_indices"] = indices
    for read in (lambda: event_completion_rows([left]), lambda: common_event_delta(left, right),
                 lambda: compare_suites([left], [right]),
                 lambda: stage_progress("ABCD", len(indices), credited_indices=indices)):
        with pytest.raises(ValueError, match="credited_indices"):
            read()


def test_legacy_prefix_and_valid_unordered_nonprefix_are_preserved():
    assert stage_progress("ABCD", 1)["stage_completion"]["A"] == 1
    result = stage_progress("ABCD", 2, credited_indices=[3, 1], event_order="unordered")
    assert result["stage_completion"] == {"A": 0, "B": 1, "C": 0, "D": 1}


@pytest.mark.parametrize("order,indices", [
    ("ordered", (1, 0)), ("ordered", (0, 2)), ("unordered", (0, 0)), ("unordered", (1, 2)),
    ("unordered", (-1, 1)), ("unordered", (False, 1)), ("unordered", (0, 1.0)),
])
def test_manual_assignment_indices(order, indices):
    with pytest.raises(ValueError, match="requirement_indices"):
        MatchResult(task(event_order=order).references, ((0, 1),), 0, requirement_indices=(indices,))


@pytest.mark.parametrize("options", [
    {"positions": ((1, 0),)}, {"positions": ((0, 0),)}, {"positions": ((True,),)},
    {"positions": ((-1,),)}, {"positions": ((0, 1, 2),)}, {"positions": ()},
    {"positions": ((0,), (1,))}, {"positions": ((1,),), "measured_count": 1},
    {"measured_count": -1}, {"measured_count": False}, {"selected": -1}, {"selected": 1},
    {"selected": False}, {"goal_positions": (True,)}, {"goal_positions": (-1,)},
    {"goal_positions": (0, None)}, {"goal_positions": (1,), "measured_count": 1},
    {"requirement_indices": ((0,), (0,))}, {"requirement_indices": ((),)},
])
def test_manual_match_rejects_inconsistent_structure(options):
    with pytest.raises(ValueError):
        MatchResult(task().references, **{"positions": ((0,),), "selected": 0, **options})


def test_manual_result_is_stable_and_checks_available_evidence_before_annotating():
    rows, ids, goals = [[1]], [[1]], [1]
    result = MatchResult(task(event_order="unordered").references, rows, 0,
                         requirement_indices=ids, goal_positions=goals)
    rows[0].clear()
    ids[0].clear()
    goals.clear()
    assert result.credited == result.indices_for_path(0) == result.goal_positions == (1,)
    events = log("A")
    with pytest.raises(ValueError, match="evidence"):
        annotate_trace(events, result)
    assert events == log("A")
    assert annotate_trace(log("AB"), result)["goal_achieved"]


def test_manual_match_uses_same_winning_path_as_the_tracker():
    refs = task(reference_paths=[[{"type": "A"}, {"type": "B"}], [{"type": "A"}]]).references
    with pytest.raises(ValueError, match="selected"):
        MatchResult(refs, ((0,), (0,)), 0)
    assert MatchResult(refs, ((0,), (0,)), 1).success


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_snapshot_follows_the_measured_prefix_even_on_misses(order):
    tracker = PathTracker(task(event_order=order).references, max_steps=3)
    tracker.advance(log("A")[0])
    first = tracker.result()
    assert tracker.result() is first
    with pytest.raises(ValueError):
        tracker.advance(dict(log("B")[0], step=0))
    assert tracker.result() is first
    tracker.advance(log("X")[0])
    assert tracker.result().measured_count == 2
    tracker.advance(log("B")[0])
    final = tracker.result()
    assert final.success and final.credited == (0, 2) and final.goal_positions == (2,)
    assert first.measured_count == 1 and not first.success and first.goal_positions == (None,)
    tracker.advance(log("X")[0])
    assert tracker.result() == final and tracker.record_count == 4 and final.measured_count == 3


@pytest.mark.parametrize("order", ["ordered", "unordered"])
@pytest.mark.parametrize("claim", ["goal", "unverified", "credit", "blocked"])
def test_annotating_an_external_match_checks_the_claimed_evidence_first(order, claim):
    refs = task(event_order=order, allow_goal_only_success=True).references
    events = log("AB")
    if claim == "credit":
        events[0]["type"] = "C"
    if claim == "blocked":
        events[0]["blocked"] = True
    if claim == "unverified":
        del events[1]["verified"]
    result = MatchResult(refs, ((0,),), 0, 2, ((0,),), (0 if claim == "goal" else 1,))
    before = deepcopy(events)
    with pytest.raises(ValueError, match="evidence"):
        annotate_trace(events, result)
    assert events == before


def test_manual_claim_uses_the_trackers_step_inference():
    refs = task(required_events=[{"type": "A"}, {"type": "B", "step": 2}],
                allow_goal_only_success=True).references
    events = log("AB")
    assert annotate_trace(events, refs.replay(events))["goal_achieved"]
    with pytest.raises(ValueError, match="evidence"):
        annotate_trace([events[0], dict(events[1], step=1)], refs.replay(events))


@pytest.mark.parametrize("success", [False, True])
def test_replay_separates_imported_reward_from_live_credit(success):
    spec = task(event_order="unordered", allow_goal_only_success=True)
    raw = [dict(log("B")[0], success=success, milestone_reward=90, credited=True),
           dict(log("A")[0], milestone_reward=0)]
    original = deepcopy(raw)
    trace = replay(spec, raw, max_steps=1)
    assert raw == original
    assert trace.success is success and trace.total_reward == 0
    assert trace.events[0]["credited"] is success
    assert not any("milestone_reward" in e for e in trace.events)
    assert [e["reported_milestone_reward"] for e in trace.events] == [90, 0]
    restored = json.loads(json.dumps(trace.events))
    assert replay(spec, restored, max_steps=1).to_dict() == trace.to_dict()


def test_reward_annotation_is_never_an_outcome_condition_or_silently_overwritten():
    with pytest.raises(ValueError, match="generated"):
        task(required_events=[dict(type="A", reported_milestone_reward=10)])
    episode = Episode(task(), max_steps=2)
    event = dict(log("A")[0], milestone_reward=1, reported_milestone_reward=True)
    with pytest.raises(ValueError, match="reported_milestone_reward"):
        episode.observe(event)
    assert episode.trace().events == []
    episode.observe(dict(event, reported_milestone_reward=1))
    assert episode.trace().events[0]["reported_milestone_reward"] == 1
