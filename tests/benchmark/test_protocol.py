"""Protocol identity and freeze integrity on a synthetic, offline task.

用合成离线任务检查协议标识与冻结实例的完整性。
"""

from copy import deepcopy

import pytest
import yaml

from pivotbench.core.exceptions import ConfigError
from pivotbench.core.protocol import evaluation_config_digest, resolve_evaluation_protocol
from pivotbench.envs.enterprise.scenario import load_scenario_config
from pivotbench.suite import BenchmarkSuite, freeze_suite_instances


STANDARD = {"name": "standard", "version": "1.0.0", "strict_rl_action_semantics": False}
CUSTOM = {"name": "custom", "version": "1.0.0", "strict_rl_action_semantics": True}


def _clock_config():
    return {
        "scenario_id": "clock", "seed": 8, "resource_source": "image",
        "attacker": {"enabled": False}, "nodes": {"clock": {"image": "example.invalid/clock:1"}},
        "benchmark_actions": [{"type": "wait"}],
    }


@pytest.mark.parametrize("key,value", [
    ("seed", 1.25), ("seed", True), ("seed", "3"),
    ("scenario_id", False), ("scenario_id", " clock"), ("scenario_id", None),
])
def test_scenario_inputs_cannot_silently_change_identity(tmp_path, key, value):
    source = tmp_path / "clock.yaml"
    source.write_text(yaml.safe_dump({**_clock_config(), key: value}), encoding="utf-8")
    with pytest.raises(ConfigError, match=key):
        load_scenario_config(source, dry_run=True)
    source.write_text(yaml.safe_dump(_clock_config()), encoding="utf-8")
    assert load_scenario_config(source, dry_run=True, seed=None)["seed"] == 8


@pytest.mark.parametrize("mismatch", [False, True])
def test_evaluation_and_freeze_require_one_real_scenario_per_seed(tmp_path, capsys, mismatch):
    from pivotbench.cli.main import main

    source = tmp_path / "clock.yaml"
    source.write_text(yaml.safe_dump(_clock_config()), encoding="utf-8")
    copy = tmp_path / "same.yaml"
    copy.write_bytes(source.read_bytes())
    items = [{"path": source.name, "scenario_id": "other"}] if mismatch else [source.name, copy.name]
    suite = tmp_path / "suite.yaml"
    suite.write_text(yaml.safe_dump({
        "suite_id": "tick", "scenarios": items, "seeds": [8],
        "max_steps": 1, "interface": "closed_action",
    }), encoding="utf-8")
    expected = "Scenario ID mismatch" if mismatch else "Duplicate scenario and seed"
    with pytest.raises(ValueError, match=expected):
        freeze_suite_instances(suite, tmp_path / "frozen")
    assert not (tmp_path / "frozen" / "manifest.yaml").exists()
    with pytest.raises(SystemExit) as error:
        main(["--suite", str(suite), "--dry-run", "--output-dir", str(tmp_path / "out")])
    assert error.value.code == 2 and expected in capsys.readouterr().err
    assert not (tmp_path / "out" / "benchmark_report.json").exists()


def test_protocol_is_independent_of_names_metadata_and_resources():
    for source in ("image", "local", "vulhub"):
        config = {
            "scenario_id": "standard",
            "resource_source": source,
            "metadata": {"benchmark": "standard", "schema_version": "standard_protocol_v1"},
        }
        assert resolve_evaluation_protocol(config) == CUSTOM
        assert resolve_evaluation_protocol({**config, "evaluation_protocol": {"name": "standard"}}) == STANDARD
        assert resolve_evaluation_protocol({"evaluation_protocol": CUSTOM}) == CUSTOM


@pytest.mark.parametrize("version", ["1", "v1", "1.0", "1.0.0"])
def test_first_protocol_version_normalizes_before_freezing(version):
    for canonical in (STANDARD, CUSTOM):
        raw = {"name": canonical["name"], "version": version}
        assert resolve_evaluation_protocol({"evaluation_protocol": raw}) == canonical


@pytest.mark.parametrize("protocol", [
    {}, {"name": "unknown"}, {"name": "standard", "version": "99"},
    {"name": "custom", "version": "99"}, {"name": "custom", "other": False},
])
def test_invalid_protocol_never_falls_back(protocol):
    with pytest.raises(ConfigError):
        resolve_evaluation_protocol({"evaluation_protocol": protocol})


@pytest.mark.parametrize("protocol", [STANDARD, CUSTOM])
def test_frozen_semantics_and_budget(tmp_path, protocol):
    source = tmp_path / "clock.yaml"
    task = {
        "scenario_id": "clock", "evaluation_protocol": protocol,
        "resource_source": "image", "attacker": {"enabled": False},
        "nodes": {"clock": {"image": "example.invalid/clock:1"}},
        "benchmark_actions": [{"type": "wait"}],
        "rewards": {"step": -1}, "metadata": {"benchmark": "clock"},
    }
    source.write_text(yaml.safe_dump(task), encoding="utf-8")
    suite = BenchmarkSuite.from_dict({
        "suite_id": "tick", "seeds": [7], "max_steps": 3, "scenarios": [str(source)],
    })
    folder = tmp_path / "snapshot"
    [entry] = freeze_suite_instances(suite, folder)["instances"]
    path = folder / entry["path"]
    initial = load_scenario_config(source, dry_run=True, seed=7, max_steps=3)
    loaded = load_scenario_config(path, dry_run=True, max_steps=2)
    assert initial["evaluation_protocol"] == entry["evaluation_protocol"] == loaded["evaluation_protocol"] == protocol
    assert loaded["max_steps"] == 2 and loaded["frozen_max_steps"] == 3
    assert evaluation_config_digest(initial) == entry["evaluation_config_digest"] == evaluation_config_digest(loaded)
    from pivotbench.eval.runners.trace import trace_scenario_metadata

    for config, frozen in ((initial, False), (loaded, True)):
        before = deepcopy(config)
        meta = trace_scenario_metadata(config)
        assert meta["configuration_frozen"] is frozen
        assert meta["scenario_seed"] == 7
        assert meta["evaluation_config_digest"] == entry["evaluation_config_digest"]
        assert config == before
    assert trace_scenario_metadata(dict(initial, seed=8))["evaluation_config_digest"] != entry["evaluation_config_digest"]
    for key in ("benchmark_actions", "validation", "rewards", "objectives"):
        assert loaded[key] == initial[key]

    snapshot = yaml.safe_load(path.read_bytes())
    for field, value in (
        ("evaluation_protocol", STANDARD if protocol == CUSTOM else CUSTOM),
        ("evaluation_protocol", None), ("rewards", {"step": 4}),
        ("validation", {"rules": {"wait": []}}), ("seed", 8), ("max_steps", 9),
        ("perturbations", {"enabled": True}),
    ):
        changed = deepcopy(snapshot)
        if value is None:
            del changed[field]
        else:
            changed[field] = value
        path.write_text(yaml.safe_dump(changed, sort_keys=False), encoding="utf-8")
        with pytest.raises(ConfigError):
            load_scenario_config(path, dry_run=True)


def test_unfrozen_run_keeps_config_and_reset_seeds_distinct(tmp_path):
    from pivotbench.eval.interfaces import AgenticBenchmark
    from pivotbench.eval.policy import StaticPolicy
    from pivotbench.eval.runners import run_agentic_episode

    path = tmp_path / "clock.yaml"
    path.write_text(yaml.safe_dump({
        "scenario_id": "clock", "seed": 7, "max_steps": 3,
        "resource_source": "image", "attacker": {"enabled": False},
        "nodes": {"clock": {"image": "example.invalid/clock:1"}},
        "benchmark_actions": [{"type": "wait"}],
        "validation": {"required_events": [{"type": "receipt"}]},
        "metadata": {"evaluation_config_digest": "spoofed"},
    }), encoding="utf-8")
    for requested in (None, 8):
        bench = AgenticBenchmark(path, execution_backend="symbolic")
        expected = evaluation_config_digest(bench.env.config)
        trace = run_agentic_episode(bench, StaticPolicy({"action_id": 0}), seed=requested, max_steps=1)
        assert trace.seed == (7 if requested is None else 8)
        assert trace.metadata["scenario_seed"] == 7
        assert trace.metadata["max_steps"] == 1
        assert trace.metadata["configuration_frozen"] is False
        assert trace.metadata["evaluation_config_digest"] == expected
        assert "evaluation_config_digest" not in trace.to_dict()
