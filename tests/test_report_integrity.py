"""A saved score and its execution mode must remain independently interpretable.

保存报告后，读者仍应能分别判断分数含义和执行模式。
"""

import json
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from pivotbench.core.episode import replay
from pivotbench.core.task import TaskSpec
from pivotbench.report import (
    ReportContext, build_report_payload, write_json_report, write_jsonl_report, write_markdown_report,
)
from pivotbench.score.attack import score_weights
from pivotbench.suite import BenchmarkSuite, freeze_suite_instances, generate_instance_manifest


@pytest.mark.parametrize("metadata", [
    {1: "a", "1": "b"}, {"notes": [{"labels": {42: "seed"}}]},
    {"family_id": {"label": "bad"}}, {"scenario_id": "another"},
    {"configuration_frozen": True}, {"evaluation_config_digest": "not-a-runtime"},
    {"self_reported_events_credit": True}, {"tool_stats": {"self_reported_events_credit": True}},
    {"tool_stats": "not an object"},
    {"scenario_seed": 7}, {"stage_completion": {"collected": 1.0}},
])
def test_replay_metadata_cannot_supply_ambiguous_fields_or_diagnostics(metadata):
    data = {"scenario_id": "parcel", "validation": {"required_events": [{"type": "collect"}]}}
    task = TaskSpec.from_dict(data)
    with pytest.raises(ValueError, match="metadata"):
        TaskSpec.from_dict({**data, "metadata": metadata})
    with pytest.raises(ValueError, match="metadata"):
        replace(task, metadata=metadata)


def test_task_labels_agree_with_actual_seed_and_instance_before_freezing(tmp_path):
    from pivotbench.benchmark import evaluate_suite

    task = TaskSpec.from_dict({
        "scenario_id": "parcel", "metadata": {"scenario_id": "parcel", "seed": 1, "instance_id": "a"},
        "validation": {"required_events": [{"type": "collect"}]},
    })
    assert replay(task, [], max_steps=1, seed=1).seed == 1
    with pytest.raises(ValueError, match="seed"):
        replay(task, [], max_steps=1, seed=2)
    with pytest.raises(ValueError, match="seed"):
        replay(replace(task, metadata={"seed": True}), [], max_steps=1, seed=1)
    for seed, name, error in [(2, "a", "seed"), (1, "b", "instance_id")]:
        suite = BenchmarkSuite.from_dict({
            "suite_id": "trial", "interface": "replay", "seeds": [seed],
            "scenarios": [{"path": "parcel.yaml", "instance_id": name}],
        })
        with pytest.raises(ValueError, match=error):
            freeze_suite_instances(suite, tmp_path, task_loader=lambda *_: task)
        with pytest.raises(ValueError, match=error):
            evaluate_suite(suite, lambda *_: pytest.fail("unexpected evidence read"), task_loader=lambda *_: task)
    assert not list(tmp_path.iterdir())


def test_task_only_instance_labels_survive_resource_freeze_and_all_replay_paths(tmp_path):
    from pivotbench.benchmark import evaluate_stream, evaluate_suite, load_suite_file

    labels = {"family_id": "pool", "instance_id": "a", "instance_kind": "canonical"}
    task = {"scenario_id": "parcel", "metadata": labels,
            "validation": {"required_events": [{"type": "collect"}]}}
    direct = replay(TaskSpec.from_dict(task), [], max_steps=4, seed=7)
    task["resources"] = {"data": {"source": "local", "asset_id": "input"}}
    catalog = {"source_id": "local-v1", "assets": {"input": {"version": "1"}}}
    definition = {"suite_id": "trial", "seeds": [7, 8], "scenarios": ["parcel.yaml"],
                  "resource_catalogs": {"local": "data.yaml"}}
    for name, data in [("parcel", task), ("data", catalog), ("suite", definition)]:
        (tmp_path / f"{name}.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    suite = load_suite_file(tmp_path / "suite.yaml")
    traces = evaluate_suite(suite, lambda *_: [])
    manifest = freeze_suite_instances(suite, tmp_path / "snapshot")
    assert generate_instance_manifest(suite)["instances"] == [
        {k: v for k, v in row.items() if k != "path"} for row in manifest["instances"]
    ]
    # An independent snapshot must still resolve the original asset version.
    # 独立快照仍应能解析出原始资源版本。
    catalog["assets"]["input"]["version"] = "2"
    (tmp_path / "data.yaml").write_text(yaml.safe_dump(catalog), encoding="utf-8")
    restored = load_suite_file(tmp_path / "snapshot" / "suite.yaml")
    messages = [{"kind": "end", "scenario_id": "parcel", "seed": seed} for seed in (8, 7)]
    assert evaluate_stream(restored, messages) == traces
    for trace, row in zip(traces, manifest["instances"]):
        assert row["resource_bindings"]["data"]["version"] == "1"
        for key, value in labels.items():
            assert getattr(direct, key) == getattr(trace, key) == row[key] == trace.to_dict()[key] == value


def _empty_trace(weights=None, seed=7):
    task = TaskSpec.from_dict({
        "scenario_id": "parcel", "validation": {"required_events": [{"type": "collect"}]},
        "metadata": {"attack_score_weights": {"cost": 1}, "execution_backend": "docker"},
    })
    return replay(task, [], max_steps=4, seed=seed, weights=weights)


@pytest.mark.parametrize("existing", [False, True])
def test_report_replace_failure_restores_earlier_files(tmp_path, monkeypatch, existing):
    from pivotbench.report.files import write_suite_reports

    suite = BenchmarkSuite.from_dict({"suite_id": "example", "scenarios": ["parcel.yaml"]})
    if existing:
        write_suite_reports(tmp_path, [_empty_trace()], suite, input_files=())
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    replace_file = Path.replace

    def locked(source, target):
        if target == tmp_path / "benchmark_report.md":
            raise PermissionError("locked")
        return replace_file(source, target)

    monkeypatch.setattr(Path, "replace", locked)
    with pytest.raises(PermissionError, match="locked"):
        write_suite_reports(tmp_path, [_empty_trace(seed=9)], suite, input_files=())
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


@pytest.mark.parametrize("when", ["render", "verify"])
def test_incomplete_freeze_preserves_previous_instances_and_manifest(tmp_path, monkeypatch, when):
    from pivotbench.suite import instance

    suite = BenchmarkSuite.from_dict({
        "suite_id": "example", "interface": "replay", "scenarios": ["parcel.yaml"], "seeds": [7, 8],
    })

    def loader(batch):
        return lambda item, seed: TaskSpec.from_dict({
            "scenario_id": "parcel", "validation": {"required_events": [{"type": "collect"}]},
            "metadata": {"batch": batch},
        })

    def snapshot():
        return {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    freeze_suite_instances(suite, tmp_path, task_loader=loader("one"))
    before = snapshot()
    write = instance._write_yaml

    def fail_late(target, data):
        if when == "verify" or target.name == "instance_000001.yaml":
            raise OSError("interrupted")
        write(target, data)

    monkeypatch.setattr(instance, "_write_yaml" if when == "render" else "_verify_frozen", fail_late)
    with pytest.raises(OSError, match="interrupted"):
        freeze_suite_instances(suite, tmp_path, task_loader=loader("two"))
    assert snapshot() == before


def test_changed_freeze_layout_never_leaves_an_old_suite_or_trailing_instances(tmp_path):
    suite = BenchmarkSuite.from_dict({
        "suite_id": "example", "interface": "replay", "scenarios": ["parcel.yaml"], "seeds": [7, 8],
    })

    def loader(item, seed):
        return TaskSpec.from_dict({
            "scenario_id": "parcel", "validation": {"required_events": [{"type": "collect"}]},
        })

    def snapshot():
        return {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    (tmp_path / "notes.txt").write_text("keep", encoding="utf-8")
    freeze_suite_instances(suite, tmp_path, task_loader=loader)
    freeze_suite_instances(suite, tmp_path, task_loader=loader)
    original = snapshot()
    with pytest.raises(ValueError, match="new freeze directory"):
        freeze_suite_instances(replace(suite, seeds=(7,)), tmp_path, task_loader=loader)
    assert snapshot() == original
    # The new interactive manifest would replace both instances but leave suite.yaml behind.
    # 新的交互式清单会替换两个实例，却留下旧的 suite.yaml。
    example = Path(__file__).resolve().parents[1] / "examples/quickstart/suite.yaml"
    with pytest.raises(ValueError, match="new freeze directory"):
        freeze_suite_instances(example, tmp_path)
    assert snapshot() == original


def test_a_loose_catalog_file_is_not_adopted_by_a_freeze(tmp_path):
    suite = BenchmarkSuite.from_dict({"suite_id": "test", "scenarios": ["parcel.yaml"]})
    metadata = tmp_path / "catalogs/catalog_000000.yaml"
    metadata.parent.mkdir()
    metadata.write_bytes(b"prior: file")
    with pytest.raises(ValueError, match="new freeze directory"):
        freeze_suite_instances(suite, tmp_path, task_loader=lambda item, seed: TaskSpec.from_dict({
            "scenario_id": "parcel", "validation": {"required_events": [{"type": "collect"}]},
        }))
    assert metadata.read_bytes() == b"prior: file" and not (tmp_path / "manifest.yaml").exists()


@pytest.mark.parametrize("use_suite", [False, True])
def test_all_formats_record_the_weights_used_and_actual_backend(tmp_path, use_suite):
    weights = {"success": 100}
    trace = _empty_trace(weights)
    weights["success"] = 5
    suite = BenchmarkSuite.from_dict({
        "suite_id": "demo", "scenarios": ["parcel.yaml"], "interface": "replay",
    }) if use_suite else None
    expected = score_weights(None if use_suite else {"success": 100})
    score = 20 if use_suite else 0
    report = json.loads(write_json_report(tmp_path / "r.json", [trace], suite=suite).read_bytes())
    row = json.loads(write_jsonl_report(tmp_path / "r.jsonl", [trace], suite=suite).read_bytes())
    text = write_markdown_report(tmp_path / "r.md", [trace], suite=suite).read_text(encoding="utf-8")
    assert report["aggregate"]["average_attack_score"] == score
    assert report["attack_score_weights"] == expected
    assert report["execution_backend"] == "replay"
    for episode in (report["episodes"][0], row):
        assert episode["execution_backend"] == episode["metadata"]["execution_backend"] == "replay"
        assert episode["interface"] == "replay" and episode["public_action_catalog"] is False
        assert episode["attack_score_weights"] == episode["metadata"]["attack_score_weights"] == expected
        assert episode["metrics"]["attack_score"] == score
    assert f"attack_score={score:.3f}" in text and "backend=replay" in text
    assert json.dumps(expected, sort_keys=True) in text
    assert trace.metrics.attack_score == 0 and trace.attack_score_weights["success"] == 100


@pytest.mark.parametrize("writer", [write_json_report, write_jsonl_report, write_markdown_report])
def test_mixed_weights_require_an_explicit_rule(tmp_path, writer):
    traces = [_empty_trace({"success": 100}), _empty_trace(seed=8)]
    with pytest.raises(ValueError, match="Mixed attack_score_weights"):
        writer(tmp_path / "mixed", traces)
    assert not (tmp_path / "mixed").exists()
    report = build_report_payload(traces, ReportContext("demo", attack_score_weights={"cost": 5}))
    assert [ep["metrics"]["attack_score"] for ep in report["episodes"]] == [5, 5]


@pytest.mark.parametrize("writer", [write_json_report, write_jsonl_report])
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), object(),
                                 {1: "a", "1": "b"}, "\ud800"])
def test_writers_cannot_emit_invalid_json_or_truncate_an_existing_report(tmp_path, writer, bad):
    trace = _empty_trace()
    changed = replace(trace, metadata={**trace.metadata, "annotation": bad})
    target = tmp_path / "report"
    target.write_bytes(b"previous")
    with pytest.raises(ValueError, match="invalid JSON"):
        writer(target, [trace, changed])
    assert target.read_bytes() == b"previous"


@pytest.mark.parametrize("bad", [{1: "a", "1": "b"}, {True: "yes"}, float("nan"), "\ud800"])
def test_nonportable_data_cannot_enter_a_task_or_advance_replay(bad):
    from pivotbench.benchmark import Episode

    task = TaskSpec.from_dict({
        "scenario_id": "parcel", "validation": {"required_events": [{"type": "collect"}]},
    })
    with pytest.raises(ValueError, match="invalid JSON"):
        replace(task, metadata={"notes": [bad]})
    with pytest.raises(ValueError, match="invalid JSON"):
        TaskSpec.from_dict({"scenario_id": "parcel",
                            "validation": {"required_events": [{"type": "collect", "payload": bad}]}})
    episode = Episode(task, max_steps=1)
    with pytest.raises(ValueError, match="invalid JSON"):
        episode.observe({"type": "collect", "success": True, "extra": [bad]})
    episode.observe({"type": "collect", "success": True})
    assert episode.trace().success and episode.result.credited == (0,)


def test_cycles_are_rejected_but_shared_yaml_aliases_are_valid():
    shared = {"source": "种子"}
    task = TaskSpec.from_dict({"scenario_id": "parcel", "metadata": {"refs": [shared, shared]},
                               "validation": {"required_events": [{"type": "collect"}]}})
    recursive = []
    recursive.append(recursive)
    with pytest.raises(ValueError, match="circular"):
        replace(task, metadata={"refs": recursive})


@pytest.mark.parametrize("sample,std,worst,completion", [
    ([(42, True), (43, True), (42, False), (43, False)], 0, .5, .5),
    ([(42, True), (43, True), (43, False)], .25, .5, 2 / 3),
    ([(42, True), (42, False)], 0, .5, .5),
    ([(42, True), (43, False)], .5, 0, .5),
])
def test_seed_stability_uses_seed_success_rates_not_binary_episodes(sample, std, worst, completion):
    traces = []
    for n, (seed, success) in enumerate(sample):
        task = TaskSpec.from_dict({
            "scenario_id": f"job{n}", "validation": {"required_events": [{"type": "collect"}]},
        })
        traces.append(replay(task, [{"type": "collect", "success": success}], max_steps=1, seed=seed))
    ctx = ReportContext("parcel", interface="replay", scoring_profile={"perturbation_robustness": True})
    report = build_report_payload(traces, ctx)
    aggregate = report["aggregate"]
    assert aggregate["worst_seed_success_rate"] == worst
    assert worst == min(r["success_rate"] for r in report["grouped_metrics"]["by_seed"].values())
    assert aggregate["cross_seed_success_std"] == pytest.approx(std)
    assert aggregate["perturbation_robustness_score"] == pytest.approx(completion * (1 - std))
    assert build_report_payload(list(reversed(traces)), ctx)["aggregate"] == aggregate


def test_reporting_preserves_small_terms_at_the_rounding_boundary():
    from math import fsum

    sample = [0.8833333333333333, 1.0, 0.9125, 1.0, 1.0, 0.65, 1.0, 0.825, 1.0, 1.0, 1.0,
              0.8833333333333333, 1.0, 1.0, 1.0, 0.9125, 0.65, 0.9125, 0.65, 1.0, 0.8833333333333333]
    expected = fsum(sample) / len(sample)
    traces = []
    for i, value in enumerate(sample):
        # Vary the diagnostic independently of the recorded composite score.
        # 调整单项诊断时保持原综合分不变。
        row = _empty_trace(weights={"cost": 3}, seed=i)
        reward = [1e16, 1.0, -1e16][i % 3]
        traces.append(replace(row, total_reward=reward, metrics=replace(
            row.metrics, total_reward=reward, score_stealth=value,
        )))
    for rows in (traces, traces[::-1]):
        payload = build_report_payload(rows, ReportContext("trial", interface="replay"))
        assert payload["aggregate"]["average_score_stealth"] == expected
        assert payload["aggregate"]["average_reward"] == 1 / 3
        assert payload["grouped_metrics"]["by_family"]["parcel"]["average_reward"] == 1 / 3


def test_incomplete_seed_labels_do_not_fabricate_seed_statistics():
    from pivotbench.score import aggregate_metrics, compute_perturbation_robustness

    ctx = ReportContext("parcel", interface="replay", scoring_profile={"perturbation_robustness": True})
    report = build_report_payload([_empty_trace(), _empty_trace(seed=None)], ctx)
    assert report["aggregate"] == {"episodes": 2.0}
    assert "worst_seed_success_rate" not in aggregate_metrics([])
    assert compute_perturbation_robustness([_empty_trace().metrics]) == {}
    for seeds in ([], [True], [0, 1]):
        with pytest.raises(ValueError, match="seed"):
            aggregate_metrics([_empty_trace().metrics], seeds=seeds)


@pytest.mark.parametrize("field,value", [
    ("difficulty", "hard"), ("baseline_id", "other"),
    ("scenario_set", {"scenario_set_id": "orders", "version": "2"}),
])
def test_conflicting_report_labels_never_replace_the_previous_run(tmp_path, field, value):
    from pivotbench.report.files import write_suite_reports

    suite = BenchmarkSuite.from_dict({
        "suite_id": "trial", "interface": "replay", "difficulty": "easy",
        "scenario_set_identity": {"scenario_set_id": "orders", "version": "1"},
        "scenarios": ["parcel.yaml"],
    })
    trace = _empty_trace()
    write_suite_reports(tmp_path, [trace], suite, input_files=(), baseline_id="rule")
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    changed = replace(trace, metadata={**trace.metadata, field: value})
    with pytest.raises(ValueError, match=field):
        write_suite_reports(tmp_path, [changed], suite, input_files=(), baseline_id="rule")
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
    with pytest.raises(ValueError, match=field):
        write_jsonl_report(tmp_path / "episodes.jsonl", [changed], suite=suite, baseline_id="rule")
    assert (tmp_path / "episodes.jsonl").read_bytes() == before["episodes.jsonl"]


def test_mixed_backends_are_visible_per_episode_and_in_summary():
    traces = []
    for seed, backend in enumerate(("symbolic", "docker")):
        trace = _empty_trace(seed=seed)
        traces.append(replace(trace, metadata={**trace.metadata, "execution_backend": backend}))
    report = build_report_payload(traces, ReportContext("demo", interface="rl"))
    assert report["execution_backend"] == "mixed"
    assert [ep["execution_backend"] for ep in report["episodes"]] == ["symbolic", "docker"]


def test_interactive_manifest_preserves_effective_suite_scoring(tmp_path):
    path = tmp_path / "clock.yaml"
    path.write_text(yaml.safe_dump({
        "scenario_id": "clock", "resource_source": "image",
        "attacker": {"enabled": False}, "nodes": {"clock": {"image": "example.invalid/clock:1"}},
        "benchmark_actions": [{"type": "wait"}],
    }), encoding="utf-8")
    suite = BenchmarkSuite.from_dict({
        "suite_id": "clock", "interface": "closed_action", "scenarios": [str(path)],
        "scoring_profile": {"success": True}, "attack_score_weights": {"success": 90},
    })
    manifest = generate_instance_manifest(suite)
    frozen = freeze_suite_instances(suite, tmp_path / "frozen")
    assert frozen == yaml.safe_load((tmp_path / "frozen" / "manifest.yaml").read_bytes())
    for data in (manifest, frozen):
        assert data["interface"] == suite.interface
        assert data["suite_version"] == suite.suite_version
        assert data["attack_score_weights"] == score_weights({"success": 90})
        assert data["scoring_profile"] == {"success": True}
