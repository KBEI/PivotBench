"""Check portable scalar evidence and selected-path ID recovery for comparisons.

核对标量证据的可移植性和比较时选中路径标识的恢复范围。
"""

from copy import deepcopy
import json

import pytest

from pivotbench.benchmark import PathTracker, TaskSpec, replay
from pivotbench.report import ReportContext, build_report_payload
from pivotbench.report.progress import common_event_delta, compare_suites, comparison_prefix, event_completion_rows


def _task(order, **options):
    return TaskSpec.from_dict({"scenario_id": "letters", "validation": {
        "required_events": [{"type": c, "event_id": c} for c in "AB"],
    }}).with_scoring_policy(event_order=order, **options)


def _event(letter, **fields):
    return {"type": letter, "success": True, "verified": True, **fields}


@pytest.mark.parametrize("order,letter,first", [("ordered", "A", "AB"), ("unordered", "B", "BA")])
@pytest.mark.parametrize("source", ["episode", "metadata", "both"])
def test_selected_comparison_path_recovers_ids_after_report_export(order, letter, first, source):
    trace = replay(_task(order), [_event(letter)], max_steps=2, seed=1)
    original = build_report_payload([trace], ReportContext("letters"))
    del trace.metadata["path_progress"]["default"]["required_event_ids"]
    partial = json.loads(json.dumps(build_report_payload([trace], ReportContext("letters"))))
    row = partial["episodes"][0]
    if source == "metadata":
        del row["required_event_ids"]
        del row["selected_path_id"]
        del row["path_progress"]
    if source == "episode":
        del row["metadata"]["required_event_ids"]
        del row["metadata"]["selected_path_id"]
    before = deepcopy(row)
    assert comparison_prefix(row) == (list(first), 1)
    assert event_completion_rows([row]) == original["event_completion"]
    assert common_event_delta(row, original["episodes"][0]) == 0
    assert compare_suites(partial, original) == compare_suites(original, original)
    assert row == before


def _compact():
    return {
        "scenario_id": "letters", "seed": 1, "comparison_path_id": "one", "selected_path_id": "one",
        "required_event_ids": ["A", "B"],
        "path_progress": {"one": {"completed": 1, "required": 2}},
    }


@pytest.mark.parametrize("selected", [None, "two"])
def test_comparison_never_borrows_ids_for_an_unconfirmed_or_different_path(selected):
    row = _compact()
    if selected is None:
        del row["selected_path_id"]
    else:
        row["selected_path_id"] = selected
        row["path_progress"]["two"] = {"completed": 2, "required_event_ids": ["A", "B"]}
    for read in (lambda: comparison_prefix(row), lambda: compare_suites([row], [row])):
        with pytest.raises(ValueError, match="unique event IDs"):
            read()
    row["path_progress"]["one"]["required_event_ids"] = ["C", "D"]
    assert comparison_prefix(row) == (["C", "D"], 1)
    assert compare_suites([row], [row])["canonical_common_completion"] == 0.5


@pytest.mark.parametrize("field", ["path", "metadata", "required", "duplicate", "null"])
def test_comparison_rejects_inconsistent_or_ambiguous_selected_ids(field):
    row = _compact()
    path = row["path_progress"]["one"]
    if field == "path":
        path["required_event_ids"] = ["B", "A"]
    elif field == "metadata":
        row["metadata"] = {"required_event_ids": ["B", "A"]}
    elif field == "required":
        path["required"] = 3
    elif field == "duplicate":
        row["required_event_ids"] = ["A", "A"]
    else:
        path["required_event_ids"] = None
    for read in (lambda: comparison_prefix(row), lambda: compare_suites([row], [row])):
        with pytest.raises(ValueError, match="required_event_ids|unique event IDs"):
            read()


@pytest.mark.parametrize("order", ["ordered", "unordered"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), "\ud800"])
def test_scalar_payload_must_be_portable_before_awarding_a_goal(order, value):
    task = _task(order, allow_goal_only_success=True)
    refs = task.references
    event = _event("B", data=value)
    tracker = PathTracker(refs, max_steps=1)
    before = tracker.result()
    for read in (lambda: refs.replay([event]), lambda: refs.match_records([event]),
                 lambda: replay(task, [event], max_steps=1), lambda: tracker.advance(event)):
        with pytest.raises(ValueError, match="invalid JSON data"):
            read()
    assert tracker.result() is before and tracker.record_count == tracker.last_step == 0
    event["data"] = 1.5
    tracker.advance(event)
    assert tracker.result() == refs.match_records([event])[1] == refs.replay([event])
    assert tracker.result().success_reason == "goal_only"


@pytest.mark.parametrize("invalid_key", [1, "\ud800"])
def test_scalar_keys_follow_the_same_json_rules_after_the_budget(invalid_key):
    refs = _task("ordered").references
    tracker = PathTracker(refs, max_steps=1)
    tracker.advance(_event("A"))
    before = tracker.result()
    event = _event("B")
    event[invalid_key] = 1
    with pytest.raises(ValueError, match="invalid JSON data"):
        tracker.advance(event)
    assert tracker.result() is before and tracker.record_count == 1
    tracker.advance(_event("B", data="字母"))
    assert tracker.record_count == 2 and tracker.measured_count == 1
