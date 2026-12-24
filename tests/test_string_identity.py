"""Use JSON values for path IDs, report groups and per-event accounting.

用字母日志核对路径标识、报告分组与逐条记录的结算在 JSON 往返前后保持一致。
"""

from enum import Enum
import json

import pytest

from pivotbench.benchmark import BenchmarkSuite, EpisodeTrace, TaskSpec, evaluate_suite, load_suite, replay
from pivotbench.core.events import event_group_key
from pivotbench.core.paths import ReferencePath, ReferenceSet
from pivotbench.envs.enterprise.episode import finish_step
from pivotbench.report import ReportContext, build_report_payload
from pivotbench.report.groups import build_degradation_summary, build_family_summary, build_grouped_metrics
from pivotbench.score.metrics import runtime_counts
from pivotbench.suite import freeze_suite_instances


class Label(str, Enum):
    MAIN = "main"
    A = "A"
    X = "X"
    FAMILY = "letters"
    PAIR = "p"
    CANONICAL = "canonical"
    PERTURBED = "perturbed"
    LEVEL = "sample"


def trace(word, name="letters", **metadata):
    path = ReferencePath(Label.MAIN, ({"type": Label.A}, {"type": "B"}))
    refs = ReferenceSet((path,), comparison_path_id=Label.MAIN)
    assert type(path.path_id) is type(refs.comparison_path_id) is str
    records = [dict(type=c, success=True, verified=True) for c in word]
    return replay(TaskSpec(name, refs, metadata), records, max_steps=2, seed=0)


@pytest.mark.parametrize("word", ["", "A", "AB"])
def test_implicit_credit_ids_survive_a_report_round_trip(word):
    report = build_report_payload([trace(word)], ReportContext("letters"))
    row, = json.loads(json.dumps(report))["episodes"]
    assert row["selected_path_id"] == "main"
    assert [e["credited_event_id"] for e in row["events"]] == [f"main:{i}" for i in range(len(word))]
    assert EpisodeTrace.from_report_row(row, source_version=report["package_version"]).success == (word == "AB")
    assert build_grouped_metrics([row]) == report["grouped_metrics"]


def test_explicit_credit_ids_and_conditions_are_plain_text():
    path = ReferencePath(Label.MAIN, ({"type": Label.A, "event_id": Label.X},))
    assert type(path.credit_id(0)) is str and path.credit_id(0) == "X"
    assert type(path.required_events[0]["type"]) is str


def test_mismatched_display_names_in_a_file_are_still_rejected():
    report = build_report_payload([trace("A")], ReportContext("letters"))
    row, = json.loads(json.dumps(report))["episodes"]
    row["events"][0]["credited_event_id"] = "Label.MAIN:0"
    with pytest.raises(ValueError, match="credited_event_id"):
        EpisodeTrace.from_report_row(row, source_version=report["package_version"])
    with pytest.raises(ValueError, match="credited_event_id"):
        build_grouped_metrics([row])


def test_suite_and_task_labels_freeze_as_json_strings(tmp_path):
    labels = dict(family_id=Label.FAMILY, instance_kind=Label.CANONICAL)
    suite = BenchmarkSuite.from_dict({
        "suite_id": "letters", "interface": "replay",
        "scenarios": [dict(path="one.yaml", scenario_id=Label.X, **labels)],
    })
    task = TaskSpec.from_dict({
        "scenario_id": Label.X,
        "metadata": dict(difficulty=Label.LEVEL, **labels),
        "validation": {"reference_paths": [dict(path_id=Label.MAIN, required_events=[dict(type=Label.A)])]},
    })

    def events(*_):
        return [dict(type="A", success=True, verified=True)]

    expected = evaluate_suite(suite, events, task_loader=lambda *_: task)
    freeze_suite_instances(suite, tmp_path, task_loader=lambda *_: task)
    restored = load_suite(tmp_path / "suite.yaml")
    assert restored.scenarios[0].family_id == "letters"
    assert restored.scenarios[0].instance_kind == "canonical"
    assert evaluate_suite(restored, events) == expected


def test_paired_report_groups_use_json_labels_even_when_mixed_with_plain_text():
    traces = [
        trace("AB", "one", instance_kind=Label.CANONICAL, family_id=Label.FAMILY,
              pair_id=Label.PAIR, difficulty=Label.LEVEL),
        trace("A", "two", instance_kind=Label.PERTURBED, family_id="letters", pair_id="p", difficulty="sample"),
    ]
    report = build_report_payload(traces, ReportContext("letters"))
    rows = json.loads(json.dumps(report))["episodes"]
    assert report["family_summary"] == build_family_summary(rows)
    assert report["family_summary"]["families"] == 1
    assert report["degradation"]["degradation_gap"]["n_pairs"] == 1
    assert report["degradation"] == build_degradation_summary(rows)
    assert report["grouped_metrics"] == build_grouped_metrics(rows)
    assert set(report["grouped_metrics"]["by_instance_kind"]) == {"canonical", "perturbed"}
    assert set(report["grouped_metrics"]["by_difficulty"]) == {"sample"}
    assert set(report["grouped_metrics"]["by_family"]) == {"letters"}
    rows[0].update(instance_kind=Label.CANONICAL, family_id=Label.FAMILY, pair_id=Label.PAIR,
                   difficulty=Label.LEVEL)
    assert report["grouped_metrics"] == build_grouped_metrics(rows)
    assert report["degradation"] == build_degradation_summary(rows)


@pytest.mark.parametrize("target, bonus, retries, groups", [("X", 0, 1, 1), ("Label.X", 2, 0, 2)])
def test_event_keys_payments_and_attempt_counts_preserve_identity(target, bonus, retries, groups):
    first = dict(type=Label.A, target=Label.X, success=True, verified=True)
    second = dict(type="A", target=target, success=True, verified=True)
    assert event_group_key(first) == "A:X"
    assert (event_group_key(first) == event_group_key(second)) is (target == "X")
    for rows in ([first, second], json.loads(json.dumps([first, second]))):
        context = dict(raw_text="", scenario_id="letters", max_steps=2, validation={}, events=[],
                       config={}, discovered_hosts=set(), paid_milestones=set(), required_progress_state={},
                       rewards_config={"step": 0, "milestones": {"A": 2}})
        steps = [finish_step(row, current_step=i, **context) for i, row in enumerate(rows, 1)]
        assert [step.reward.value for step in steps] == [2, bonus]
        assert runtime_counts(context["events"])["retry_count"] == retries
        assert len(steps[-1].observation.info["action_attempt_summary"]) == groups
