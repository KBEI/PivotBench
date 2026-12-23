"""Step-by-step accounting on synthetic, prevalidated events.

使用合成的已验证记录核对逐步计分和回放。
"""

from copy import deepcopy
from types import MappingProxyType

import pytest

from pivotbench.benchmark import TaskSpec, replay
from pivotbench.envs.enterprise.episode import (
    annotate_ordered_required_progress, finish_step, is_objective_event_success,
)
from pivotbench.envs.enterprise.reward import compute_step_reward


def replay_task(validation):
    paths = dict(validation)
    policy = {key: paths.pop(key) for key in ("event_order", "allow_goal_only_success") if key in paths}
    return TaskSpec.from_dict({"scenario_id": "letters", "validation": paths}).with_scoring_policy(**policy)


def run_steps(validation, records, *, milestones=None, paid_milestones=None, same_step=False):
    events = []
    records = [dict(record, success=True, verified=True) for record in records]
    decisions = [records] if same_step else [[record] for record in records]
    context = dict(raw_text="", scenario_id="letters", validation=validation, max_steps=len(decisions),
                   discovered_hosts=set(), events=events,
                   rewards_config={"success": 10, "milestones": milestones or {"A": 2}},
                   config={}, paid_milestones=paid_milestones if paid_milestones is not None else set(),
                   required_progress_state={})
    steps = []
    snapshots = []
    for step, (record, *followups) in enumerate(decisions, 1):
        steps.append(finish_step(record, followups=followups, current_step=step, **context))
        snapshots.append(deepcopy(steps[-1]))
    assert steps == snapshots
    spec = replay_task(validation)
    trace = replay(spec, events, max_steps=len(decisions))
    assert trace.success == steps[-1].terminated
    assert trace.metrics.event_completion_rate == steps[-1].info["event_completion_rate"]
    for live, replayed in zip(events, trace.events):
        for key in ("credited", "credited_event_id", "path_credits", "next_required_event_index"):
            assert live.get(key) == replayed.get(key)
        if validation.get("event_order") == "unordered":
            assert live.get("matched_required_event_index") == replayed.get("matched_required_event_index")
    return steps, trace


@pytest.mark.parametrize("order,goal,labels,expected,completion", [
    ("ordered", False, "ACBD", False, 0.5),
    ("ordered", True, "ACBD", True, 0.5),
    ("unordered", False, "ACBD", True, 1),
    ("unordered", True, "AD", True, 0.5),
])
def test_step_and_replay_agree(order, goal, labels, expected, completion):
    validation = {"event_order": order, "allow_goal_only_success": goal,
                  "required_events": [{"type": t} for t in "ABCD"]}
    steps, trace = run_steps(validation, [{"type": t} for t in labels])
    assert not any(step.terminated for step in steps[:-1])
    assert trace.success == expected and trace.metrics.event_completion_rate == completion
    assert sum(step.reward.value for step in steps) == 2 + 10 * expected
    if order == "unordered":
        assert all("next_required_event_index" not in event for event in trace.events)


def test_reassignment_pays_each_new_credit_once():
    validation = {"event_order": "unordered", "required_events": [
        {"type": "A", "event_id": "any"}, {"type": "A", "event_id": "specific", "value": 1},
    ]}
    paid = set()
    steps, trace = run_steps(validation, [{"type": "A", "value": 1}, {"type": "A", "value": 2}],
                             paid_milestones=paid)
    assert paid == {"event:any", "event:specific"}
    assert [step.info["event"]["credited_event_id"] for step in steps] == ["any", "any"]
    assert [event["credited_event_id"] for event in trace.events] == ["specific", "any"]
    assert [step.reward.value for step in steps] == [2, 12]


@pytest.mark.parametrize("labels", ["CABD", "CBAD"])
@pytest.mark.parametrize("milestones", [{"A": 2}, {"A": 2, "B": 9}])
@pytest.mark.parametrize("same_step", [False, True])
def test_path_switch_pays_for_evidence_assigned_to_new_requirement(labels, milestones, same_step):
    validation = {"event_order": "unordered", "reference_paths": [
        {"path_id": "p", "required_events": [{"type": "C"}, {"type": "C", "value": 3}]},
        {"path_id": "q", "required_events": [
            {"value": 1, "event_id": "first"}, {"type": "A", "event_id": "A"}, {"type": "D", "event_id": "D"},
        ]},
    ]}
    records = [{"type": label, "value": 1 if label in "AB" else 2} for label in labels]
    paid = set()
    steps, trace = run_steps(validation, records, milestones=milestones, paid_milestones=paid, same_step=same_step)
    assert trace.success and trace.metadata["selected_path_id"] == "q"
    assert {e["type"]: e["credited_event_id"] for e in trace.events if e["credited"]} == {
        "B": "first", "A": "A", "D": "D",
    }
    assert paid == {"event:A"}
    assert [step.reward.value for step in steps] == ([12] if same_step else [0, 0, 2, 10])
    assert [step.reward.components.get("milestone") for step in steps] == ([2] if same_step else [None, None, 2, None])
    if not same_step:
        assert steps[1].info["credited"] is False
        assert steps[2].info["event"]["milestone_reward"] == 2


@pytest.mark.parametrize("untyped", [None, "B", "C"])
def test_reassignment_chain_uses_type_at_newly_covered_position(untyped):
    validation = {"event_order": "unordered", "required_events": [
        {"left": True, "event_id": "first"}, {"middle": True, "event_id": "second"},
        {"right": True, "event_id": "third"},
    ]}
    # C takes A's place, A takes B's place, and B covers the new requirement.
    # C 接替 A，A 接替 B，最终由 B 满足新增要求。
    records = [{"type": "A", "left": True, "middle": True},
               {"type": "B", "middle": True, "right": True}, {"type": "C", "left": True}]
    if untyped:
        records["ABC".index(untyped)].pop("type")
    paid = set()
    steps, trace = run_steps(validation, records, milestones={"A": 2, "B": 9, "C": 5}, paid_milestones=paid)
    assert trace.success
    assert [e["credited_event_id"] for e in trace.events] == ["second", "third", "first"]
    assert [step.info["event"]["credited_event_id"] for step in steps] == ["first", "second", "first"]
    assert paid == ({"event:first"} if untyped == "B" else {"event:first", "event:second", "event:third"})
    assert [step.reward.value for step in steps] == ([2, 0, 10] if untyped == "B" else [2, 9, 19])


def test_rebuilt_progress_excludes_coverage_from_prior_records():
    validation = {"event_order": "unordered", "required_events": [
        {"value": 1, "event_id": "first"}, {"type": "A", "event_id": "second"},
    ]}
    events = [{"type": "A", "value": 1, "step": 1, "success": True, "verified": True}]
    state, paid = {}, set()
    step = finish_step({"type": "B", "value": 1, "success": True, "verified": True},
                       raw_text="", scenario_id="letters", current_step=2, max_steps=2,
                       validation=validation, discovered_hosts=set(), events=events, config={},
                       rewards_config={"success": 10, "milestones": {"A": 2, "B": 9}},
                       required_progress_state=state, paid_milestones=paid)
    assert step.terminated and step.reward.value == 12
    assert paid == {"event:second"} and state["new_credit_id"] == "second"
    assert [e["credited_event_id"] for e in events] == ["second", "first"]
    assert [e.get("milestone_reward") for e in events] == [None, 2]


def test_legacy_reward_call_accepts_explicit_credit_id():
    event = {"type": "A", "success": True, "verified": True, "credited_event_id": "first"}
    paid = {"event:first"}
    reward = compute_step_reward(event, False, rewards_config={"milestones": {"A": 2}},
                                 config={}, paid_milestones=paid, record_position=1, new_credit_id="second")
    assert reward == 2 and paid == {"event:first", "event:second"}


def test_unordered_shared_milestone_is_paid_once_across_paths():
    validation = {"event_order": "unordered", "reference_paths": [
        [{"type": t, "event_id": t} for t in "XBC"],
        [{"type": "X", "event_id": "X", "value": 2}, {"type": "D", "event_id": "D"}],
    ]}
    steps, trace = run_steps(validation, [{"type": "X", "value": 1}, {"type": "X", "value": 2}, {"type": "D"}],
                             milestones={"X": 2})
    assert [step.reward.value for step in steps] == [2, 0, 10]
    assert "milestone" not in steps[1].reward.components
    assert "milestone_reward" not in trace.events[1]


def test_unordered_path_switch_preserves_step_snapshot():
    validation = {"event_order": "unordered", "reference_paths": [
        [{"type": t} for t in path] for path in ("AB", "CD")
    ]}
    steps, trace = run_steps(validation, [{"type": t} for t in "ACD"])
    assert steps[0].info["event"]["credited"] is steps[0].info["credited"] is True
    assert steps[1].info["event"]["credited"] is steps[1].info["credited"] is False
    assert [event["credited"] for event in trace.events] == [False, True, True]


def test_nonselected_path_reassignment_updates_its_credits():
    validation = {"event_order": "unordered", "reference_paths": [
        [{"type": "A"}, {"type": "B"}],
        [{"type": "A"}, {"type": "A", "value": 1}, *({"type": t} for t in "CDE")],
    ]}
    steps, trace = run_steps(validation, [{"type": "A", "value": 1}, {"type": "A", "value": 2}])
    assert steps[0].info["path_credits"] == {"path_0": 0, "path_1": 0}
    assert trace.events[0]["path_credits"] == {"path_0": 0, "path_1": 1}
    assert [step.reward.value for step in steps] == [2, 0]


def test_unordered_misses_leave_history_untouched():
    validation = {"event_order": "unordered", "required_events": [{"type": t} for t in "AB"]}
    state, events = {}, []
    for kind in "AXXXX":
        event = {"type": kind, "success": True}
        prior_maps = [item["path_credits"] for item in events]
        annotate_ordered_required_progress(event, validation=validation, progress_state=state, prior_events=events)
        assert all(item["path_credits"] is previous for item, previous in zip(events, prior_maps))
        events.append(event)


@pytest.mark.parametrize("extra", ["scoring_events", "followups"])
def test_same_step_records_pay_once_per_new_requirement(extra):
    validation = {"event_order": "unordered", "required_events": [
        {"type": "A", "event_id": "any"}, {"type": "A", "event_id": "specific", "value": 1},
    ]}
    first, second = ({"type": "A", "value": v, "success": True, "verified": True} for v in (1, 2))
    event, additional = (second, first) if extra == "scoring_events" else (first, second)
    events, paid = [], set()
    step = finish_step(event, raw_text="", scenario_id="letters", current_step=1, max_steps=1,
                       validation=validation, discovered_hosts=set(), events=events,
                       rewards_config={"success": 10, "step": -1, "milestones": {"A": 2}},
                       config={}, paid_milestones=paid, **{extra: [additional]})
    trace = replay(replay_task(validation), events, max_steps=1)
    assert step.terminated is trace.success is True
    assert step.reward.value == 13 and step.reward.components["milestone"] == 4
    assert paid == {"event:any", "event:specific"}
    assert [e["credited_event_id"] for e in events] == [e["credited_event_id"] for e in trace.events]


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_auxiliary_records_do_not_change_step_cost_or_bypass_eligibility(order):
    validation = {"event_order": order, "required_events": [{"type": t} for t in "AB"]}
    events = []
    context = dict(raw_text="", scenario_id="letters", validation=validation, max_steps=2,
                   discovered_hosts=set(), events=events, config={}, paid_milestones=set(),
                   rewards_config={"step": -1, "success": 10, "milestones": {"B": 2}}, required_progress_state={})
    first = finish_step({"type": "A", "success": True}, current_step=1, **context,
                        followups=[{"type": "B", "success": True, "verified": False}])
    assert first.reward.value == -1 and not first.terminated
    second = finish_step({"type": "X", "success": True}, current_step=2, **context,
                         followups=[{"type": "B", "success": True}, {"type": "B", "success": True}])
    trace = replay(replay_task(validation), events, max_steps=2)
    assert second.terminated is trace.success is True
    assert second.reward.value == 11 and second.reward.components["milestone"] == 2
    assert [e["step"] for e in events] == [1, 1, 2, 2, 2]
    assert [bool(e.get("credited")) for e in events] == [e["credited"] for e in trace.events]


@pytest.mark.parametrize("extra", ["scoring_events", "followups", None])
def test_reusing_input_record_keeps_log_entries_independent(extra):
    validation = {"event_order": "unordered", "required_events": [{"type": t} for t in "AB"]}
    events = []
    context = dict(raw_text="", scenario_id="letters", validation=validation, max_steps=2, events=events,
                   discovered_hosts=set(), rewards_config={"milestones": {"A": 2}}, config={},
                   paid_milestones=set(), required_progress_state={})
    record = {"type": "A", "success": True, "data": {"value": 1}}
    if extra:
        step = finish_step(record, current_step=1, **context, **{extra: [record]})
        assert step.info["credited"] is (extra == "followups")
        assert step.reward.value == 2
    else:
        first = finish_step(record, current_step=1, **context)
        record["data"]["value"] = 2
        second = finish_step(record, current_step=2, **context)
        assert [first.reward.value, second.reward.value] == [2, 0]
    assert events[0] is not events[1]
    assert events[0]["data"]["value"] == 1
    assert [e["step"] for e in events] == [1, 1 if extra else 2]
    assert [e["credited"] for e in events] == [True, False]
    assert [e.get("milestone_reward") for e in events] == [2, None]
    trace = replay(replay_task(validation), events, max_steps=2)
    assert [e["credited"] for e in trace.events] == [True, False]


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_null_followup_step_uses_current_decision_budget(order):
    validation = {"event_order": order, "required_events": [{"type": t} for t in "AB"]}
    events = []
    step = finish_step({"type": "A", "success": True}, raw_text="", scenario_id="letters", current_step=1,
                       max_steps=1, validation=validation, discovered_hosts=set(), events=events,
                       rewards_config={"success": 10}, config={}, paid_milestones=set(),
                       followups=[{"type": "B", "success": True, "step": None}])
    assert [e["step"] for e in events] == [1, 1]
    trace = replay(replay_task(validation), events, max_steps=1)
    assert step.terminated is trace.success is True
    assert not step.truncated and step.reward.value == 10


def _batch_context(validation):
    return dict(raw_text="", scenario_id="letters", validation=validation, max_steps=3,
                discovered_hosts=set(), events=[], config={}, paid_milestones=set(),
                rewards_config={"step": -1, "success": 10, "milestones": {"A": 1, "B": 2}},
                required_progress_state={})


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_history_added_between_decisions_matches_replay_without_repaying_it(order):
    context = _batch_context({"event_order": order, "required_events": [{"type": t} for t in "ABC"]})
    finish_step({"type": "A", "success": True}, current_step=1, **context)
    context["events"].append({"type": "B", "step": 1, "success": True})
    step = finish_step({"type": "C", "success": True}, current_step=2, **context)
    assert step.terminated and step.info["event_completion_rate"] == 1
    assert step.reward.value == 9
    tracker = context["required_progress_state"]["tracker"]
    assert tracker.record_count == 3 and tracker.result().credited == (0, 1, 2)


def test_rebuilt_history_separates_aliased_records_before_annotation():
    context = _batch_context({"event_order": "unordered", "required_events": [{"type": t} for t in "AB"]})
    a = {"type": "A", "step": 1, "success": True}
    context["events"].extend([a, a])
    step = finish_step({"type": "B", "success": True}, current_step=2, **context)
    assert step.terminated and step.reward.value == 11
    assert [e["credited"] for e in context["events"]] == [True, False, True]
    assert "credited" not in a


def test_mutable_observation_fields_are_independent_of_evidence():
    context = _batch_context({"required_events": [{"type": "A", "message": {"A": ["B"]}}]})
    step = finish_step({"type": "A", "message": {"A": ["B"]}, "success": True}, current_step=1, **context)
    history = step.observation.info
    history["event_history"][0]["message"]["A"][0] = "C"
    assert history["recent_events"][0]["message"] == {"A": ["B"]}
    history["recent_events"][0]["message"]["A"].clear()
    assert context["events"][0]["message"] == step.info["event"]["message"] == {"A": ["B"]}


@pytest.mark.parametrize("bad", [{"success": "C"}, {"step": "C"}, {"milestones": {"A": 1, "B": "C"}},
                                 {"success": float("inf")}, {"milestones": {"B": float("nan")}}])
def test_malformed_reward_amounts_are_rejected_before_settlement(bad):
    context = _batch_context({"required_events": [{"type": t} for t in "AB"]})
    rewards = context["rewards_config"]
    context["rewards_config"] = {**rewards, **bad}
    records = [{"type": t, "success": True} for t in "AB"]
    with pytest.raises(ValueError):
        finish_step(records[0], followups=records[1:], current_step=1, **context)
    assert not context["events"] and not context["paid_milestones"] and not context["required_progress_state"]
    context["rewards_config"] = rewards
    step = finish_step(records[0], followups=records[1:], current_step=1, **context)
    assert step.terminated and step.reward.value == 12


@pytest.mark.parametrize("value", ["C", float("nan"), float("inf")])
def test_extra_reward_component_is_checked_before_payments(value):
    context = _batch_context({"required_events": [{"type": "A"}]})
    event = {"type": "A", "success": True}
    with pytest.raises(ValueError, match="reward amount"):
        finish_step(event, current_step=1, reward_components={"invalid_action": value}, **context)
    assert not context["events"] and not context["paid_milestones"] and not context["required_progress_state"]
    step = finish_step(event, current_step=1, reward_components={"invalid_action": -2}, **context)
    assert step.terminated and step.reward.value == 8


@pytest.mark.parametrize("position", [0, 1, 2])
@pytest.mark.parametrize("step", [0, 2, True, 1.0, "1"])
def test_invalid_step_rejects_entire_decision_before_first_credit(position, step):
    context = _batch_context({"required_events": [{"type": t} for t in "ABC"]})
    batch = [{"type": t, "success": True} for t in "ABC"]
    batch[position]["step"] = step
    original = deepcopy(batch)
    with pytest.raises(ValueError, match="step"):
        finish_step(batch[1], scoring_events=batch[:1], followups=batch[2:], current_step=1, **context)
    assert batch == original
    assert context["events"] == []
    assert context["required_progress_state"] == {}
    assert context["paid_milestones"] == set()


@pytest.mark.parametrize("invalid", [
    {"type": "C", "step": 1}, {"type": "C", "step": 3, "verified": False},
    {"type": []}, {"failure_reason": {}}, {"type": "C", "target": []}, None,
])
def test_rejected_batch_preserves_prior_assignments_and_can_be_retried(invalid):
    context = _batch_context({"event_order": "unordered", "required_events": [
        {"value": 1, "event_id": "first"}, {"type": "A", "event_id": "second"},
    ]})
    first = finish_step({"type": "A", "value": 1, "success": True}, current_step=1, **context)
    state = context["required_progress_state"]
    tracker = state["tracker"]
    snapshot = tracker.result()
    before = deepcopy(context["events"]), state.copy(), context["paid_milestones"].copy()
    second = {"type": "B", "value": 1, "success": True}
    with pytest.raises(ValueError):
        finish_step(second, current_step=2, followups=[invalid], **context)
    assert (context["events"], state, context["paid_milestones"]) == before
    assert tracker.result() is snapshot and tracker.record_count == tracker.last_step == 1
    retry = finish_step(second, current_step=2, **context)
    assert retry.terminated and retry.reward.value == 10
    assert first.info["event"]["credited_event_id"] == "first"
    assert [e["credited_event_id"] for e in context["events"]] == ["second", "first"]


def test_batch_checks_history_order_without_requiring_history_on_current_step():
    context = _batch_context({"required_events": [{"type": t} for t in "AB"]})
    history = [{"type": "reset", "step": 0}, {"type": "A", "step": 2, "success": True}]
    context["events"] = deepcopy(history)
    with pytest.raises(ValueError, match="step"):
        finish_step({"type": "B", "success": True}, current_step=1, **context)
    assert context["events"] == history
    assert context["required_progress_state"] == {}
    assert context["paid_milestones"] == set()
    result = finish_step({"type": "B", "step": None, "success": True}, current_step=3,
                         scoring_events=[{"type": "C", "step": 3}], followups=[{"type": "D"}], **context)
    assert result.terminated and result.reward.value == 11
    assert [e["step"] for e in context["events"]] == [0, 2, 3, 3, 3]


def test_pathless_history_allows_multiple_unnumbered_records_per_decision():
    context = _batch_context({})
    history = [{"type": t} for t in "ABC"]
    context["events"] = deepcopy(history)
    finish_step({"type": "D"}, current_step=2, **context)
    assert context["events"][:-1] == history
    assert context["events"][-1]["step"] == 2
    with pytest.raises(ValueError, match="step"):
        finish_step({"type": "A"}, current_step=1, **context)
    assert len(context["events"]) == 4


def test_pathless_batch_checks_only_records_used_in_the_summary():
    context = _batch_context({})
    primary = {"type": "A", "success": True}
    extra = {"type": "B", "target": []}
    with pytest.raises(ValueError):
        finish_step(primary, current_step=1, followups=[extra], **context)
    assert context["events"] == [] and context["paid_milestones"] == set()
    extra["verification_status"] = "unverified"
    result = finish_step(primary, current_step=1, followups=[extra], **context)
    assert len(context["events"]) == 2
    assert [e["type"] for e in result.observation.info["action_attempt_summary"]] == ["A"]


@pytest.mark.parametrize("validation", [{}, {"required_events": [{"type": "A"}]}])
def test_only_reset_uses_step_zero_and_all_new_records_share_the_decision(validation):
    context = _batch_context(validation)
    finish_step({"type": "reset", "step": None}, current_step=0, **context)
    assert context["events"][0]["step"] == 0
    for current, record, extra in [
        (0, {"type": "A"}, []),
        (True, {"type": "A", "step": 1}, []),
        (1, {"type": "A"}, [{"type": "B", "step": 2}]),
    ]:
        with pytest.raises(ValueError, match="step"):
            finish_step(record, current_step=current, followups=extra, **context)
    assert len(context["events"]) == 1 and not context["paid_milestones"]


def test_nested_read_only_evidence_is_detached_per_record_and_snapshot():
    validation = {"required_events": [{"type": "A", "data": {"items": [{"ok": True}]}}, {"type": "B"}]}
    task = TaskSpec.from_dict({"scenario_id": "letters", "validation": validation})
    context = _batch_context(validation)
    shared = {"value": 1}
    record = dict(task.references.paths[0].required_events[0], success=True,
                  extra=[MappingProxyType({"pair": (shared, False)})])
    result = finish_step(record, current_step=1, followups=[record], **context)
    first, second = context["events"]
    assert result.info["event_completion_rate"] == 0.5
    assert [first["credited"], second["credited"]] == [True, False]
    assert replay(task, context["events"], max_steps=3).metrics.event_completion_rate == 0.5
    shared["value"] = 2
    first["extra"][0]["pair"][0]["value"] = 3
    first["data"]["items"][0]["ok"] = False
    for saved in (second, result.info["event"]):
        assert isinstance(saved["extra"], list) and isinstance(saved["extra"][0]["pair"], tuple)
        assert saved["extra"][0]["pair"][0]["value"] == 1
        assert saved["extra"][0]["pair"][1] is False
        assert saved["data"]["items"][0]["ok"] is True
    assert record["data"]["items"][0]["ok"] is True and shared["value"] == 2
    assert "step" not in record and "credited" not in record


def test_ineligible_followup_cannot_supply_its_own_credit():
    validation = {"event_order": "unordered", "required_events": [{"type": t} for t in "AB"]}
    events = []
    stale = {"type": "B", "success": True, "verified": False, "credited": True, "credited_event_id": "B",
             "path_credits": {"default": 1}, "matched_required_event_index": 1, "milestone_reward": 9,
             "completion_increased": True}
    step = finish_step({"type": "A", "success": True}, raw_text="", scenario_id="letters", current_step=1,
                       max_steps=1, validation=validation, discovered_hosts=set(), events=events,
                       rewards_config={"milestones": {"B": 9}}, config={}, paid_milestones=set(), followups=[stale])
    assert not step.terminated and step.reward.value == 0
    assert events[1]["credited"] is False and events[1]["path_credits"] == {}
    assert not events[1].get("completion_increased")
    for key in ("credited_event_id", "matched_required_event_index", "milestone_reward"):
        assert key not in events[1]


def test_no_cached_state_does_not_turn_goal_only_into_full_credit():
    validation = {"allow_goal_only_success": True, "required_events": [{"type": t} for t in "ABCD"]}
    goal = {"type": "D", "success": True}
    assert not is_objective_event_success([goal], validation)
    goal["verified"] = True
    assert is_objective_event_success([goal], validation)
    step = finish_step(goal, raw_text="", scenario_id="letters", current_step=2, max_steps=2,
                       validation=validation, discovered_hosts=set(), events=[{"type": "A", "success": True}],
                       rewards_config={}, config={}, paid_milestones=set())
    assert step.terminated and not step.truncated
    assert step.info["event_completion_rate"] == 0.25


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_untyped_event_can_complete_path_without_type_bonus(order):
    validation = {"event_order": order, "required_events": [{"value": 7}]}
    steps, trace = run_steps(validation, [{"value": 7}])
    assert trace.success and trace.metadata["path_completed"]
    assert steps[0].reward.value == 10
    assert "milestone" not in steps[0].reward.components
