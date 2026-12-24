"""Regression cases for imported payments, budget consistency and isolated evidence.

用字母日志检查重结算、预算一致性及逐位置证据隔离。
"""

from copy import deepcopy
import json

import pytest

from pivotbench.benchmark import TaskSpec, replay
from pivotbench.core.trace import annotate_trace, assemble_trace
from pivotbench.envs.enterprise.episode import annotate_ordered_required_progress, finish_step
from pivotbench.envs.enterprise.reward import compute_step_reward


def event(letter, **data):
    return {"type": letter, "success": True, "verified": True, **data}


def settings(order="ordered", labels="AB"):
    return dict(event_order=order, required_events=[{"type": c} for c in labels])


def task(rules):
    raw = dict(rules)
    order = raw.pop("event_order", None)
    return TaskSpec.from_dict({"scenario_id": "letters", "validation": raw}).with_scoring_policy(event_order=order)


def context(rules):
    return dict(raw_text="", max_steps=4, scenario_id="letters", validation=rules, events=[], config={},
                discovered_hosts=set(), paid_milestones=set(), required_progress_state={},
                rewards_config=dict(step=-1, success=10, milestones=dict(A=1, B=2)))


def assert_pristine(ctx):
    assert ctx["events"] == [] and not ctx["paid_milestones"] and not ctx["required_progress_state"]


def test_verified_info_snapshots_only_the_settled_prefix_by_position():
    ctx = context(settings(labels="AA"))
    row = event("A", detail={"value": 1})
    inputs = [row, row]
    step = finish_step(event("B"), current_step=1, scoring_events=inputs, followups=[event("C")],
                       info={"verified_events": inputs}, **ctx)
    first, second = step.info["verified_events"]
    assert [first, second] == ctx["events"][:2]
    assert first["credited"] and second["credited"]
    assert first["credited_event_id"] != second["credited_event_id"]
    assert "credited" not in row
    first["detail"]["value"] = 2
    assert row["detail"]["value"] == second["detail"]["value"] == ctx["events"][0]["detail"]["value"] == 1
    ctx["events"][1]["credited"] = False
    assert second["credited"]


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_import_settle_and_replay_repeatedly(order):
    rules = settings(order)
    spec = task(rules)
    row = replay(spec, [event("A", milestone_reward=3)], max_steps=4).events[0]
    history = [3]
    for value in (1, 1, 0, 2):
        original = deepcopy(row)
        ctx = context(rules)
        ctx["rewards_config"]["milestones"]["A"] = value
        result = finish_step(row, current_step=1, **ctx)
        assert row == original and result.reward.value == value - 1
        assert ctx["events"][0]["milestone_reward_history"] == history
        assert "reported_milestone_reward" not in ctx["events"][0]
        trace = replay(spec, json.loads(json.dumps(ctx["events"])), max_steps=4)
        assert trace.total_reward == 0 and trace.metrics.event_completion_rate == 0.5
        row = trace.events[0]
        assert row["reported_milestone_reward"] == value and row["milestone_reward_history"] == history
        history.append(value)


def test_no_payment_retains_history_and_a_conflict_rejects_the_batch():
    ctx = context(settings())
    row = event("B", reported_milestone_reward=4)
    with pytest.raises(ValueError, match="reported_milestone_reward"):
        finish_step(event("A"), followups=[dict(row, milestone_reward=8)], current_step=1, **ctx)
    assert_pristine(ctx)
    result = finish_step(row, current_step=1, **ctx)
    assert result.reward.value == -1
    assert result.info["event"]["reported_milestone_reward"] == 4
    assert "milestone_reward" not in result.info["event"]


def test_history_must_not_overwrite_a_custom_scalar_or_become_a_condition():
    ctx = context(settings())
    with pytest.raises(ValueError, match="milestone_reward_history"):
        finish_step(event("A", reported_milestone_reward=4, milestone_reward_history="A"), current_step=1, **ctx)
    assert_pristine(ctx)
    with pytest.raises(ValueError, match="generated"):
        task(dict(required_events=[dict(type="A", milestone_reward_history=[4])]))


@pytest.mark.parametrize("extra", [
    {"milestone_reward": 3, "reported_milestone_reward": 4},
    {"milestone_reward_history": "X"}, {"milestone_reward": float("nan")},
    {"milestone_reward_history": [float("inf")]},
])
def test_invalid_payment_fields_rejected_in_imported_history_and_unscored_rows(extra):
    ctx = context(settings())
    row = event("A", step=1, **extra)
    ctx["events"].append(row)
    with pytest.raises(ValueError):
        finish_step(event("B"), current_step=2, **ctx)
    assert ctx["events"] == [row] and not ctx["paid_milestones"] and not ctx["required_progress_state"]
    ctx = context({})
    with pytest.raises(ValueError):
        finish_step(event("B"), followups=[row], current_step=1, **ctx)
    assert_pristine(ctx)
    with pytest.raises(ValueError):
        replay(task(settings()), [row], max_steps=2)


def test_imported_payment_must_fit_the_interpreters_json_integer_limit():
    ctx = context(settings())
    row = event("A", milestone_reward=10 ** 5000)
    try:
        json.dumps(row)
    except ValueError:
        with pytest.raises(ValueError):
            finish_step(row, current_step=1, **ctx)
        assert_pristine(ctx)
    else:
        finish_step(row, current_step=1, **ctx)
        assert json.dumps(ctx["events"])


@pytest.mark.parametrize("limit", [None, True, 0, -1, 1.0, "1"])
@pytest.mark.parametrize("rules", [settings(), {}])
def test_invalid_budget_never_starts_a_settlement(limit, rules):
    ctx = context(rules)
    ctx["max_steps"] = limit
    with pytest.raises(ValueError, match="max_steps"):
        finish_step(event("A"), current_step=1, **ctx)
    assert_pristine(ctx)


def test_pathless_settlement_also_has_a_fixed_budget_and_rejects_late_payments():
    ctx = context({})
    ctx["max_steps"] = 2
    finish_step(event("A"), current_step=1, **ctx)
    before = deepcopy(ctx["events"]), ctx["paid_milestones"].copy()
    for limit, number in [(4, 2), (1, 2), (2, 3)]:
        ctx["max_steps"] = limit
        with pytest.raises(ValueError, match="max_steps"):
            finish_step(event("B"), current_step=number, **ctx)
        assert (ctx["events"], ctx["paid_milestones"]) == before
    assert finish_step(event("B"), current_step=2, **ctx).reward.value == 1


@pytest.mark.parametrize("order", ["ordered", "unordered"])
@pytest.mark.parametrize("new_limit", [1, 5])
def test_changed_budget_rejected_before_advancing_and_retry_is_safe(order, new_limit):
    ctx = context(settings(order))
    finish_step(event("A"), current_step=1, **ctx)
    tracker = ctx["required_progress_state"]["tracker"]
    snapshot = tracker.result()
    previous = deepcopy(ctx["events"]), set(ctx["paid_milestones"])
    ctx["max_steps"] = new_limit
    with pytest.raises(ValueError, match="max_steps"):
        finish_step(event("B"), current_step=2, **ctx)
    assert previous == (ctx["events"], ctx["paid_milestones"])
    assert ctx["required_progress_state"]["tracker"].result() is snapshot
    ctx["max_steps"] = 4
    step = finish_step(event("B"), current_step=2, **ctx)
    assert step.terminated and step.reward.value == 11


@pytest.mark.parametrize("order", ["ordered", "unordered"])
@pytest.mark.parametrize("limits", [(2, 1), (1, 2)])
@pytest.mark.parametrize("numbered", [True, False])
def test_precomputed_match_needs_the_same_measured_prefix(order, limits, numbered):
    rows = [event(c, **({"step": i} if numbered else {})) for i, c in enumerate("AB", 1)]
    spec = task(settings(order))
    before = deepcopy(rows)
    matched = spec.references.replay(rows, max_steps=limits[0])
    with pytest.raises(ValueError, match="budget|max_steps"):
        assemble_trace(scenario_id="letters", seed=1, events=rows, match=matched, steps=2,
                       max_steps=limits[1], metadata={}, summarize=lambda _: {})
    assert rows == before


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_alias_in_nested_condition_survives_reannotation(order):
    a = event("A")
    rows = [a, event("B", data=[a])]
    rules = settings(order)
    rules["required_events"][1]["data"] = [deepcopy(a)]
    spec = task(rules)
    match = spec.references.replay(rows)
    assert match.success
    for _ in range(2):
        annotate_trace(rows, match)
        assert "credited" not in rows[1]["data"][0]
        assert spec.references.replay(rows).success


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_reused_incremental_input_cannot_clear_an_earlier_credit(order):
    state, rows, a = {}, [], event("A")
    for _ in range(2):
        annotate_ordered_required_progress(a, validation=settings(order, "A"), progress_state=state, prior_events=rows)
        rows.append(a)
    assert rows[0] is not rows[1]
    assert [r["credited"] for r in rows] == [True, False]
    assert state["tracker"].result().credited == (0,)


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_incremental_evidence_does_not_retain_a_future_record_by_reference(order):
    b = event("B")
    a = event("A", data=[b])
    rules = settings(order)
    rules["required_events"][0]["data"] = [deepcopy(b)]
    state, rows = {}, []
    for row in (a, b):
        annotate_ordered_required_progress(row, validation=rules, progress_state=state, prior_events=rows)
        rows.append(row)
    assert rows[0]["data"][0] is not b
    assert state["tracker"].result().success
    assert replay(task(rules), rows, max_steps=4).success


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_imported_history_is_detached_from_callers_and_other_positions(order):
    rules = settings(order)
    rules["required_events"][0]["data"] = {"C": [1]}
    ctx = context(rules)
    a = event("A", data={"C": [1]}, step=1)
    ctx["events"].extend([a, a])
    assert finish_step(event("B"), current_step=2, **ctx).terminated
    a["data"]["C"].clear()
    first, second = ctx["events"][:2]
    assert first["data"] is not second["data"]
    assert replay(task(rules), ctx["events"], max_steps=4).success


@pytest.mark.parametrize("order", ["ordered", "unordered"])
@pytest.mark.parametrize("cause", ["bonus", "total", "component"])
def test_nonfinite_aggregate_rejects_the_whole_decision(order, cause):
    ctx = context(settings(order))
    amounts = dict(step=-1, success=0, milestones={"A": 1e308, "B": 1e308})
    if cause == "total":
        amounts.update(success=1e308, milestones={"A": 1e308})
    if cause == "component":
        amounts.update(milestones={"A": 1e308})
        ctx["reward_components"] = {"invalid_action": 1e308}
    original = ctx["rewards_config"]
    ctx["rewards_config"] = amounts
    with pytest.raises(ValueError, match="finite"):
        finish_step(event("B"), scoring_events=[event("A")], current_step=1, **ctx)
    assert_pristine(ctx)
    ctx["rewards_config"] = original
    ctx.pop("reward_components", None)
    retry = finish_step(event("B"), scoring_events=[event("A")], current_step=1, **ctx)
    assert retry.terminated and retry.reward.value == 12


def test_rejected_reassignment_does_not_change_existing_credit_or_payment():
    rules = dict(event_order="unordered", required_events=[
        {"value": 1, "event_id": "first"}, {"type": "A", "event_id": "second"}])
    ctx = context(rules)
    finish_step(event("A", value=1), current_step=1, **ctx)
    tracker = ctx["required_progress_state"]["tracker"]
    snapshot = tracker.result()
    before = deepcopy(ctx["events"]), ctx["paid_milestones"].copy()
    ctx["rewards_config"] = dict(milestones={"A": 1e308}, success=1e308)
    with pytest.raises(ValueError, match="finite"):
        finish_step(event("B", value=1), current_step=2, **ctx)
    assert (ctx["events"], ctx["paid_milestones"]) == before
    assert ctx["required_progress_state"]["tracker"].result() is snapshot
    ctx["rewards_config"] = dict(milestones={"A": 2}, success=10)
    assert finish_step(event("B", value=1), current_step=2, **ctx).reward.value == 12


def test_standalone_overflow_does_not_consume_the_milestone():
    paid, row = set(), event("A")
    with pytest.raises(ValueError, match="finite"):
        compute_step_reward(row, True, rewards_config=dict(success=1e308, milestones={"A": 1e308}),
                            config={}, paid_milestones=paid)
    assert not paid and row == event("A")
