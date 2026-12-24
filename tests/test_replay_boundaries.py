"""Keep replay snapshots and credits independent of input length and object identity.

核对回放的快照构建次数和共享记录的逐位置标注。
"""

from collections.abc import Mapping
import json
from types import MappingProxyType

import pytest

from pivotbench.benchmark import Episode, MatchResult, TaskSpec, evaluate_suite, replay
from pivotbench.core.trace import annotate_trace, project_credits
from pivotbench.suite import BenchmarkSuite
from pivotbench.suite.evaluation import evaluate_stream


def letters(size=1, **options):
    requirements = [{"type": "A", "event_id": f"A{i}"} for i in range(size)]
    return TaskSpec.from_dict({
        "scenario_id": "letters",
        "validation": {"required_events": requirements},
    }).with_scoring_policy(**options)


@pytest.mark.parametrize("entry", ["replay", "suite", "stream"])
def test_final_only_consumers_validate_one_complete_snapshot(monkeypatch, entry):
    size = 512
    task = letters(size)
    seen = []
    original = MatchResult.__post_init__

    def count_positions(self):
        seen.append(sum(map(len, self.positions)))
        original(self)

    monkeypatch.setattr(MatchResult, "__post_init__", count_positions)
    records = ({"type": "A", "success": True} for _ in range(size))
    suite = BenchmarkSuite.from_dict({
        "suite_id": "trial", "scenarios": ["letters"], "seeds": [7], "max_steps": size,
    })

    def load(item, seed):
        return task

    def messages():
        for event in records:
            yield dict(kind="event", scenario_id="letters", seed=7, event=event)
        yield dict(kind="end", scenario_id="letters", seed=7)

    if entry == "replay":
        trace = replay(task, records, max_steps=size, seed=7)
    elif entry == "suite":
        trace, = evaluate_suite(suite, lambda *_: records, task_loader=load)
    else:
        trace, = evaluate_stream(suite, messages(), task_loader=load)
    assert trace.success and len(trace.events) == size
    assert seen == [size]


def test_append_and_observe_share_validation_and_keep_old_snapshots():
    episode = Episode(letters(2), max_steps=2)
    event = {"type": "A", "success": True}
    first = episode.observe(event)
    with pytest.raises(ValueError, match="boolean"):
        episode.append(dict(event, verified=1))
    with pytest.raises(ValueError, match="circular"):
        episode.append(dict(event, data=cycle()))
    assert episode.result is first
    assert episode.append(event) is None
    assert episode.result.success and first.completion == 0.5
    episode.append(event)
    trace = episode.trace()
    assert [e["credited"] for e in trace.events] == [True, True, False]
    assert trace.measured_event_count == 2


def cycle():
    items = []
    items.append(items)
    return items


def test_read_only_evidence_is_detached_at_each_observation():
    values = [1]
    detail = MappingProxyType({"values": values})
    event = MappingProxyType({"type": "A", "success": True, "data": [(detail,)]})
    episode = Episode(letters(2), max_steps=2)
    assert episode.observe(event).completion == 0.5
    values.append(2)
    assert episode.observe(event).success
    values.clear()
    rows = json.loads(json.dumps(episode.trace().to_dict()))["events"]
    assert [row["data"][0][0]["values"] for row in rows] == [[1], [1, 2]]
    assert "step" not in event


class ChangingValues(Mapping):
    def __init__(self, fields, later):
        self.fields = fields
        self.later = later
        self.reads = dict.fromkeys(fields, 0)

    def __iter__(self):
        return iter(self.fields)

    def __len__(self):
        return len(self.fields)

    def __getitem__(self, key):
        self.reads[key] += 1
        return self.fields[key] if self.reads[key] == 1 else self.later


@pytest.mark.parametrize("later", ["D", float("nan")])
def test_replay_validates_and_scores_a_single_read_of_each_field(later):
    spec = TaskSpec.from_dict({"scenario_id": "letters", "validation": {
        "required_events": [{"type": "A", "data": "C"}],
    }})
    nested = ChangingValues({"self_reported_events_credit": False, "B": "C"}, later)
    source = ChangingValues({
        "type": "A", "success": True, "verified": True, "blocked": False,
        "blocked_by_defense": False, "data": "C", "tool_stats": nested, "extra": [(nested,)],
    }, later)
    trace = replay(spec, [source], max_steps=1)
    assert trace.success
    for mapping in source, nested:
        assert set(mapping.reads.values()) == {1}
    row, = json.loads(json.dumps(trace.to_dict(), allow_nan=False))["events"]
    assert row["data"] == "C" and row["extra"] == [[nested.fields]]


@pytest.mark.parametrize("bad, error", [
    ({"verified": 1}, "boolean"),
    ({"self_reported_events_credit": True}, "Unverified source"),
    ({"tool_stats": {"self_reported_events_credit": True}}, "Unverified source"),
    ({"data": float("nan")}, "invalid JSON"),
    ({"data": cycle()}, "circular"),
    ({"data": iter("C")}, "invalid JSON"),
])
def test_replay_rejects_invalid_first_read_without_advancing(bad, error):
    episode = Episode(letters(), max_steps=1)
    before = episode.result
    source = ChangingValues({"type": "A", "success": True, **bad}, False)
    with pytest.raises(ValueError, match=error):
        episode.append(source)
    assert max(source.reads.values()) == 1
    assert episode.result is before and not episode.trace().events
    assert episode.observe({"type": "A", "success": True}).credited == (0,)


@pytest.mark.parametrize("wrap", [lambda v: {"C": v}, lambda v: [v], lambda v: (v,)])
def test_unexportable_nesting_is_rejected_before_observation(wrap):
    episode = Episode(letters(), max_steps=1)
    event = {"type": "A", "success": True}
    data = "D"
    for _ in range(550):
        data = wrap(data)
    with pytest.raises(ValueError, match="invalid JSON"):
        episode.observe(dict(event, data=data))
    assert episode.result.measured_count == 0 and not episode.trace().events
    data = "D"
    for _ in range(260):
        data = wrap(data)
    assert episode.observe(dict(event, data=data, extra=[data])).success
    assert json.dumps(episode.trace().to_dict(), allow_nan=False)


def test_integer_export_limit_is_checked_before_observation():
    event = {"type": "A", "success": True, "data": 10**5000}
    episode = Episode(letters(), max_steps=1)
    try:
        json.dumps(event)
    except ValueError:
        with pytest.raises(ValueError, match="invalid JSON"):
            episode.observe(event)
        assert not episode.trace().events
    else:
        assert episode.observe(event).success
        assert json.dumps(episode.trace().to_dict(), allow_nan=False)


class GeneratedValues(Mapping):
    def __iter__(self):
        return iter("ABCD")

    def __len__(self):
        return 4

    def __getitem__(self, key):
        if key not in "ABCD":
            raise KeyError(key)
        return MappingProxyType({"value": key})


@pytest.mark.parametrize("expected", ["A", "C"])
def test_temporary_mapping_values_do_not_reuse_another_fields_copy(expected):
    values = GeneratedValues()
    required = {key: dict(value) for key, value in values.items()}
    required["C"]["value"] = expected
    spec = TaskSpec.from_dict({"scenario_id": "letters", "validation": {
        "required_events": [{"type": "A", "data": required}],
    }})
    record = {"type": "A", "success": True, "data": values}
    result = replay(spec, [record], max_steps=1)
    assert result.events[0]["data"] == dict(values)
    assert result.success == (expected == "C")


@pytest.mark.parametrize("order", ["ordered", "unordered"])
@pytest.mark.parametrize("project", [project_credits, annotate_trace])
def test_credit_annotations_are_per_position_even_when_a_dict_is_reused(order, project):
    event = {"type": "A", "success": True}
    tail = {"type": "B", "success": True}
    events = [event, event, tail]
    match = letters(event_order=order).references.replay(events)
    project(events, match)
    assert [e["credited"] for e in events] == [True, False, False]
    assert [e.get("matched_required_event_index") for e in events] == [0, None, None]
    assert events[0]["path_credits"] == {match.path.path_id: 0}
    assert events[1]["path_credits"] == {}
    assert events[2] is tail
    assert "credited" not in event
    if order == "ordered":
        assert [e["next_required_event_index"] for e in events] == [1, 1, 1]
    project(events, match)
    assert sum(e["credited"] for e in events) == 1


def test_invalid_match_cannot_even_replace_shared_records():
    row = {"type": "B", "success": True}
    events = [row, row]
    match = letters().references.replay([dict(row, type="A")])
    with pytest.raises(ValueError, match="does not match"):
        annotate_trace(events, match)
    assert events[0] is events[1] is row and "credited" not in row
