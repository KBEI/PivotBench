"""Exercise custom task copies, typed policies and report plots using letter events.

用字母事件核对自定义任务的复制、计分规则类型及图表复算。
"""

from copy import deepcopy
from dataclasses import dataclass, field, replace
from enum import Enum
from functools import cached_property
from itertools import product
import json
import pickle

import pytest

from pivotbench.benchmark import (
    BenchmarkSuite, Episode, TaskSpec, evaluate_stream, evaluate_suite, load_suite, replay,
)
from pivotbench.report import ReportContext, build_report_payload, milestone_progress_curve
from pivotbench.report.groups import build_degradation_summary, build_grouped_metrics
from pivotbench.suite import freeze_suite_instances


def letters(sequence="AB", name="letters", **metadata):
    return TaskSpec.from_dict({
        "scenario_id": name, "metadata": metadata,
        "validation": {"required_events": [{"type": c} for c in sequence]},
    })


def rows(sequence):
    return [dict(type=c, success=True, verified=True) for c in sequence]


def suite():
    return BenchmarkSuite.from_dict({"suite_id": "letters", "interface": "replay", "scenarios": ["x.yaml"]})


@dataclass(frozen=True)
class SignedTask(TaskSpec):
    human_label: str = field(init=False)

    def __post_init__(self):
        super().__post_init__()
        path, = self.references.paths
        signed = replace(path, required_events=(*path.required_events, {"type": "B"}))
        object.__setattr__(self, "references", replace(self.references, paths=(signed,)))
        object.__setattr__(self, "human_label", self.scenario_id.title())

    @cached_property
    def original_length(self):
        return len(self.references.paths[0].required_events)


@pytest.mark.parametrize("order", ["ordered", "unordered"])
def test_initialized_subclass_survives_copy_binding_freeze_and_stream(tmp_path, order):
    original = SignedTask("letters", letters("A").references, {"notes": ["base"]})
    assert original.original_length == 2
    bound = original.with_scoring_policy(event_order=order)
    episode = Episode(original, max_steps=2, event_order=order)
    for task in (original, bound, episode.task, deepcopy(bound), pickle.loads(pickle.dumps(bound)), bound.as_frozen()):
        assert isinstance(task, SignedTask)
        assert task.human_label == "Letters" and task.original_length == 2
        assert [item["type"] for item in task.references.paths[0].required_events] == ["A", "B"]
    episode.task.metadata["notes"].append("local")
    assert original.metadata["notes"] == ["base"]
    assert original.references.event_order == "ordered" and not original.scoring_frozen
    log = rows("BA" if order == "unordered" else "AB")
    assert replay(original, log, max_steps=2, event_order=order).success
    trial = suite().with_scoring_policy(event_order=order)

    def load(*_):
        return original

    key = {"scenario_id": "letters", "seed": 0}
    messages = [dict(key, kind="event", event=row) for row in log] + [dict(key, kind="end")]
    batch = evaluate_suite(trial, lambda *_: log, task_loader=load)
    assert batch[0].success
    assert evaluate_stream(trial, messages, task_loader=load) == batch
    freeze_suite_instances(trial, tmp_path, task_loader=load)
    assert evaluate_stream(load_suite(tmp_path / "suite.yaml"), messages) == batch


class Order(str, Enum):
    ANY = "unordered"


def test_policy_is_plain_text_at_all_output_boundaries(tmp_path):
    task = letters()
    refs = replace(task.references, event_order=Order.ANY)
    trial = replace(suite(), event_order=Order.ANY)
    assert type(refs.event_order) is type(trial.event_order) is str
    freeze_suite_instances(trial, tmp_path, task_loader=lambda *_: task)
    assert evaluate_suite(load_suite(tmp_path / "suite.yaml"), lambda *_: rows("BA"))[0].success
    labels = dict(family_id="letters", pair_id="change")
    traces = [
        replay(letters("AB", name, instance_kind=kind, **labels), rows(log), event_order=order, seed=1, max_steps=2)
        for name, kind, log, order in (
            ("alpha", "canonical", "BA", Order.ANY), ("beta", "perturbed", "A", "unordered"),
        )
    ]
    report = json.loads(json.dumps(build_report_payload(traces, ReportContext("letters"))))
    assert "by_scoring_policy" not in report["grouped_metrics"]
    assert report["degradation"]["degradation_gap"]["n_pairs"] == 1
    assert build_degradation_summary(report["episodes"]) == report["degradation"]
    assert build_grouped_metrics(report["episodes"]) == report["grouped_metrics"]


def test_curves_preserve_policy_identity_and_budget():
    policies = list(product(("ordered", "unordered"), (False, True)))
    traces = [replay(letters("ABCD"), rows("ACBD"), event_order=order,
                     allow_goal_only_success=allow, seed=7, max_steps=4) for order, allow in policies]
    report = build_report_payload(traces, ReportContext("letters"))
    plots = report["visualizations"]
    assert milestone_progress_curve(iter(report["episodes"])) == plots["milestone_progress_curve"]
    assert build_degradation_summary(iter(report["episodes"])) == report["degradation"]
    end = [row for row in plots["milestone_progress_curve"] if row["step"] == 4]
    assert [row["completed_unique_milestones"] for row in end] == [2, 2, 4, 4]
    for points in (end, plots["degradation_curve"]):
        assert [(r["event_order"], r["allow_goal_only_success"]) for r in points] == policies
    trace = replay(letters("ABCD"), rows("ADBC"), max_steps=2, event_order="unordered", allow_goal_only_success=True)
    single = build_report_payload([trace], ReportContext("letters"))
    curve = milestone_progress_curve(single["episodes"])
    assert len(single["episodes"][0]["events"]) == 4
    assert curve == single["visualizations"]["milestone_progress_curve"]
    assert [r["step"] for r in curve] == [1, 2]
    assert all("event_order" not in row for row in curve + single["visualizations"]["degradation_curve"])


@pytest.mark.parametrize("option", [{"event_order": "unordered"}, {"allow_goal_only_success": True}])
def test_misplaced_task_and_path_options_cannot_silently_change_experiment(option):
    data = letters().to_dict()
    with pytest.raises(ValueError, match="event_order"):
        TaskSpec.from_dict({**data, **option})
    data["validation"]["reference_paths"][0].update(option)
    with pytest.raises(ValueError, match="event_order"):
        TaskSpec.from_dict(data)
