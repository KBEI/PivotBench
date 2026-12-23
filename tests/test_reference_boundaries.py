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


def _compact():
    return {
        "scenario_id": "letters", "seed": 1, "comparison_path_id": "one", "selected_path_id": "one",
        "required_event_ids": ["A", "B"],
        "path_progress": {"one": {"completed": 1, "required": 2}},
    }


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
