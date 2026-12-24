"""Partial replay policies must agree across evaluation, reporting and snapshots.

核对各层回放计分配置、实际结果与冻结快照的一致性。
"""

from contextlib import nullcontext
from copy import deepcopy
from dataclasses import replace
from itertools import product
import pickle

import pytest
import yaml

from pivotbench.benchmark import (
    BenchmarkSuite, CatalogSuite, Episode, ResourceCatalog, ScenarioSpec, TaskSpec, evaluate_stream,
    evaluate_suite, iter_tasks, load_scenario, load_suite, load_suite_file, load_task, replay,
)
from pivotbench.core.exceptions import ConfigError
from pivotbench.suite import freeze_suite_instances, generate_instance_manifest


def letters(required="ABCD", **policy):
    return TaskSpec.from_dict({
        "scenario_id": "letters", "metadata": {"family_id": "demo"},
        "validation": {"required_events": [{"type": key} for key in required]},
    }).with_scoring_policy(**policy)


def log(sequence="ACBD"):
    return [{"type": key, "success": True, "verified": True} for key in sequence]


def unit(**policy):
    return BenchmarkSuite.from_dict({"suite_id": "test", "interface": "replay",
                                     "validation": policy, "scenarios": ["example.yaml"]})


@pytest.mark.parametrize("catalog", [False, True])
def test_restore_previous_suite_slots_and_roundtrip_overrides(catalog):
    # These are the 1.0.0 field positions, including the final subclass slot.
    # 保留 1.0.0 的原始字段顺序，包含子类追加的最后一项。
    suite_type = CatalogSuite if catalog else BenchmarkSuite
    state = ["test", unit().scenarios, (0,), 20, {}, {}, None, "replay", "1.0.0", None, None, None, None]
    if catalog:
        state.append({"files": ResourceCatalog.from_dict({"source_id": "local", "assets": {"a": {"version": "1"}}})})
    restored = suite_type.__new__(suite_type)
    restored.__setstate__(state)
    assert restored.validation == {}
    if catalog:
        assert restored.resource_catalogs == state[-1]
    assert not evaluate_suite(restored, lambda *_: log(), task_loader=lambda *_: letters())[0].success
    trial = restored.with_scoring_policy(event_order="unordered", allow_goal_only_success=False)
    for suite in (restored, trial):
        assert deepcopy(suite) == pickle.loads(pickle.dumps(suite)) == suite
    assert trial.validation == {"event_order": "unordered", "allow_goal_only_success": False}


def test_independent_precedence_matrix():
    # Four previously bound tasks must yield identical scores over 81 suite/call combinations.
    # 对照四份曾绑定不同规则的任务，81 种套件和调用参数组合都应与旧绑定无关。
    orders = (None, "ordered", "unordered")
    goals = (None, False, True)
    for order, goal in product(orders[1:], goals[1:]):
        original = letters(event_order=order, allow_goal_only_success=goal)
        snapshot = original.to_dict()
        for so, sg in product(orders, goals):
            settings = {k: v for k, v in (("event_order", so), ("allow_goal_only_success", sg)) if v is not None}
            suite = unit(**settings)
            for ro, rg in product(orders, goals):
                expected_order = ro or so or "ordered"
                expected_goal = next(x for x in (rg, sg, False) if x is not None)
                warn = (ro is None and so is None and order == "unordered") or (rg is None and sg is None and goal)
                with pytest.warns(UserWarning, match="preconfigured") if warn else nullcontext():
                    [trace] = evaluate_suite(suite, lambda *_: log(), task_loader=lambda *_: original,
                                             event_order=ro, allow_goal_only_success=rg)
                row = trace.to_dict()
                assert (row["event_order"], row["allow_goal_only_success"]) == (expected_order, expected_goal)
                complete = expected_order == "unordered"
                assert row["success"] is (complete or expected_goal)
                assert row["metrics"]["event_completion_rate"] == (1 if complete else 0.5)
                assert [record["type"] for record in row["events"]] == list("ACBD")
                assert suite.validation == settings
        assert original.to_dict() == snapshot


def test_reference_overlay_and_script_override(tmp_path):
    (tmp_path / "sources").mkdir()
    (tmp_path / "suites").mkdir()
    identity = {"scenario_set_id": "letters", "version": "1.0.0"}
    docs = {
        "manifest": {"schema": "pivotbench.scenario-set/v1", **identity, "suite_paths": "scenario_set",
                     "directories": {"scenarios": "sources", "suites": "suites"}},
        "sources/example": letters().to_dict(),
        "suites/base": {"suite_id": "letters", "interface": "replay", "scenarios": ["sources/example.yaml"],
                        "validation": {"event_order": "unordered", "allow_goal_only_success": True}},
        "selection": {"suite": "base", "scenario_set": identity, "validation": {"event_order": "ordered"}},
    }
    for name, data in docs.items():
        (tmp_path / f"{name}.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    path = tmp_path / "selection.yaml"
    base = load_suite("base", scenario_set_root=tmp_path)
    selected = load_suite_file(path, scenario_set_root=tmp_path)
    trial = load_suite(path, scenario_set_root=tmp_path, allow_goal_only_success=False)
    assert base.validation == docs["suites/base"]["validation"]
    assert selected.validation == {"event_order": "ordered", "allow_goal_only_success": True}
    assert trial.validation == {"event_order": "ordered", "allow_goal_only_success": False}
    assert evaluate_suite(selected, lambda *_: log())[0].to_dict()["success_reason"] == "goal_only"
    assert not evaluate_suite(trial, lambda *_: log())[0].success
    assert evaluate_suite(trial, lambda *_: log(), event_order="unordered")[0].success


def test_mixed_frozen_tasks_and_both_loader_types(tmp_path):
    suite = replace(unit(), seeds=(0, 1))

    def loader(_, seed):
        spec = replace(letters(event_order="unordered" if seed else "ordered", allow_goal_only_success=True),
                       scoring_frozen=True)
        return ScenarioSpec(spec) if seed else spec

    expected = evaluate_suite(suite, lambda *_: log(), task_loader=loader, allow_goal_only_success=True)
    assert [t.to_dict()["success_reason"] for t in expected] == ["goal_only", "path_completed"]
    assert [t.family_id for t in expected] == ["demo", "demo"]
    messages = []
    for seed in (1, 0):
        key = {"scenario_id": "letters", "seed": seed}
        messages.extend(dict(key, kind="event", event=event) for event in log())
        messages.append(dict(key, kind="end"))
    assert evaluate_stream(suite, messages, task_loader=loader, allow_goal_only_success=True) == expected
    frozen = freeze_suite_instances(suite, tmp_path, task_loader=loader, allow_goal_only_success=True)
    assert [e["event_order"] for e in frozen["instances"]] == ["ordered", "unordered"]
    restored = load_suite(tmp_path / "suite.yaml")
    assert evaluate_stream(restored, messages) == expected
    with pytest.raises(ValueError, match="frozen"):
        evaluate_suite(restored, lambda *_: pytest.fail("read evidence"), event_order="ordered")


@pytest.mark.parametrize("order,goal", list(product(("ordered", "unordered"), (False, True))))
def test_freeze_and_manifest_roundtrip(tmp_path, order, goal):
    suite = unit(event_order="unordered", allow_goal_only_success=True)
    options = {"event_order": order, "allow_goal_only_success": goal}
    original = letters()

    def loader(*_):
        return original

    manifest = generate_instance_manifest(suite, task_loader=loader, **options)
    frozen = freeze_suite_instances(suite, tmp_path, task_loader=loader, **options)
    assert frozen["schema_version"] == ("1.0.1" if goal or order == "unordered" else "1.0.0")
    assert generate_instance_manifest(load_suite(tmp_path / "suite.yaml")) == manifest
    [entry] = frozen["instances"]
    assert options.items() <= entry.items()
    task = load_task(tmp_path / entry["path"])
    assert task.scoring_frozen and not original.scoring_frozen
    assert replay(task, log(), max_steps=4, **options) == replay(original, log(), max_steps=4, **options)
    with pytest.raises(ValueError, match="frozen"):
        replay(task, log(), max_steps=4, allow_goal_only_success=not goal)


def test_old_freeze_pins_and_manifest_mismatch(tmp_path):
    [entry] = freeze_suite_instances(unit(), tmp_path, task_loader=lambda *_: letters())["instances"]
    path = tmp_path / entry["path"]
    data = yaml.safe_load(path.read_bytes())
    data["validation"].pop("scoring_frozen")
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    suite = load_suite(tmp_path / "suite.yaml")
    assert not evaluate_suite(suite, lambda *_: log())[0].success
    with pytest.raises(ValueError, match="frozen"):
        evaluate_suite(suite, lambda *_: log(), event_order="unordered")
    data["validation"] = letters(event_order="unordered").to_dict()["validation"]
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="does not match the frozen"):
        list(iter_tasks(suite))


def test_one_source_can_run_four_experiments_without_mutation(tmp_path):
    task = letters()
    data = task.to_dict()
    assert set(data["validation"]) == {"reference_paths"}
    scenario = tmp_path / "letters.yaml"
    original = yaml.safe_dump(data).encode()
    scenario.write_bytes(original)
    config = tmp_path / "suite.yaml"
    config.write_text("suite_id: test\ninterface: replay\nscenarios: [letters.yaml]\n", encoding="utf-8")
    suite = load_suite(config)
    assert suite.validation == {}
    assert suite.scoring_policy == {"event_order": "ordered", "allow_goal_only_success": False}
    for order, allow in product(("ordered", "unordered"), (False, True)):
        options = {"event_order": order, "allow_goal_only_success": allow}
        [trace] = evaluate_suite(suite, lambda *_: log(), **options)
        episode = Episode(task, max_steps=20, seed=0, **options)
        for event in log():
            episode.append(event)
        assert trace == episode.trace() == replay(task, log(), seed=0, max_steps=20, **options)
        assert trace.success is (order == "unordered" or allow)
        assert trace.metrics.event_completion_rate == (1 if order == "unordered" else 0.5)
    assert not evaluate_suite(suite, lambda *_: log())[0].success
    assert scenario.read_bytes() == original
    assert task.to_dict() == data == load_task(scenario).to_dict()


@pytest.mark.parametrize("old", [{"event_order": "unordered"}, {"allow_goal_only_success": True}])
def test_nondefault_handwritten_policy_requires_explicit_migration(tmp_path, old):
    data = {"scenario_id": "letters", "validation": {"required_events": [{"type": "A"}], **old}}
    path = tmp_path / "letters.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    for parse in (TaskSpec.from_dict, ScenarioSpec.from_dict):
        with pytest.raises(ValueError, match="suite validation"):
            parse(data)
    for read in (load_task, load_scenario):
        with pytest.raises(ValueError, match="suite validation"):
            read(path)
    suite = BenchmarkSuite.from_dict({"suite_id": "test", "scenarios": [str(path)]})
    with pytest.raises(ValueError, match="suite validation"):
        evaluate_suite(suite, lambda *_: pytest.fail("premature read"))
    with pytest.raises(ValueError, match="suite validation"):
        freeze_suite_instances(suite, tmp_path / "frozen")
    assert not (tmp_path / "frozen").exists()


def test_development_default_export_is_neutral():
    data = letters().to_dict()
    data["validation"].update(event_order="ordered", allow_goal_only_success=False)
    restored = TaskSpec.from_dict(data)
    assert restored == letters()
    assert set(restored.to_dict()["validation"]) == {"reference_paths"}
    assert replay(restored, log(), max_steps=4, event_order="unordered").success


@pytest.mark.parametrize("field", ["required_events", "reference_paths"])
def test_a_freeze_marker_cannot_turn_an_ordinary_path_into_a_nondefault_snapshot(field):
    requirements = [{"type": "A"}, {"type": "B"}]
    config = {field: requirements if field == "required_events" else [requirements],
              "event_order": "unordered", "allow_goal_only_success": True, "scoring_frozen": True}
    with pytest.raises(ValueError, match="reference_paths"):
        TaskSpec.from_dict({"scenario_id": "letters", "validation": config})


def test_versioned_experiment_export_and_new_suite_choose_their_own_policies(tmp_path):
    data = letters(event_order="unordered", allow_goal_only_success=True).to_dict()
    path = tmp_path / "export.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    bound = load_task(path)
    assert replay(bound, log(), max_steps=4).to_dict()["success_reason"] == "path_completed"
    assert replay(bound, log("AD"), max_steps=4).to_dict()["success_reason"] == "goal_only"
    suite = BenchmarkSuite.from_dict({"suite_id": "new", "interface": "replay", "scenarios": [str(path)]})
    with pytest.warns(UserWarning, match="preconfigured task policy"):
        [row] = evaluate_suite(suite, lambda *_: log())
    assert not row.success and row.metrics.event_completion_rate == 0.5
    with pytest.warns(UserWarning, match="preconfigured task policy"):
        manifest = freeze_suite_instances(suite, tmp_path / "new", allow_goal_only_success=True)
    assert manifest["instances"][0]["event_order"] == "ordered"
    [result] = evaluate_suite(load_suite(tmp_path / "new/suite.yaml"), lambda *_: log())
    assert result.to_dict()["success_reason"] == "goal_only"
    assert result.metrics.event_completion_rate == 0.5


def test_legacy_nondefault_snapshot_preserves_policy_without_marker(tmp_path):
    suite = unit(event_order="unordered")
    [entry] = freeze_suite_instances(suite, tmp_path, task_loader=lambda *_: letters())["instances"]
    path = tmp_path / entry["path"]
    data = yaml.safe_load(path.read_bytes())
    del data["validation"]["scoring_frozen"]
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    suite_path = tmp_path / "suite.yaml"
    definition = yaml.safe_load(suite_path.read_bytes())
    del definition["validation"]
    suite_path.write_text(yaml.safe_dump(definition), encoding="utf-8")
    frozen = load_suite(suite_path)
    assert evaluate_suite(frozen, lambda *_: log())[0].success
    with pytest.raises(ValueError, match="frozen"):
        evaluate_suite(frozen, lambda *_: log(), event_order="ordered")


@pytest.mark.parametrize("bad", [
    None, [], "unordered", {"event_order": None}, {"event_order": "either"},
    {"allow_goal_only_success": None}, {"allow_goal_only_success": "false"},
    {"allow_goal_only_success": 0}, {"required_events": []}, {"event_oder": "unordered"},
])
def test_bad_suite_policy(bad):
    with pytest.raises(ConfigError):
        BenchmarkSuite.from_dict({"suite_id": "letters", "scenarios": ["letters.yaml"], "validation": bad})


def test_invalid_script_overrides_and_ambiguous_goal_are_rejected_before_input(tmp_path):
    def unread():
        pytest.fail("consumed evidence")
        yield

    suite = unit()
    for invalid in ({"event_order": False}, {"allow_goal_only_success": 0}):
        with pytest.raises(ConfigError):
            suite.with_scoring_policy(**invalid)
        with pytest.raises(ValueError):
            replay(letters(), unread(), max_steps=3, **invalid)
    options = {"task_loader": lambda *_: letters("ABA"), "allow_goal_only_success": True}
    with pytest.raises(ValueError, match="ambiguous goal"):
        evaluate_stream(suite, unread(), **options)
    with pytest.raises(ValueError, match="ambiguous goal"):
        freeze_suite_instances(suite, tmp_path / "snapshot", **options)
    assert not (tmp_path / "snapshot").exists()
