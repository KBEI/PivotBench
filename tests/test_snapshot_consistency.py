"""Check standalone snapshots against the same inputs used by offline evaluation.

检查独立快照与离线测评的任务、计分规则及记录是否一致。
"""
from dataclasses import replace
from enum import Enum
from itertools import product
import json

import pytest
import yaml

from pivotbench.benchmark import BenchmarkSuite, TaskSpec, evaluate_stream, evaluate_suite, load_suite, load_task
from pivotbench.suite import freeze_suite_instances, generate_instance_manifest


def definition(letters="AB", **last):
    required = [{"type": c} for c in letters]
    required[-1].update(last)
    return {"scenario_id": "letters", "validation": {"required_events": required}}


def events(letters="AB", **last):
    rows = [{"type": c, "success": True, "verified": True} for c in letters]
    rows[-1].update(last)
    return rows


def trial(root, **kwargs):
    return BenchmarkSuite.from_dict({"suite_id": "trial", "interface": "replay",
                                     "scenarios": ["letters.yaml"], **kwargs}, base_dir=root)


def seeded(_, seed):
    return TaskSpec.from_dict(definition("AC" if seed else "AB"))


def unread(*_):
    pytest.fail("Do not read evidence or call a loader after a snapshot conflict")


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_snapshot_owns_the_loader_and_instance_paths(tmp_path, order):
    suite = trial(tmp_path, seeds=[0, 1], validation={"event_order": order})
    freeze_suite_instances(suite, tmp_path, task_loader=seeded)
    saved = load_suite(tmp_path / "suite.yaml")
    traces = evaluate_suite(saved, lambda *_: events())
    assert [t.success for t in traces] == [True, False]
    assert traces == evaluate_suite(suite, lambda *_: events(), task_loader=seeded)

    with pytest.raises(ValueError, match="task_loader"):
        evaluate_suite(saved, unread, task_loader=seeded)
    with pytest.raises(ValueError, match="task_loader"):
        evaluate_stream(saved, [], task_loader=unread)
    with pytest.raises(ValueError, match="task_loader"):
        generate_instance_manifest(saved, task_loader=unread)
    with pytest.raises(ValueError, match="task_loader"):
        freeze_suite_instances(saved, tmp_path / "other", task_loader=unread)
    assert not (tmp_path / "other").exists()

    first, second = saved.scenarios
    swapped = replace(saved, scenarios=(replace(first, path=second.path), replace(second, path=first.path)))
    with pytest.raises(ValueError, match="path does not match"):
        evaluate_suite(swapped, unread)
    manifest = tmp_path / "manifest.yaml"
    data = yaml.safe_load(manifest.read_bytes())
    left, right = data["instances"]
    left["path"], right["path"] = right["path"], left["path"]
    manifest.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="path does not match"):
        evaluate_suite(saved, unread)


def test_legacy_snapshot_reconstructed_in_place_keeps_manifest(tmp_path):
    entry, = freeze_suite_instances(trial(tmp_path), tmp_path, task_loader=seeded)["instances"]
    path = tmp_path / entry["path"]
    data = yaml.safe_load(path.read_bytes())
    # The original 1.0.0 task format did not include frozen or policy fields.
    # 旧版任务没有冻结标记或计分字段。
    for field in ("scoring_frozen", "event_order", "allow_goal_only_success"):
        del data["validation"][field]
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    file = tmp_path / "suite.yaml"
    for suite in (load_suite(file), BenchmarkSuite.from_dict(yaml.safe_load(file.read_bytes()), base_dir=tmp_path)):
        assert not evaluate_suite(suite, lambda *_: events("BA"))[0].success
        with pytest.raises(ValueError, match="frozen"):
            evaluate_suite(suite, unread, event_order="unordered")
        with pytest.raises(ValueError, match="Suite ID"):
            evaluate_suite(replace(suite, suite_id="renamed"), unread)


@pytest.mark.parametrize("remove_original", [False, True])
def test_frozen_manifest_follows_the_instances_after_a_suite_rename(tmp_path, remove_original):
    freeze_suite_instances(trial(tmp_path), tmp_path, task_loader=seeded)
    original = tmp_path / "suite.yaml"
    alias = tmp_path / "replay.yaml"
    if remove_original:
        original.rename(alias)
    else:
        alias.write_bytes(original.read_bytes())
    raw = yaml.safe_load(alias.read_bytes())
    for suite in (load_suite(alias), BenchmarkSuite.from_dict(raw, base_dir=tmp_path)):
        assert not evaluate_suite(suite, lambda *_: events("BA"))[0].success
        with pytest.raises(ValueError, match="task_loader"):
            evaluate_suite(suite, unread, task_loader=unread)
        with pytest.raises(ValueError, match="task_loader"):
            generate_instance_manifest(suite, task_loader=unread)
        with pytest.raises(ValueError, match="frozen"):
            evaluate_suite(suite, unread, event_order="unordered")
    # An ordinary suite that happens to share the directory keeps its own loader.
    # 与快照同目录的普通套件仍可使用自己的加载器。
    local = tmp_path / "ordinary.yaml"
    local.write_text(yaml.safe_dump({"suite_id": "local", "scenarios": ["letters.yaml"]}), encoding="utf-8")
    assert evaluate_suite(load_suite(local), lambda *_: events(), task_loader=seeded)[0].success


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("other_snapshot", [False, True])
def test_another_manifest_cannot_hide_a_frozen_instance(tmp_path, reverse, other_snapshot):
    saved = tmp_path / "saved"
    other = tmp_path / "other"
    freeze_suite_instances(trial(tmp_path), saved, task_loader=seeded)
    suite = load_suite(saved / "suite.yaml")
    instance, = suite.scenarios
    if other_snapshot:
        freeze_suite_instances(trial(tmp_path), other, task_loader=seeded)
        extra, = load_suite(other / "suite.yaml").scenarios
    else:
        (other / "scenarios").mkdir(parents=True)
        (other / "manifest.yaml").write_text("schema: other/v1", encoding="utf-8")
        extra = replace(instance, path=other / "scenarios" / "instance_blank.yaml")
    items = (instance, extra) if reverse else (extra, instance)
    mixed = replace(suite, origin=None, scenarios=items)
    with pytest.raises(ValueError, match="frozen replay manifest"):
        evaluate_suite(mixed, unread, task_loader=unread)


@pytest.mark.parametrize("other", [{"schema": "other/v1"}, {"title": "notes"}])
def test_ordinary_suite_with_similar_names_is_not_a_snapshot(tmp_path, other):
    name = "scenarios/instance_000000.yaml"
    (tmp_path / "scenarios").mkdir()
    (tmp_path / name).write_text(yaml.safe_dump(definition()), encoding="utf-8")
    raw = {"suite_id": "ordinary", "interface": "replay", "scenarios": [name]}
    (tmp_path / "suite.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    (tmp_path / "manifest.yaml").write_text(yaml.safe_dump(other), encoding="utf-8")
    for suite in (load_suite(tmp_path / "suite.yaml"), BenchmarkSuite.from_dict(raw, base_dir=tmp_path)):
        assert evaluate_suite(suite, lambda *_: events("BA"), event_order="unordered", task_loader=seeded)[0].success


def test_empty_callable_cache_owns_the_first_lookup_and_freeze(tmp_path):
    class Cache(dict):
        def __call__(self, item, seed):
            return self.setdefault(seed, TaskSpec.from_dict(definition("AC")))

    (tmp_path / "letters.yaml").write_text(yaml.safe_dump(definition()), encoding="utf-8")
    suite = trial(tmp_path)
    cache = Cache()
    assert not evaluate_suite(suite, lambda *_: events(), task_loader=cache)[0].success
    assert list(cache) == [0]
    cache.clear()
    freeze_suite_instances(suite, tmp_path / "saved", task_loader=cache)
    assert list(cache) == [0]
    assert not evaluate_suite(load_suite(tmp_path / "saved/suite.yaml"), lambda *_: events())[0].success


@pytest.mark.parametrize("order,goal", list(product(("ordered", "unordered"), (False, True))))
def test_labels_and_descriptions_survive_inferred_replay(tmp_path, order, goal):
    label = "甲\u0085乙"
    task = dict(definition(label=label), description="Example", description_zh="示例", metadata={"note": "中文"})
    (tmp_path / "letters.yaml").write_text(json.dumps(task), encoding="utf-8")
    suite = trial(tmp_path, interface=None, validation={"event_order": order, "allow_goal_only_success": goal})
    expected, = generate_instance_manifest(suite)["instances"]
    entry, = freeze_suite_instances(suite, tmp_path / "saved")["instances"]
    assert {k: v for k, v in entry.items() if k != "path"} == expected
    text = (tmp_path / "saved" / entry["path"]).read_text(encoding="utf-8")
    assert "\x85" not in text and "甲" in text and "乙" in text and "中文" in text
    saved = load_suite(tmp_path / "saved/suite.yaml")
    for value in (label, "甲 乙"):
        before = evaluate_suite(suite, lambda *_: events(label=value))
        after = evaluate_suite(saved, lambda *_: events(label=value))
        assert before == after
        assert before[0].success == (label == value)


def test_staged_verification_rejects_changed_condition(tmp_path, monkeypatch):
    from pivotbench.suite import instance

    original = instance._write_yaml

    def write(path, data):
        original(path, data)
        if path.name == "instance_000000.yaml":
            path.write_text(path.read_text(encoding="utf-8").replace("marker: true", "marker: 1"), encoding="utf-8")

    monkeypatch.setattr(instance, "_write_yaml", write)
    task = TaskSpec.from_dict(definition(marker=True))
    with pytest.raises(ValueError, match="changed on reload"):
        freeze_suite_instances(trial(tmp_path), tmp_path, task_loader=lambda *_: task)
    assert not (tmp_path / "manifest.yaml").exists()


def test_string_enum_policy_is_canonical_in_suite_and_files(tmp_path):
    class Mode(str, Enum):
        ANY = "unordered"

    suite = trial(tmp_path, validation={"event_order": Mode.ANY})
    assert type(suite.event_order) is str
    entry, = freeze_suite_instances(suite, tmp_path, task_loader=seeded, event_order=Mode.ANY)["instances"]
    assert type(entry["event_order"]) is str
    assert load_task(tmp_path / entry["path"]).references.event_order == "unordered"
    assert evaluate_suite(load_suite(tmp_path / "suite.yaml"), lambda *_: events("BA"))[0].success
