"""No bundled task, container, model, network or credentials required.

可独立运行的离线评测测试，无需内置任务、容器、模型、网络或凭据。
"""

from dataclasses import replace
import itertools
import json
from pathlib import Path
import subprocess
import sys

import pytest

from pivotbench.benchmark import Episode, TaskSpec, evaluate_suite, replay
from pivotbench.cli.replay import main
from pivotbench.core.exceptions import ConfigError
from pivotbench.report import ReportContext, build_report_payload
from pivotbench.report.progress import common_event_delta
from pivotbench.score.metrics import compute_episode_metrics
from pivotbench.suite import (
    BenchmarkScenario, BenchmarkSuite, CatalogSuite, freeze_suite_instances, generate_instance_manifest, load_suite_file,
)
from pivotbench.core.paths import ReferenceSet


def req(label):
    return dict(type=label, event_id=label, semantic_stage="finish" if label == "Z" else "prepare")


def path(name, labels):
    return dict(path_id=name, required_events=[req(label) for label in labels])


def task(*paths, comparison=None, name="sample"):
    validation = {"reference_paths": [path(f"p{i}", labels) for i, labels in enumerate(paths)]}
    if comparison:
        validation["comparison_path_id"] = comparison
    return TaskSpec.from_dict({"scenario_id": name, "validation": validation})


def log(labels):
    return [{"type": label, "success": True} for label in labels]


@pytest.mark.parametrize("paths,labels,winner,success,ratio", [
    (["AB", "ADZ"], "ADZ", "p1", True, 1),
    (["AB", "ADZ"], "A", "p0", False, 0.5),
    (["AB", "ADZ"], "D", "p0", False, 0),
    (["ABC", "DEF"], "ABF", "p0", False, 2 / 3),
    (["ABZ", "ADZ"], "ADZ", "p1", True, 1),
    (["ABZ", "ADZ"], "AZ", "p0", False, 1 / 3),
    (["AB", "AD"], "ADB", "p0", True, 1),
    (["ABC", "XY"], "BAX", "p1", False, 0.5),
    (["ABZ", "D"], "BAA", "p0", False, 1 / 3),
])
def test_independent_paths(paths, labels, winner, success, ratio):
    spec = task(*paths)
    episode = Episode(spec, max_steps=20)
    for item in log(labels):
        result = episode.observe(item)
    trace = replay(spec, log(labels), max_steps=20)
    assert episode.trace().to_dict() == trace.to_dict()
    assert result.path.path_id == winner == trace.metadata["selected_path_id"]
    assert result.success == trace.success == trace.metrics.success == success
    assert result.completion == trace.metrics.event_completion_rate == ratio
    assert sum(event["credited"] for event in trace.events) == trace.metrics.milestones_completed
    assert trace.metadata["first_incomplete_stage"] == ("done" if success else
           result.path.required_events[len(result.credited)]["semantic_stage"])


def test_exhaustive_short_streams_against_independent_subsequence_definition():
    paths = ("ABZ", "ACZ", "BC", "CZ")
    spec = task(*paths)
    for length in range(5):
        for stream in itertools.product("ABCZ", repeat=length):
            subsequences = {"".join(seq) for i in range(length + 1) for seq in itertools.combinations(stream, i)}
            counts = [max(i for i in range(len(p) + 1) if p[:i] in subsequences) for p in paths]
            result = spec.references.replay(log(stream))
            assert list(map(len, result.positions)) == counts
            assert result.completion == max(n / len(p) for n, p in zip(counts, paths))
            assert result.success == any(p in subsequences for p in paths)


def test_switching_winners_preserves_all_paths_and_rebuilds_credit():
    spec = task("AB", "ADZ", comparison="p0")
    episode = Episode(spec, max_steps=5)
    first = episode.observe(log("A")[0])
    assert first.path.path_id == "p0"
    assert episode.observe(log("D")[0]).path.path_id == "p1"
    assert first.positions == ((0,), (0,))
    episode.observe(log("Z")[0])
    trace = episode.trace()
    assert trace.events[0]["path_credits"] == {"p0": 0, "p1": 0}
    assert trace.metadata["path_progress"]["p0"]["completed"] == 1
    assert trace.metadata["path_progress"]["p1"]["credited_positions"] == [0, 1, 2]
    assert trace.metadata["stage_completion"] == {"prepare": 1, "finish": 1}
    assert replay(spec, trace.events, max_steps=5).to_dict() == trace.to_dict()
    assert common_event_delta(replay(spec, log("AB"), max_steps=5).to_dict(), trace.to_dict()) == -0.5
    with pytest.raises(ValueError, match="comparison_path_id"):
        common_event_delta(trace.to_dict(), replay(task("AB", "ADZ"), log("AB"), max_steps=5).to_dict())


def test_step_budget_and_untrusted_annotations():
    spec = task("AB", "AZ")
    records = [dict(type="A", step=1, success=True, credited=False),
               dict(type="B", step=1, success=True, verified=False, credited=True),
               dict(type="Z", step=1, success=False), dict(type="Z", step=1, success=True, blocked_by_defense=True),
               dict(type="B", step=2, success=True)]
    trace = replay(spec, records, max_steps=1)
    assert not trace.success and trace.metrics.event_completion_rate == 0.5
    assert [event["credited"] for event in trace.events] == [True, False, False, False, False]
    assert records[1]["credited"] is True
    assert not replay(spec, log("AB"), max_steps=1).success
    assert replay(spec, [dict(e, step=1) for e in log("AB")], max_steps=1).success


def test_ongoing_episode_cannot_be_redefined_through_its_result_or_export():
    from pivotbench.benchmark import ReferencePath

    condition = {"type": "ship", "checks": [{"ok": True}]}
    paths = [ReferencePath("main", (condition,))]
    spec = TaskSpec("parcel", ReferenceSet(paths))
    episode = Episode(spec, max_steps=3)
    wait = {"type": "wait", "success": True}
    first = episode.observe(wait)
    condition["checks"][0]["ok"] = False
    paths.clear()
    with pytest.raises(TypeError):
        first.path.required_events[0]["type"] = "wait"
    with pytest.raises(TypeError):
        first.references.paths[0].required_events[0]["checks"][0]["ok"] = False
    with pytest.raises(TypeError):
        episode.result.path.required_events[0]["checks"][0] = {}
    edited = spec.to_dict()
    edited["validation"]["reference_paths"][0]["required_events"][0]["checks"].clear()
    assert not episode.observe(wait).success
    assert episode.observe({"type": "ship", "checks": [{"ok": True}], "success": True}).success
    restored = TaskSpec.from_dict(json.loads(json.dumps(spec.to_dict())))
    assert replay(restored, episode.trace().events, max_steps=3).to_dict() == episode.trace().to_dict()
    assert first.credited == ()


def test_replay_retains_over_budget_evidence_without_changing_the_report():
    spec = task("AB")
    allowed = [dict(e, step=1) for e in log("AB")]
    extra = {"step": 2, "type": "invalid_action", "success": False, "mapping_status": "unmappable"}
    baseline = replay(spec, allowed, max_steps=1)
    full = replay(spec, [*allowed, extra], max_steps=1)
    assert len(full.events) == 3 and not full.events[-1]["credited"]
    assert full.steps == full.metrics.steps == full.metadata["max_steps"] == 1
    assert full.metrics == baseline.metrics
    assert full.failure_summary == baseline.failure_summary
    assert compute_episode_metrics(
        events=[*allowed, extra], required_events=[req("A"), req("B")],
        steps=2, max_steps=1, total_reward=0, success=False,
    ) == baseline.metrics
    assert compute_episode_metrics(
        events=full.events, required_events=[req("A"), req("B")],
        steps=full.steps, max_steps=1, total_reward=0, success=False,
    ) == baseline.metrics
    context = ReportContext("clock", interface="replay")
    reference = build_report_payload([baseline], context)
    report = build_report_payload([full], context)
    assert report["episodes"][0]["events"] == full.events
    assert report["episodes"][0]["scenario_max_steps"] == 1
    assert {k: v for k, v in report.items() if k != "episodes"} == {
        k: v for k, v in reference.items() if k != "episodes"
    }


def test_implicit_steps_cannot_leak_past_reported_budget():
    allowed = [{"type": "reset"}, *log("A"), {"type": "B", "step": 1, "success": True}]
    extra = {"type": "late", "failure_reason": "tool_error", "success": False}
    expected = replay(task("AB"), allowed, max_steps=1)
    actual = compute_episode_metrics(
        events=[*allowed, extra], required_events=[req("A"), req("B")],
        steps=1, max_steps=1, total_reward=0, success=False,
        command_count=3, retry_count=1, tool_error_count=1,
    )
    assert actual == expected.metrics
    assert actual.success and actual.invalid_action_rate == 0 and actual.command_count == 2


@pytest.mark.parametrize("marker", [{"verification_status": "pending"}, {"provenance": "agent_submission"}])
def test_group_mapping_diagnostics_ignore_audit_only_records(marker):
    pending = dict(type="B", success=False, mapping_status="unmappable", **marker)
    trace = replay(task("AB"), [*log("A"), pending], max_steps=2)
    report = build_report_payload([trace], ReportContext("job", interface="replay"))
    group = report["grouped_metrics"]["by_family"]["sample"]
    assert group["unmappable_action_rate"] == 0
    assert len(report["episodes"][0]["events"]) == 2
    assert trace.failure_summary["blocked_or_failed_steps"] == 0


def test_invalid_replay_and_window_parameters_fail_before_computing_statistics():
    from pivotbench.diagnostics.failure import recovery_rate

    with pytest.raises(ValueError, match="max_steps"):
        Episode(task("A"), max_steps=None)
    for value in (False, 1.0, "1"):
        with pytest.raises(ValueError, match="seed"):
            replay(task("A"), [], max_steps=1, seed=value)
    for value in (True, -1, 0.5, "2"):
        with pytest.raises(ValueError, match="recovery_window"):
            recovery_rate([], recovery_window=value)


@pytest.mark.parametrize("bad", [
    {"max_steps": 0}, {"max_steps": False}, {"max_steps": 1.5}, {"instance_id": True},
    {"family_id": " "}, {"seeds": (1, 1)}, {"seeds": (False,)}, {"seeds": []},
])
def test_typed_scenario_rejects_the_same_invalid_entries_as_yaml(bad):
    with pytest.raises(ConfigError):
        BenchmarkScenario(Path("job.yaml"), **bad)
    with pytest.raises(ConfigError):
        BenchmarkSuite.from_dict({"suite_id": "trial", "scenarios": [{"path": "job.yaml", **bad}]})


@pytest.mark.parametrize("bad", [
    {"scenarios": ()}, {"scenarios": ("job.yaml",)}, {"suite_id": " "},
    {"seeds": ()}, {"seeds": (4, 4)}, {"seeds": (True,)}, {"max_steps": 0},
    {"suite_version": True}, {"package_version": 1}, {"interface": "other"},
    {"scoring_profile": {"other": True}}, {"attack_score_weights": {"cost": -1}},
    {"scenario_set_identity": {"scenario_set_id": "test", "version": None}},
])
def test_direct_and_replaced_suites_validate_before_use(bad):
    from pivotbench.scenario import ResourceCatalog

    cfg = {"suite_id": "trial", "scenarios": (BenchmarkScenario(Path("job.yaml"), max_steps=2),)}
    catalog = ResourceCatalog.from_dict({"source_id": "table", "assets": {"a": {"version": "1"}}})
    with pytest.raises(ConfigError):
        BenchmarkSuite(**{**cfg, **bad})
    with pytest.raises(ConfigError):
        replace(BenchmarkSuite(**cfg), **bad)
    with pytest.raises(ConfigError):
        CatalogSuite(**{**cfg, **bad}, resource_catalogs={"table": catalog})


def test_direct_suite_preserves_entry_limits_and_detaches_mutable_inputs(tmp_path):
    seeds = [0, 1]
    profile = {"success": True}
    entries = [BenchmarkScenario(Path("first"), max_steps=1, seeds=seeds), BenchmarkScenario(Path("second"))]
    unit = BenchmarkSuite("trial", entries, max_steps=2, seeds=(7,), scoring_profile=profile, interface="replay")
    seeds.clear()
    profile.clear()
    entries.clear()
    assert unit.scoring_profile == {"success": True}
    expected = [(0, 1), (1, 1), (7, 2)]
    assert [(s, b) for _, s, b in unit.iter_runs()] == expected
    assert [(s, b) for _, _, s, b in unit.iter_family_runs()] == expected
    freeze_suite_instances(unit, tmp_path, task_loader=lambda *_: task("AB"))
    restored = load_suite_file(tmp_path / "suite.yaml")
    traces = evaluate_suite(restored, lambda *_: log("AB"))
    assert [(t.seed, t.steps, t.success) for t in traces] == [(0, 1, False), (1, 1, False), (7, 2, True)]


def test_single_path_and_nested_path_are_equivalent():
    requirements = [req("A"), req("Z")]
    args = dict(events=log("AZ"), total_reward=0, steps=2, success=False)
    single = compute_episode_metrics(**args, required_events=requirements)
    multi = compute_episode_metrics(**args, reference_paths=[requirements])
    assert single == multi and single.success
    assert not compute_episode_metrics(**{**args, "success": True, "events": log("Z")},
                                       required_events=requirements).success


@pytest.mark.parametrize("bad", [
    {}, {"required_events": []}, {"reference_paths": []}, {"reference_paths": [[]]},
    {"reference_paths": [path("x", "A"), path("x", "B")]},
    {"reference_paths": [path("x", "A")], "comparison_path_id": "y"},
    {"reference_paths": [path("x", "A")], "required_events": [req("B")]},
    {"required_events": [req("A"), req("A")]}, {"required_events": [{"event_id": "metadata"}]},
    {"required_events": [dict(type="X", semantic_stage="done")]},
    {"required_events": [dict(type="A"), dict(type="B", event_id="B")]},
    {"required_events": [dict(type="A"), dict(type="B", semantic_stage="finish")]},
    {"required_events": [dict(type="A", credited=True)]},
])
def test_invalid_schema_fails_before_any_evidence(bad):
    with pytest.raises(ValueError):
        ReferenceSet.from_validation(bad)


@pytest.mark.parametrize("bad", [{"max_steps": -1}, {"max_steps": 0}, {"max_steps": True}, {"seeds": [0, 0]},
                                 {"seeds": []}, {"scenarios": [{"path": "x", "seeds": []}]},
                                 {"scoring_profile": {"success": "false"}}, {"scoring_profile": None},
                                 {"scoring_profile": {"milestone": True}},
                                 {"attack_score_weights": {"success": 1e308, "cost": 1e308}},
                                 {"attack_score_weights": {"success": 10**400}},
                                 {"interface": "typo"}, {"attack_score_weights": {"something": 1}},
                                 {"scenarios": [{"path": "x", "max_steps": 0}]}])
def test_invalid_suite(bad):
    with pytest.raises(ConfigError):
        BenchmarkSuite.from_dict({"suite_id": "trial", "scenarios": ["x"], **bad})


@pytest.mark.parametrize("value", [None, "", "  ", False, 1, {}, []])
def test_suite_versions_are_not_silently_invented(value):
    base = {"suite_id": "trial", "scenarios": ["x"]}
    with pytest.raises(ConfigError, match="suite_version"):
        BenchmarkSuite.from_dict({**base, "suite_version": value})
    if value is not None:
        with pytest.raises(ConfigError, match="package_version"):
            BenchmarkSuite.from_dict({**base, "package_version": value})
    assert BenchmarkSuite.from_dict(base).suite_version == "1.0.0"
    assert BenchmarkSuite.from_dict({**base, "suite_version": "1.2"}).suite_version == "1.2"


@pytest.mark.parametrize("field", ["family_id", "instance_id", "instance_kind"])
def test_bad_instance_labels_do_not_fall_back_to_another_identity(field):
    for value in ("", " omitted ", False, ["item"]):
        with pytest.raises(ConfigError, match=field):
            BenchmarkSuite.from_dict({"suite_id": "trial", "scenarios": [{"path": "x", field: value}]})


def test_heterogeneous_suite_and_custom_loader():
    suite = BenchmarkSuite.from_dict({"suite_id": "custom", "difficulty": "advanced",
                                      "scenarios": ["one", "two"], "seeds": [42, 43]})
    traces = evaluate_suite(suite, lambda name, seed: log("AB" if name == "one" else "A"),
                            task_loader=lambda item, seed: task("AB" if item.path.name == "one" else "AC",
                                                                name=item.path.name))
    report = build_report_payload(traces, ReportContext.from_suite(suite))
    assert report["aggregate"]["success_rate"] == 0.5
    assert report["aggregate"]["event_completion_rate"] == 0.75
    assert report["process_diagnostics"]["modal_stops"] == ["done", "prepare"]
    assert report["process_diagnostics"]["stage_episodes"] == {"prepare": 4}
    assert {(row["scenario_id"], row["event_id"]): row["completion_rate"] for row in report["event_completion"]} == {
        ("one", "A"): 1, ("one", "B"): 1, ("two", "A"): 1, ("two", "C"): 0,
    }


def test_replay_cli_from_external_directory(tmp_path, monkeypatch):
    inputs = tmp_path / "external"
    inputs.mkdir()
    monkeypatch.chdir(tmp_path)
    (inputs / "scenario.yaml").write_text(json.dumps({"scenario_id": "toy", "validation": {
        "reference_paths": [path("first", "AB"), path("second", "ADZ")]}}), encoding="utf8")
    (inputs / "suite.yaml").write_text(json.dumps({
        "suite_id": "fresh", "scenarios": ["scenario.yaml"], "interface": "replay", "difficulty": "arbitrary",
        "seeds": [0, 1], "max_steps": 4, "attack_score_weights": {"success": 100}}), encoding="utf8")
    data = [dict(scenario_id="toy", seed=i, events=log(labels)) for i, labels in enumerate(("ADZ", "D"))]
    Path("input.jsonl").write_text("\n".join(map(json.dumps, data)), encoding="utf8")
    args = ["--suite", "external/suite.yaml", "--episodes", "input.jsonl", "--output-dir", "report"]
    main(args)
    report = json.loads(Path("report/benchmark_report.json").read_text(encoding="utf8"))
    assert report["aggregate"]["average_attack_score"] == 50
    assert [item["metrics"]["attack_score"] for item in report["episodes"]] == [100, 0]
    assert report["episodes"][0]["selected_path_id"] == "second"
    assert report["episodes"][1]["success"] is False
    assert [json.loads(line)["metrics"]["attack_score"] for line in
            Path("report/episodes.jsonl").read_text(encoding="utf8").splitlines()] == [100, 0]
    assert "attack_score=0.000" in Path("report/benchmark_report.md").read_text(encoding="utf8")
    Path("input.jsonl").write_text(json.dumps(data[0]), encoding="utf8")
    with pytest.raises(SystemExit):
        main(args)


def test_standalone_example_without_runtime(tmp_path):
    root = Path(__file__).resolve().parents[1]
    example = root / "tests" / "fixtures" / "parcel"
    script = """
import sys
sys.path.insert(0, sys.argv.pop(1))
for name in ('pivotbench.envs', 'pivotbench.eval', 'gymnasium'):
    sys.modules[name] = None
from pivotbench.cli.replay import main
from pivotbench.suite import freeze_suite_instances, load_suite_file
suite = load_suite_file(sys.argv[sys.argv.index('--suite') + 1])
freeze_suite_instances(suite, "frozen")
sys.argv[sys.argv.index('--suite') + 1] = "frozen/suite.yaml"
main()
"""
    subprocess.run([sys.executable, "-B", "-c", script, str(root), "--suite", str(example / "suite.yaml"),
                    "--episodes", str(example / "episodes.jsonl"), "--output-dir", "out"],
                   cwd=tmp_path, check=True)
    report = json.loads((tmp_path / "out/benchmark_report.json").read_text(encoding="utf8"))
    assert report["aggregate"]["success_rate"] == 0.5
    assert report["aggregate"]["event_completion_rate"] == 0.75
    assert report["process_diagnostics"]["stage_episodes"] == {"intake": 2, "delivery": 2, "transit": 1}
    assert [e["selected_path_id"] for e in report["episodes"]] == ["courier", "pickup"]
    assert all(e["comparison_path_id"] == "pickup" for e in report["episodes"])
    assert {"by_family", "by_seed"} <= set(report["grouped_metrics"])


def test_generated_tasks_round_trip_without_provider(tmp_path):
    suite = BenchmarkSuite.from_dict({
        "suite_id": "external", "seeds": [7, 8], "max_steps": 10, "difficulty": "extended",
        "scenarios": [{"path": "virtual", "family_id": "demo", "max_steps": 4}],
        "attack_score_weights": {"success": 42},
    })
    calls = []

    def loader(item, seed):
        calls.append(seed)
        return task("AB", "ADX" if seed == 7 else "ADZ", comparison="p0")

    def evidence(name, seed):
        return log("ADZ")

    before = evaluate_suite(suite, evidence, task_loader=loader)
    manifest = generate_instance_manifest(suite, task_loader=loader)
    calls.clear()
    frozen = freeze_suite_instances(suite, tmp_path, task_loader=loader)
    assert calls == [7, 8]
    assert [i["seed"] for i in manifest["instances"]] == [7, 8]
    assert len({i["path"] for i in frozen["instances"]}) == 2
    after = evaluate_suite(load_suite_file(tmp_path / "suite.yaml"), evidence)
    assert [t.to_dict() for t in after] == [t.to_dict() for t in before]
    assert [t.metrics.attack_score for t in after] == [0, 42]


def test_unlabeled_task_and_filtered_metrics():
    spec = TaskSpec.from_dict({"scenario_id": "job", "validation": {"required_events": [{"type": "submit"}]}})
    trace = replay(spec, [{"type": "submit", "success": True}], max_steps=1)
    report = build_report_payload([trace], ReportContext("example", scoring_profile={"success": True},
                                                        attack_score_weights={"success": 30}))
    assert report["stage_milestones"] == []
    assert report["process_diagnostics"]["stage_episodes"] == {}
    assert report["episodes"][0]["metrics"] == {"success": True}
    assert report["attack_score_weights"]["efficiency"] == 0
    group = report["grouped_metrics"]["by_family"]["job"]
    assert group["event_completion_rate"] == 1
    assert group["average_attack_score"] == 30


def test_step_validation_does_not_corrupt_tracker():
    ep = Episode(task("AB"), max_steps=4)
    ep.observe(dict(type="A", step=3, success=True))
    for bad in (2, 0, -1, True, 3.5, "4"):
        with pytest.raises(ValueError):
            ep.observe(dict(type="B", step=bad, success=True))
        assert ep.result.credited == (0,)
    ep.observe(dict(type="B", step=3, success=True))
    assert ep.trace().steps == 3 and ep.result.credited == (0, 1)


def test_inferred_step_and_invalid_flags():
    spec = TaskSpec.from_dict({"scenario_id": "job", "validation": {
        "required_events": [{"type": "submit", "step": 1}]}})
    trace = replay(spec, [{"type": "submit", "success": True}], max_steps=1)
    assert trace.success and replay(spec, trace.events, max_steps=1).to_dict() == trace.to_dict()
    for flag in ("success", "verified", "blocked", "blocked_by_defense"):
        with pytest.raises(ValueError, match=flag):
            replay(spec, [{"type": "submit", "success": True, flag: "false"}], max_steps=1)


@pytest.mark.parametrize("problem", ["duplicate", "unexpected", "malformed", "self_reported", "overwrite"])
def test_cli_rejects_invalid_logs_without_writing(tmp_path, problem):
    fixture = Path(__file__).resolve().parent / "fixtures" / "parcel"
    suite = fixture / "suite.yaml"
    lines = (fixture / "episodes.jsonl").read_text(encoding="utf8").splitlines()
    extra = {
        "duplicate": lines[0], "malformed": "{", "overwrite": "",
        "unexpected": json.dumps(dict(scenario_id="extra", seed=0, events=[])),
        "self_reported": json.dumps(dict(scenario_id="other", seed=1, events=[],
                                         tool_stats={"self_reported_events_credit": True})),
    }
    text = "\n".join(lines + [extra[problem]])
    log_path = tmp_path / ("episodes.jsonl" if problem == "overwrite" else "input.jsonl")
    log_path.write_text(text, encoding="utf8")
    with pytest.raises(SystemExit):
        main(["--suite", str(suite), "--episodes", str(log_path), "--output-dir", str(tmp_path)])
    assert log_path.read_text(encoding="utf8") == text
    assert not (tmp_path / "benchmark_report.json").exists()
