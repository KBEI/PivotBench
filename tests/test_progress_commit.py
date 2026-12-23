"""Atomic progress publication and prefix reuse on synthetic letter logs.

用字母序列检查计分提交和已校验前缀的复用。
"""

from collections import Counter
from copy import deepcopy

import pytest

from pivotbench.benchmark import TaskSpec, replay
from pivotbench.core.trace import annotate_trace
from pivotbench.envs.enterprise import _progress, episode


def event(letter, **fields):
    return dict(type=letter, success=True, verified=True, **fields)


def rules(order):
    if order is None:
        return {}
    return dict(required_events=[{"type": "A"}, {"type": "B"}], event_order=order)


def context(order):
    return dict(raw_text="", max_steps=64, scenario_id="letters", validation=rules(order),
                events=[], config={}, discovered_hosts=set(), objective_evidence=set(),
                paid_milestones=set(), required_progress_state={},
                rewards_config=dict(step=-1, success=10, milestones={"A": 1, "B": 2}))


def record(row, ctx):
    return episode.annotate_ordered_required_progress(
        row, validation=ctx["validation"], prior_events=ctx["events"],
        progress_state=ctx["required_progress_state"], max_steps=ctx["max_steps"],
    )


@pytest.mark.parametrize("order", ["ordered", "unordered", None])
@pytest.mark.parametrize("boundary", ["build_observation", "StepResult"])
def test_late_failure_keeps_the_original_state_and_retry_pays_once(monkeypatch, order, boundary):
    ctx = context(order)
    episode.finish_step(event("A"), current_step=1, **ctx)
    before = deepcopy(ctx["events"]), ctx["paid_milestones"].copy(), ctx["required_progress_state"].copy()

    def fail(*args, **kwargs):
        raise RuntimeError("late failure")

    def stage(row, config, first, second):
        first.add("C")
        second.add("D")

    with monkeypatch.context() as patch:
        patch.setattr(episode, "_apply_verified_read", stage)
        patch.setattr(episode, boundary, fail)
        with pytest.raises(RuntimeError, match="late failure"):
            episode.finish_step(event("B"), current_step=2, **ctx)
    assert not ctx["discovered_hosts"] and not ctx["objective_evidence"]
    assert (ctx["events"], ctx["paid_milestones"], ctx["required_progress_state"]) == before
    retry = episode.finish_step(event("B"), current_step=2, **ctx)
    assert retry.reward.value == (11 if order else 1)
    assert len(ctx["events"]) == len(ctx["paid_milestones"]) == 2


@pytest.mark.parametrize("order", ["ordered", "unordered", None])
def test_deep_visible_record_rejected_before_payment(order):
    ctx = context(order)
    value = "C"
    for _ in range(1100):
        value = [value]
    with pytest.raises(ValueError):
        episode.finish_step(event("A", message=value), current_step=1, **ctx)
    assert not ctx["events"] and not ctx["paid_milestones"] and not ctx["required_progress_state"]
    retry = episode.finish_step(event("A", message=["C"]), current_step=1, **ctx)
    assert retry.reward.components["milestone"] == 1


def test_direct_retry_with_unseen_prior_record_and_reassignment():
    ctx = context("unordered")
    ctx["validation"]["required_events"] = [{"value": 1}, {"type": "A"}]
    prior = event("A", value=1, step=1)
    ctx["events"].append(prior)
    row = event("B", value=1, step=0)
    with pytest.raises(ValueError, match="step"):
        record(row, ctx)
    assert ctx["required_progress_state"] == {} and ctx["events"][0] is prior
    assert "path_credits" not in prior and row == event("B", value=1, step=0)
    row["step"] = 2
    assert record(row, ctx)
    assert [r["matched_required_event_index"] for r in [*ctx["events"], row]] == [1, 0]


def test_direct_annotation_can_match_structured_conditions_without_grouping():
    ctx = context("ordered")
    ctx["validation"]["required_events"][0]["target"] = {"C": [1]}
    row = event("A", target={"C": [1]})
    assert not record(row, ctx)
    ctx["events"].append(row)
    assert record(event("B"), ctx)


@pytest.mark.parametrize("order", ["ordered", "unordered"])
@pytest.mark.parametrize("data", [["D"], {"D": "C"}])
def test_counter_annotations_replace_values_and_support_another_step(order, data):
    ctx = context(order)
    spec = TaskSpec.from_dict({"scenario_id": "letters", "validation": {
        "required_events": ctx["validation"]["required_events"],
    }}).with_scoring_policy(event_order=order)
    rows = [Counter(event(c, data=deepcopy(data))) for c in "AB"]
    for row in rows:
        record(row, ctx)
        ctx["events"].append(row)
    match = spec.references.replay(rows)
    assert match.success
    for _ in range(2):
        annotate_trace(rows, match)
        assert [(r["type"], r["data"]) for r in rows] == [("A", data), ("B", data)]
        assert all(r["success"] is True and r["credited"] is True for r in rows)
        assert replay(spec, rows, max_steps=2).success


@pytest.mark.parametrize("order", ["ordered", "unordered", None])
@pytest.mark.parametrize("change", ["replace", "nested", "flag", "rules", "discard"])
def test_reusing_inconsistent_progress_fails_and_retries_safely(order, change):
    ctx = context(order)
    episode.finish_step(event("A", data=[1]), current_step=1, **ctx)
    rows, paid, state = ctx["events"], ctx["paid_milestones"], ctx["required_progress_state"]
    original = deepcopy(rows)
    if change == "replace":
        rows[0] = event("D", step=1)
    elif change == "nested":
        rows[0]["data"][0] = True
    elif change == "flag":
        rows[0]["success"] = 1
    elif change == "rules":
        ctx["validation"]["required_events"] = [{"type": "C"}, {"type": "D"}]
    else:
        rows.clear()
    before = state.copy(), paid.copy(), deepcopy(rows)
    with pytest.raises(ValueError, match="evidence|rules"):
        episode.finish_step(event("B"), current_step=2, **ctx)
    assert (state, paid, rows) == before
    ctx["validation"] = rules(order)
    rows[:] = original
    retry = episode.finish_step(event("B"), current_step=2, **ctx)
    assert retry.reward.value == (11 if order else 1)


def test_pathless_unpaid_followup_preserves_imported_bonus_only():
    ctx = context(None)
    followup = event("B", milestone_reward=7)
    step = episode.finish_step(event("A"), current_step=1, followups=[followup], **ctx)
    assert step.reward.value == 0 and ctx["paid_milestones"] == {"A:None"}
    assert "milestone_reward" not in ctx["events"][-1]
    assert ctx["events"][-1]["reported_milestone_reward"] == followup["milestone_reward"] == 7


def test_history_comparison_preserves_types_at_every_shared_tuple_position():
    ctx = context("ordered")
    flags = (True,)
    episode.finish_step(event("A", first=flags, second=flags), current_step=1, **ctx)
    ctx["events"][0]["second"] = (1,)
    with pytest.raises(ValueError, match="evidence"):
        episode.finish_step(event("B"), current_step=2, **ctx)
    ctx["events"][0]["second"] = (True,)
    assert episode.finish_step(event("B"), current_step=2, **ctx).terminated


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_direct_annotation_of_a_nested_historical_value_keeps_the_original_log(order):
    ctx = context(order)
    first = event("A", data=[event("B")])
    assert not record(first, ctx)
    ctx["events"].append(first)
    nested = first["data"][0]
    assert record(nested, ctx)
    ctx["events"].append(nested)
    assert ctx["events"][0]["data"] == [event("B")]
    assert nested["credited"]
    assert record(event("C"), ctx)


def test_imported_credit_labels_can_also_contain_a_later_record():
    ctx = context("ordered")
    ctx["events"].append(event("D", path_credits={"C": event("A")}))
    row = event("C")
    assert not record(row, ctx)
    ctx["events"].append(row)
    nested = ctx["events"][0]["path_credits"]["C"]
    assert not record(nested, ctx)
    ctx["events"].append(nested)
    assert ctx["events"][0]["path_credits"]["C"] == event("A")
    assert record(event("B"), ctx)


def test_pathless_followup_credit_labels_are_untrusted_nested_data():
    ctx = context(None)
    followup = event("B", path_credits={"x": event("C")})
    episode.finish_step(event("A"), current_step=1, followups=[followup], **ctx)
    nested = ctx["events"][1]["path_credits"]["x"]
    assert not record(nested, ctx)
    ctx["events"].append(nested)
    assert ctx["events"][1]["path_credits"]["x"] == event("C")
    assert not record(event("D"), ctx)


def test_pathless_history_only_copies_and_validates_new_evidence(monkeypatch):
    ctx = context(None)
    checks, copies = [], []
    original, checked = episode.copy_record, episode._checked_record_step

    def count(row, **kw):
        if "data" in row:
            copies.append(row["step"])
        return original(row, **kw)

    def check(row, previous, **kwargs):
        checks.append(row["step"])
        return checked(row, previous, **kwargs)

    monkeypatch.setattr(episode, "copy_record", count)
    monkeypatch.setattr(_progress, "copy_record", count)
    monkeypatch.setattr(episode, "_checked_record_step", check)
    for i in range(1, 41):
        episode.finish_step(event("A", step=i, data={"B": list(range(64))}), current_step=i, **ctx)
        if i == 20:
            ctx["events"].append(event("C", step=i))
    assert checks == [*range(1, 21), 20, *range(21, 41)]
    assert len(copies) <= 3 * 40
    assert len(ctx["events"]) == 41


@pytest.mark.parametrize("order", ["ordered", "unordered"])
@pytest.mark.parametrize("boundary", ["credit", "goal", "budget", "settle"])
def test_direct_misses_check_the_whole_log_before_a_result_or_settlement(monkeypatch, order, boundary):
    ctx = context(order)
    checks = []
    original = _progress._Checkpoint.check_prefix

    def check(self, events, **kwargs):
        if not kwargs.get("tail_only"):
            checks.append(len(events))
        return original(self, events, **kwargs)

    monkeypatch.setattr(_progress._Checkpoint, "check_prefix", check)
    for _ in range(40):
        row = event("D")
        assert not record(row, ctx)
        ctx["events"].append(row)
    assert not checks
    ctx["events"][0]["type"] = "C"
    row = {"credit": event("A"), "goal": event("B"), "budget": event("D", step=64),
           "settle": event("D")}[boundary]
    before = deepcopy(row)
    state = ctx["required_progress_state"]
    tracker = state["tracker"]

    def submit():
        if boundary == "settle":
            episode.finish_step(row, current_step=41, **ctx)
        else:
            record(row, ctx)

    with pytest.raises(ValueError, match="evidence"):
        submit()
    assert checks == [40] and tracker is state["tracker"] and tracker.record_count == 40
    assert not ctx["paid_milestones"] and len(ctx["events"]) == 40 and row == before
    ctx["events"][0]["type"] = "D"
    submit()
    assert state["tracker"].record_count == 41
