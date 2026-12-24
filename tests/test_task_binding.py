"""Isolate experiment state and restore the positional fields of older task subclasses.

隔离各次实验的任务状态，检查旧版任务子类按位置保存的字段。
"""

from dataclasses import dataclass
import pickle

import pytest

from pivotbench.benchmark import (
    BenchmarkSuite, Episode, ResourceCatalog, ScenarioSpec, TaskSpec, evaluate_suite, replay,
)
from pivotbench.scenario.resources import ResourceRef
from pivotbench.suite import generate_instance_manifest


class SharedTask(TaskSpec):
    def __deepcopy__(self, memo):
        return self


@dataclass(frozen=True, slots=True)
class SlottedTask(SharedTask):
    label: str = "sample"
    enabled: bool = True


@dataclass(frozen=True, slots=True)
class CustomReaderTask(SharedTask):
    def __setstate__(self, state):
        TaskSpec.__setstate__(self, state)
        self.metadata["reader"] = "custom"


def test_first_restore_preserves_the_custom_reader_before_any_constructor_call():
    task = CustomReaderTask.__new__(CustomReaderTask)
    task.__setstate__(["letters", letters(TaskSpec).references, {}])
    assert task.metadata["reader"] == "custom"
    assert task.scoring_frozen is False


def letters(cls):
    return cls.from_dict({
        "scenario_id": "letters", "metadata": {"notes": ["base"]},
        "validation": {"required_events": [{"type": "A"}, {"type": "B"}]},
    })


def rows():
    return [dict(type=c, success=True, verified=True) for c in "BA"]


@pytest.mark.parametrize("cls", [TaskSpec, SharedTask, SlottedTask])
def test_binding_freezing_and_replaying_never_change_the_source(cls):
    task = letters(cls)
    snapshot = task.to_dict()
    assert not replay(task, rows(), max_steps=2).success
    assert replay(task, rows(), max_steps=2, event_order="unordered").success
    assert not replay(task, rows(), max_steps=2).success
    for order in ("ordered", "unordered"):
        episode = Episode(task, event_order=order, max_steps=2)
        assert type(episode.task) is cls and episode.task is not task
        episode.task.metadata["notes"].append("episode")
    frozen = task.as_frozen()
    assert frozen.scoring_frozen and not task.scoring_frozen
    with pytest.raises(ValueError, match="frozen"):
        frozen.with_scoring_policy(event_order="unordered")
    suite = BenchmarkSuite.from_dict({"suite_id": "test", "interface": "replay", "scenarios": ["x.yaml"]})

    def load(*_):
        return task

    generate_instance_manifest(suite, task_loader=load, event_order="unordered")
    assert not evaluate_suite(suite, lambda *_: rows(), task_loader=load)[0].success
    assert task.to_dict() == snapshot


def test_binding_respects_independent_custom_copies_with_uncopyable_state():
    from threading import Lock

    class LockedTask(TaskSpec):
        def __post_init__(self):
            super().__post_init__()
            object.__setattr__(self, "lock", Lock())

        def __deepcopy__(self, memo):
            return LockedTask(self.scenario_id, self.references, self.metadata, scoring_frozen=self.scoring_frozen)

    task = letters(LockedTask)
    assert not replay(task, rows(), max_steps=2).success
    assert replay(task, rows(), max_steps=2, event_order="unordered").success
    episode = Episode(task, max_steps=2)
    assert episode.task.lock is not task.lock
    episode.task.metadata["notes"].append("episode")
    assert task.metadata["notes"] == ["base"]


def test_recompile_resource_bindings_and_preserve_subclass_state():
    task = letters(SlottedTask)
    task.__dict__["cache"] = {"owner": task, "tags": []}
    source = ScenarioSpec(task, {"sample": ResourceRef("files", "x")})
    for version in ("1", "2"):
        catalog = ResourceCatalog.from_dict({"source_id": "local", "assets": {"x": {"version": version}}})
        bound = source.compile({"files": catalog})
        assert bound.metadata["resource_bindings"]["sample"]["version"] == version
        assert bound.cache["owner"] is bound
        bound.cache["tags"].append(version)
    assert task.cache["tags"] == [] and "resource_bindings" not in task.metadata


def test_restore_legacy_slotted_pickle_then_bind_and_refreeze(monkeypatch):
    task = letters(SlottedTask)
    # Reproduce the positional payload written by the frozen 1.0.0 dataclass.
    # 仅改变本地序列化时的字段顺序，模拟 1.0.0 保存的状态。
    with monkeypatch.context() as patch:
        patch.setattr(SlottedTask, "__getstate__", lambda t: [
            t.scenario_id, t.references, {"event_order": "unordered"}, "saved", False,
        ])
        data = pickle.dumps(task)
    restored = pickle.loads(data)
    assert restored.label == "saved" and restored.enabled is False
    assert restored.scoring_frozen is False
    assert restored.metadata == {"legacy_metadata": {"event_order": "unordered"}}
    assert not replay(restored, rows(), max_steps=2).success
    frozen = restored.with_scoring_policy(event_order="unordered").as_frozen()
    current = pickle.loads(pickle.dumps(frozen))
    assert current == frozen and current.scoring_frozen is True
    assert current.label == "saved" and current.enabled is False
    assert replay(current, rows(), max_steps=2).success


def test_reject_invalid_slotted_state_before_use():
    task = letters(SlottedTask)
    state = [task.scenario_id, task.references, {}]
    with pytest.raises(ValueError):
        SlottedTask.__new__(SlottedTask).__setstate__(state)
    with pytest.raises(ValueError, match="scoring_frozen"):
        SlottedTask.__new__(SlottedTask).__setstate__([*state, "yes", "label", False])
