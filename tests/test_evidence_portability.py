"""Exercise evidence snapshots and JSON replay on synthetic letter records.

用合成字母记录核对证据快照、JSON 往返和重放。
"""

from collections import Counter
from collections.abc import Mapping
import json

import pytest

from pivotbench.benchmark import Episode, PathTracker, TaskSpec, replay
from pivotbench.core.portable import parse_json
from pivotbench.report import ReportContext, build_report_payload


def task(order="ordered", **conditions):
    return TaskSpec.from_dict({"scenario_id": "letters", "validation": {
        "required_events": [{"type": "A", **conditions}],
    }}).with_scoring_policy(event_order=order)


def record(**fields):
    return {"type": "A", "success": True, "verified": True, **fields}


def nest(value, levels, wrap):
    for _ in range(levels):
        value = wrap(value)
    return value


@pytest.mark.parametrize("wrap", [lambda x: {"C": x}, lambda x: [x], lambda x: (x,)])
@pytest.mark.parametrize("levels,parts", [(350, 3), (300, 2)])
def test_shared_subtrees_are_checked_at_full_depth_before_commit(wrap, levels, parts):
    # Shortest path first, so an ordinary deepcopy only descends one segment.
    # 先访问最短的路径，使普通深复制每次只需深入一段。
    row, value = record(), "D"
    for index in range(parts):
        value = nest(value, levels, wrap)
        row["target" if index == parts - 1 else str(index)] = value
    episode = Episode(task(), max_steps=2)
    before = episode.result
    for _ in range(2):
        with pytest.raises(ValueError, match="invalid JSON"):
            episode.observe(row)
        assert episode.result is before and episode.trace().events == []
    assert episode.observe(record()).credited == (0,)


@pytest.mark.parametrize("shared", [False, True])
def test_deep_exportable_targets_still_compare_and_round_trip(shared):
    spec = task()
    wrap = lambda value: {"C": value}
    branch = nest("D", 210, wrap)
    row = record(target=nest(branch, 215, wrap))
    if shared:
        row = {"B": branch, **row}
    trace = replay(spec, [row, row], max_steps=2)
    assert trace.metrics.retry_count == 1
    payload = build_report_payload([trace], ReportContext("letters"))
    for indent in (None, 2):
        restored = parse_json(json.dumps(payload, indent=indent))["episodes"][0]["events"]
        again = replay(spec, restored, max_steps=2)
        assert again.success and again.metrics == trace.metrics


class SingleRead(Mapping):
    def __init__(self, fields, *, error=None):
        self.fields = fields
        self.reads = Counter()
        self.error = error

    def __getitem__(self, key):
        if key not in self.fields:
            raise KeyError(key)
        self.reads[key] += 1
        if key == self.error:
            raise ValueError("failed first read")
        if self.reads[key] > 1:
            if key == "type":
                return "D"
            raise AssertionError(f"read {key} twice")
        return self.fields[key]

    def __len__(self):
        return len(self.fields)

    def __iter__(self):
        return iter(self.fields)


def test_requirements_are_frozen_and_validated_from_the_same_single_read():
    detail = SingleRead({"C": "D"})
    requirement = SingleRead({"type": "A", "data": [detail, detail]})
    validation = SingleRead({"reference_paths": [[requirement]]})
    spec = TaskSpec.from_dict({"scenario_id": "letters", "validation": validation})
    for source in (validation, requirement, detail):
        assert source.reads == Counter(source.fields.keys())
    detail.fields["C"] = "B"
    row = record(data=[{"C": "D"}, {"C": "D"}])
    assert spec.references.replay([row]).success
    assert TaskSpec.from_dict(spec.to_dict()) == spec
    with pytest.raises(TypeError):
        spec.references.paths[0].required_events[0]["data"][0]["C"] = "B"


def test_cyclic_requirement_is_rejected_during_freezing():
    cycle = []
    cycle.append(cycle)
    with pytest.raises(ValueError, match="circular"):
        task(data=cycle)


@pytest.mark.parametrize("order", ["ordered", "unordered"])
@pytest.mark.parametrize("number", [None, 1])
def test_match_records_scores_and_returns_the_same_snapshot(order, number):
    refs = task(order, data={"B": "C"}).references
    detail = SingleRead({"B": "C"})
    source = SingleRead(record(data=detail, extra=[detail], step=number))
    rows, result = refs.match_records([source])
    assert result.success and result.goal_achieved and refs.replay(rows) == result
    assert rows == [record(data={"B": "C"}, extra=[{"B": "C"}], step=1)]
    assert source.reads == Counter(source.fields.keys()) and detail.reads == {"B": 1}


@pytest.mark.parametrize("entry", ["record", "advance"])
def test_snapshot_failure_never_changes_tracker_and_retry_reads_nested_mapping_once(entry):
    tracker = PathTracker(task(data={"B": "C"}).references)
    before = tracker.result()
    submit = getattr(tracker, entry)
    with pytest.raises(ValueError, match="failed first read"):
        submit(SingleRead(record(data={"B": "C"}, extra="D"), error="extra"))
    assert tracker.result() is before and tracker.record_count == tracker.last_step == 0
    detail = SingleRead({"B": "C"})
    submit(record(data=detail))
    assert tracker.result().success and tracker.result().goal_achieved
    assert tracker.record_count == tracker.last_step == 1 and detail.reads == {"B": 1}


@pytest.mark.parametrize("field", ["type", "failure_reason"])
@pytest.mark.parametrize("value", [(), ("B", "C"), ["B", "C"], {"B": "C"}])
def test_metric_labels_must_remain_hashable_after_json_round_trip(field, value):
    spec = task()
    episode = Episode(spec, max_steps=1)
    row = record(**{field: value})
    tracker = PathTracker(spec.references)
    for submit in (episode.append, tracker.record, tracker.advance):
        with pytest.raises(ValueError, match=f"Invalid evidence label for {field}"):
            submit(row)
    assert tracker.record_count == 0 and episode.trace().events == []
    assert episode.observe(record()).success


@pytest.mark.parametrize("value", [None, False, 0, 1.5, "B"])
def test_scalar_labels_and_ordinary_tuple_payloads_still_replay(value):
    spec = task()
    first = replay(spec, [record(type=value, failure_reason=value, data=("C", "D"))], max_steps=1)
    rows = parse_json(json.dumps(first.to_dict()))["events"]
    assert rows[0]["data"] == ["C", "D"]
    assert replay(spec, rows, max_steps=1).metrics == first.metrics
