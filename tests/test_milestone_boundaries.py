"""Milestone identity and result fields for offline letter sequences.

用字母序列检查离线结算的里程碑去重与结果字段。
"""

from copy import deepcopy
import json

import pytest

from pivotbench.benchmark import TaskSpec, replay
from pivotbench.envs.enterprise.episode import annotate_ordered_required_progress, finish_step
from pivotbench.envs.enterprise.reward import compute_step_reward
from pivotbench.score.metrics import runtime_counts


def event(**fields):
    return {"type": "A", "success": True, "verified": True, **fields}


def context(rules):
    return dict(raw_text="", scenario_id="letters", validation=rules, max_steps=4,
                events=[], config={}, discovered_hosts=set(), required_progress_state={},
                rewards_config=dict(milestones={"A": 2}, success=10), paid_milestones=set())


def settle(rows, rules):
    ctx = context(rules)
    results = [finish_step(row, current_step=i, **ctx) for i, row in enumerate(rows, 1)]
    return [step.reward.value for step in results], ctx


@pytest.mark.parametrize("rules", [
    {}, {"event_order": "ordered"}, {"allow_goal_only_success": False},
    {"event_order": "ordered", "allow_goal_only_success": False},
    {"memo": "letters"},
])
def test_pathless_explicit_defaults_preserve_type_and_target_rewards(rules):
    rewards, ctx = settle([event(target="X"), event(target="X"), event(target="Y")], rules)
    assert rewards == [2, 0, 2]
    assert ctx["paid_milestones"] == {"A:X", "A:Y"}


@pytest.mark.parametrize("first,second,distinct", [
    (None, "None", True), (1, "1", True), (1, True, True), (1, 1.0, False), (0, -0.0, False),
])
def test_pathless_targets_keep_json_identity(first, second, distinct):
    rewards, state = settle([event(target=first), event(target=second)], {})
    assert rewards == [2, 2 if distinct else 0]
    assert len(state["paid_milestones"]) == 1 + int(distinct)


@pytest.mark.parametrize("a,b,same", [
    ((1,), (1.0,), True), ((1,), [1], True), ((True,), [1], False),
    (("X", [1, -0.0]), ["X", [1.0, 0]], True), (True, 1, False), (False, 0, False),
])
def test_target_identity_agrees_on_payments_retries_and_attempts_after_json(a, b, same):
    data = [event(target=a), event(target=b)]
    for _ in range(2):
        ctx = context({})
        steps = [finish_step(row, current_step=i, **ctx) for i, row in enumerate(data, 1)]
        assert [s.reward.value for s in steps] == [2, 0 if same else 2]
        assert runtime_counts(ctx["events"])["retry_count"] == int(same)
        summary = steps[-1].observation.info["action_attempt_summary"]
        assert [item["attempts"] for item in summary] == ([2] if same else [1, 1])
        data = json.loads(json.dumps(ctx["events"]))


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("key", ["required_events", "reference_paths"])
def test_tracked_defaults_use_effective_policy_and_still_reject_real_changes(key, reverse):
    path = [{"type": c} for c in "AB"]
    neutral = {key: path if key == "required_events" else [path]}
    explicit = dict(neutral, event_order="ordered", allow_goal_only_success=False)
    first, second = (explicit, neutral) if reverse else (neutral, explicit)
    ctx = context(first)
    finish_step(event(), current_step=1, **ctx)
    ctx["validation"] = dict(second, event_order="unordered")
    with pytest.raises(ValueError, match="Scoring rules"):
        finish_step(event(type="B"), current_step=2, **ctx)
    ctx["validation"] = second
    assert finish_step(event(type="B"), current_step=2, **ctx).terminated


def test_versioned_path_still_requires_both_policy_fields_in_tracked_episode():
    validation = {"reference_paths": {"schema_version": "1.0.1", "paths": [[{"type": "A"}]]}}
    ctx = context(validation)
    with pytest.raises(ValueError, match="Versioned"):
        finish_step(event(), current_step=1, **ctx)
    assert not ctx["events"] and not ctx["paid_milestones"]


def test_pathless_keys_cannot_confuse_a_label_with_its_target():
    ctx = context({})
    ctx["rewards_config"]["milestones"]["A:B"] = 7
    assert finish_step(event(target="B:C"), current_step=1, **ctx).reward.value == 2
    assert finish_step(event(type="A:B", target="C"), current_step=2, **ctx).reward.value == 7
    assert finish_step(event(target="B:C"), current_step=3, **ctx).reward.value == 0


def test_pathless_explicit_defaults_can_alternate_without_resetting_progress():
    ctx = context({})
    for i, rules in enumerate(({}, {"event_order": "ordered"}, {"allow_goal_only_success": False}), 1):
        ctx["validation"] = rules
        step = finish_step(event(), current_step=i, **ctx)
        assert step.reward.value == (2 if i == 1 else 0)
    assert len(ctx["events"]) == 3 and ctx["paid_milestones"] == {"A:None"}


@pytest.mark.parametrize("rules", [
    {"event_order": "BACD"}, {"event_order": None}, {"allow_goal_only_success": "false"},
    {"allow_goal_only_success": 1},
])
def test_invalid_pathless_policy_does_not_pay_or_publish(rules):
    ctx = context(rules)
    row = event()
    with pytest.raises(ValueError, match=next(iter(rules))):
        finish_step(row, current_step=1, **ctx)
    with pytest.raises(ValueError, match=next(iter(rules))):
        compute_step_reward(row, False, config={}, rewards_config=ctx["rewards_config"],
                            paid_milestones=ctx["paid_milestones"], validation=rules)
    assert row == event() and not ctx["paid_milestones"] and not ctx["events"]
    assert not ctx["required_progress_state"]
    ctx["validation"] = {}
    assert finish_step(row, current_step=1, **ctx).reward.value == 2


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_imported_credits_never_split_a_pathless_payment(order):
    rules = {"required_events": [{"type": "A"}, {"type": "A"}], "event_order": order}
    spec = TaskSpec.from_dict({"scenario_id": "letters", "validation": {"required_events": rules["required_events"]}})
    spec = spec.with_scoring_policy(event_order=order)
    rows = json.loads(json.dumps(replay(spec, [event(), event()], max_steps=4).to_dict()))["events"]
    original = deepcopy(rows)
    assert [row["credited_event_id"] for row in rows] == ["default:0", "default:1"]
    rewards, pathless = settle(rows, {})
    assert rewards == [2, 0] and pathless["paid_milestones"] == {"A:None"}
    for row in pathless["events"]:
        assert not {"credited", "credited_event_id", "matched_required_event_index",
                    "completion_increased", "path_credits"}.intersection(row)
    rewards, with_path = settle(rows, rules)
    assert rewards == [2, 12] and with_path["paid_milestones"] == {"event:default:0", "event:default:1"}
    assert rows == original


def test_pathless_direct_annotation_and_reward_ignore_old_ids():
    row = event(credited=True, completion_increased=True, credited_event_id="old",
                matched_required_event_index=2, path_credits={"default": 2})
    paid = set()
    for source in (row, event(matched_required_event_index=3)):
        compute_step_reward(source, False, config={}, rewards_config={"milestones": {"A": 2}},
                            paid_milestones=paid, validation={})
    assert paid == {"A:None"}
    assert not annotate_ordered_required_progress(row, prior_events=[], progress_state={}, validation={})
    assert row == event(next_required_event_index=0, milestone_reward=2)


def test_pathless_batch_pays_once_and_keeps_reported_payments_separate():
    ctx = context({"event_order": "ordered"})
    rows = [event(credited_event_id=key, milestone_reward=value)
            for key, value in (("one", 4), ("two", 5), ("three", 6))]
    step = finish_step(rows[1], current_step=1, scoring_events=rows[:1], followups=rows[2:], **ctx)
    assert step.reward.value == step.reward.components["milestone"] == 2
    assert ctx["paid_milestones"] == {"A:None"}
    a, b, c = ctx["events"]
    assert a["milestone_reward"] == 2 and a["milestone_reward_history"] == [4]
    assert [r["reported_milestone_reward"] for r in (b, c)] == [5, 6]
    assert all("milestone_reward" not in r for r in (b, c))


@pytest.mark.parametrize("key", ["required_events", "reference_paths"])
def test_empty_path_declaration_cannot_fall_back_to_pathless_rewards(key):
    ctx = context({key: []})
    with pytest.raises(ValueError):
        finish_step(event(), current_step=1, **ctx)
    assert ctx["events"] == [] and not ctx["paid_milestones"] and not ctx["required_progress_state"]


@pytest.mark.parametrize("rules", [{}, {"required_events": [{"type": "A"}]}])
@pytest.mark.parametrize("eligible", [True, False])
def test_supplemental_fields_cannot_replace_settled_results(rules, eligible):
    ctx = context(rules)
    extras = dict(reward=19, event=event(type="B"), path_credits={"bad": 19}, success=19,
                  terminated=19, truncated=19, event_completion_rate=19, note="kept")
    components = dict(milestone=19, success=19, invalid_action=-1, other=3)
    step = finish_step(event(verified=eligible), current_step=1, info=extras,
                       reward_components=components, **ctx)
    success = bool(rules) and eligible
    assert step.info["event"] == ctx["events"][0] and step.info["note"] == "kept"
    for key in ("reward", "path_credits", "success", "terminated", "truncated", "event_completion_rate"):
        assert step.info[key] == step.observation.info[key]
    assert step.reward.value == step.info["reward"] == 2 * eligible + 10 * success - 1
    expected = dict(success=float(success), invalid_action=-1, other=3)
    if eligible:
        expected["milestone"] = 2
    assert step.reward.components == expected
    assert components["milestone"] == 19 and extras["reward"] == 19
