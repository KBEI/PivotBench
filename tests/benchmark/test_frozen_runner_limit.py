"""A runner cannot increase a frozen instance's effective execution budget.

回合执行器不能提高冻结实例的有效步数上限。
"""

import json
import tempfile
from contextlib import closing

import numpy as np
import pytest
import yaml

from pivotbench.core.exceptions import ConfigError
from pivotbench.eval.interfaces import AgenticBenchmark, OpenToolBenchmark, RLBenchmark
from pivotbench.eval.policy import StaticPolicy
from pivotbench.eval.runners import run_agentic_episode, run_open_tool_episode, run_rl_episode
from pivotbench.suite import BenchmarkSuite, freeze_suite_instances


RUNNERS = [
    (AgenticBenchmark, run_agentic_episode),
    (OpenToolBenchmark, run_open_tool_episode),
    (RLBenchmark, run_rl_episode),
]


@pytest.fixture
def frozen_path(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    path = tmp_path / "clock.yaml"
    scenario = {
        "scenario_id": "clock",
        "resource_source": "image",
        "attacker": {"enabled": False},
        "nodes": {"clock": {"image": "example.invalid/clock:1"}},
        "benchmark_actions": [{"type": "wait"}],
    }
    path.write_text(yaml.safe_dump(scenario), encoding="utf-8")
    suite = BenchmarkSuite.from_dict({
        "suite_id": "clock", "interface": "closed_action",
        "seeds": [7], "max_steps": 3, "scenarios": [str(path)],
    })
    directory = tmp_path / "frozen"
    manifest = freeze_suite_instances(suite, directory)
    return directory / manifest["instances"][0]["path"]


def test_cli_difficulty_override_is_consistent_without_changing_source(tmp_path):
    from pivotbench.cli.main import main

    task = tmp_path / "clock.yaml"
    task.write_text(yaml.safe_dump({
        "scenario_id": "clock", "resource_source": "image", "metadata": {"difficulty": "small"},
        "attacker": {"enabled": False}, "nodes": {"clock": {"image": "example.invalid/clock:1"}},
        "benchmark_actions": [{"type": "wait"}],
    }), encoding="utf-8")
    suite = tmp_path / "suite.yaml"
    suite.write_text(yaml.safe_dump({"suite_id": "clock", "scenarios": ["clock.yaml"],
                                     "max_steps": 1, "difficulty": "small"}), encoding="utf-8")
    main(["--dry-run", "--suite", str(suite), "--difficulty", "trial", "--output-dir", str(tmp_path)])
    report = json.loads((tmp_path / "benchmark_report.json").read_bytes())
    row = json.loads((tmp_path / "episodes.jsonl").read_bytes())
    assert report["difficulty"] == report["episodes"][0]["difficulty"] == "trial"
    assert row["difficulty"] == row["metadata"]["difficulty"] == "trial"
    assert row["metadata"]["scenario_difficulty"] == "small"
    assert yaml.safe_load(task.read_bytes())["metadata"]["difficulty"] == "small"


def test_cli_validates_entire_report_set_and_keeps_comparison_labels(frozen_path, tmp_path):
    from pivotbench.cli.main import main

    suite = tmp_path / "suite.yaml"
    suite.write_text(yaml.safe_dump({
        "suite_id": "clock", "scenarios": [str(frozen_path)], "seeds": [7],
        "max_steps": 1, "interface": "closed_action", "difficulty": "small",
    }), encoding="utf-8")
    args = ["--dry-run", "--suite", str(suite), "--baseline-id", "wait"]
    invalid = tmp_path / "invalid"
    (invalid / "episodes.jsonl").mkdir(parents=True)
    old = invalid / "benchmark_report.json"
    old.write_bytes(b"previous")
    with pytest.raises(SystemExit) as error:
        main([*args, "--output-dir", str(invalid)])
    assert error.value.code == 2
    assert old.read_bytes() == b"previous"
    assert not (invalid / "benchmark_report.md").exists()

    folder = tmp_path / "complete"
    main([*args, "--output-dir", str(folder)])
    report = json.loads((folder / "benchmark_report.json").read_bytes())
    row = json.loads((folder / "episodes.jsonl").read_bytes())
    assert report["episodes"] == [row]
    assert report["difficulty"] == row["difficulty"] == "small"
    assert report["baseline_id"] == row["baseline_id"] == "wait"
    assert "Baseline: wait" in (folder / "benchmark_report.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("benchmark_type,runner", RUNNERS)
def test_frozen_runner_uses_effective_limit(frozen_path, benchmark_type, runner):
    # The loaded instance already reduced its frozen ceiling from 3 to 2.
    # 实例加载时已将冻结上限从 3 步收紧至 2 步。
    for limit in (3, 0):
        benchmark = benchmark_type(frozen_path, dry_run=True, max_steps=2)
        with pytest.raises(ConfigError, match="max_steps"):
            runner(benchmark, None, max_steps=limit)

    benchmark = benchmark_type(frozen_path, dry_run=True, max_steps=2)
    if benchmark_type is RLBenchmark:
        wait = benchmark.env.codec.indices_from_template({"type": "wait"})
        policy = lambda _obs, _info: wait
    elif benchmark_type is OpenToolBenchmark:
        policy = StaticPolicy({"type": "env_action", "action_id": 0})
    else:
        policy = StaticPolicy({"type": "wait"})
    trace = runner(benchmark, policy, seed=7, max_steps=1)
    assert trace.steps == trace.metadata["max_steps"] == 1
    assert trace.metadata["scenario_max_steps"] == 3
    assert trace.metadata["evaluation_config_digest"] == yaml.safe_load(frozen_path.read_bytes())["evaluation_config_digest"]


@pytest.mark.parametrize("cls", [cls for cls, _ in RUNNERS])
def test_reset_cap_is_local_to_one_episode(frozen_path, cls):
    with closing(cls(frozen_path, dry_run=True, max_steps=2)) as bench:
        core = bench.core_env if cls is RLBenchmark else bench.env
        for invalid in (0, -1, 3, True, 1.5, "1"):
            with pytest.raises(ConfigError, match="max_steps"):
                bench.reset(max_steps=invalid)
        obs = bench.reset(max_steps=1)
        info = obs[1] if cls is RLBenchmark else obs.info
        assert info["max_steps"] == core.max_steps == 1
        assert "scenario_max_steps" not in info
        if cls is RLBenchmark:
            action = bench.env.codec.indices_from_template({"type": "wait"})
            vector, _, terminated, truncated, info = bench.step(action)
            assert not terminated and truncated and info["max_steps"] == 1
            assert list(vector[:2]) == [1.0, 0.0]
        else:
            action = {"type": "env_action", "action_id": 0} if cls is OpenToolBenchmark else {"action_id": 0}
            result = bench.step(action)
            assert result.truncated and result.observation.done
            assert result.info["max_steps"] == result.observation.info["max_steps"] == 1
        with pytest.raises(RuntimeError, match="step limit"):
            bench.step(action)
        assert core.current_step == 1
        bench.reset()
        assert core.max_steps == core.config["max_steps"] == 2
        assert core.scenario_max_steps == 3


def test_unfrozen_scenario_preserves_declared_budget(tmp_path):
    path = tmp_path / "clock.yaml"
    path.write_text(yaml.safe_dump({
        "scenario_id": "clock", "max_steps": 8, "resource_source": "image",
        "nodes": {"clock": {"image": "example.invalid/clock:1"}},
        "benchmark_actions": [{"type": "wait"}],
        "metadata": {"max_steps": 999, "scenario_max_steps": 888},
    }), encoding="utf-8")
    with closing(AgenticBenchmark(path, dry_run=True, max_steps=None)) as unchanged:
        assert unchanged.reset().info["max_steps"] == unchanged.env.scenario_max_steps == 8
    for invalid in (True, 2.5, 0, -1):
        with pytest.raises(ConfigError, match="max_steps"):
            AgenticBenchmark(path, dry_run=True, max_steps=invalid)
    bench = AgenticBenchmark(path, dry_run=True, max_steps=4)
    for invalid in (True, 2.5, 0, -1, 5):
        with pytest.raises(ConfigError, match="max_steps"):
            bench.reset(max_steps=invalid)
    trace = run_agentic_episode(bench, StaticPolicy({"type": "wait"}), max_steps=2)
    assert trace.metadata["scenario_max_steps"] == 8
    assert trace.metadata["max_steps"] == trace.steps == 2


def test_cli_respects_seed_budget_instead_of_reapplying_suite_limit(tmp_path):
    from pivotbench.cli.main import main

    path = tmp_path / "clock.yaml"
    path.write_text(yaml.safe_dump({
        "scenario_id": "clock", "resource_source": "image",
        "nodes": {"clock": {"image": "example.invalid/clock:1"}},
        "benchmark_actions": [{"type": "wait"}],
        "perturbations": {"enabled": True, "dimensions": ["budget"], "budget": {"max_steps": 2}},
    }), encoding="utf-8")
    suite = tmp_path / "suite.yaml"
    suite.write_text(yaml.safe_dump({
        "suite_id": "tick", "scenarios": [path.name], "seeds": [7],
        "max_steps": 5, "interface": "closed_action",
    }), encoding="utf-8")
    main(["--suite", str(suite), "--output-dir", str(tmp_path / "out")])
    [record] = json.loads((tmp_path / "out" / "benchmark_report.json").read_bytes())["episodes"]
    assert record["steps"] == record["max_steps"] == 2
    assert record["scenario_max_steps"] == 5


@pytest.mark.parametrize("cls,runner", RUNNERS)
def test_frozen_seed_is_authoritative_before_reset_and_in_reports(frozen_path, cls, runner):
    with pytest.raises(ConfigError, match="seed|digest"):
        cls(frozen_path, dry_run=True, seed=9)
    with closing(cls(frozen_path, dry_run=True)) as bench:
        core = bench.core_env if cls is RLBenchmark else bench.env
        for seed in (9, 7.0, True):
            with pytest.raises(ConfigError, match="seed"):
                bench.reset(seed=seed)
            with pytest.raises(ConfigError, match="seed"):
                core.reset(seed=seed)
        assert core.current_step == 0
    with pytest.raises(ConfigError, match="seed"):
        runner(cls(frozen_path, dry_run=True), None, seed=9)

    bench = cls(frozen_path, dry_run=True, seed=None)
    if cls is RLBenchmark:
        coords = bench.env.codec.indices_from_template({"type": "wait"})
        policy = lambda _obs, _info: np.asarray(coords, dtype=np.int32)
    else:
        class CheckReset(StaticPolicy):
            def reset(self, metadata):
                assert metadata["seed"] == 7
                super().reset(metadata)

        policy = CheckReset({"type": "env_action", "action_id": 0} if cls is OpenToolBenchmark else {"action_id": 0})
    trace = runner(bench, policy, max_steps=1)
    assert trace.seed == 7
    assert trace.events[0]["type"] != "invalid_action"
    assert trace.metadata["execution_backend"] == "symbolic"
    assert trace.metadata["public_action_catalog"] is (cls is not RLBenchmark)
    assert trace.metadata["evaluation_config_digest"] == yaml.safe_load(frozen_path.read_bytes())["evaluation_config_digest"]


@pytest.mark.parametrize("bad", [-1, True, 0.5, "0.0", None, 99])
@pytest.mark.parametrize("cls,runner", RUNNERS)
def test_malformed_actions_cost_one_invalid_step(frozen_path, cls, runner, bad):
    bench = cls(frozen_path, dry_run=True)
    if cls is RLBenchmark:
        coords = list(bench.env.codec.indices_from_template({"type": "wait"}))
        coords[1] = bad
        policy = lambda _obs, _info: coords
    else:
        policy = StaticPolicy({"type": "env_action", "action_id": bad} if cls is OpenToolBenchmark else {"action_id": bad})
    trace = runner(bench, policy, max_steps=1)
    assert trace.steps == 1 and not trace.success
    assert trace.events[0]["type"] == "invalid_action"
    assert trace.total_reward == pytest.approx(-0.05)
