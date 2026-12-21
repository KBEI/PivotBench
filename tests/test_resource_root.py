"""Canonical resource paths and compatibility with source and frozen documents.

检查资源路径规范化，以及源码定义与冻结文档的兼容性。
"""

import pytest
import yaml

from pivotbench.envs.enterprise.scenario import Scenario, ScenarioLoader, load_scenario_config
from pivotbench.suite import BenchmarkSuite, freeze_suite_instances


@pytest.mark.parametrize("provider", ["vulhub", "compose", "dockerfile", "local"])
def test_resource_root_is_round_tripped_by_file_providers(tmp_path, provider):
    scenario = Scenario.from_dict({
        "scenario_id": "clock", "resource_source": provider, "vulhub_root": "inputs",
        "nodes": {"clock": {"template": "clock"}},
    }, base_dir=tmp_path)
    adapter = scenario.resources
    assert scenario.resource_root == adapter.resource_root == adapter.root == tmp_path / "inputs"
    assert not hasattr(scenario, "vulhub_root") and not hasattr(adapter, "vulhub_root")
    config = ScenarioLoader().to_config(scenario)
    assert config["resource_root"] == str(tmp_path / "inputs")
    assert "vulhub_root" not in config
    assert Scenario.from_dict(config).resource_root == scenario.resource_root


def test_default_checkout_and_legacy_frozen_root(tmp_path, monkeypatch):
    checkout = tmp_path / "external" / "checkout"
    checkout.mkdir(parents=True)
    (checkout / "environments.toml").touch()
    monkeypatch.setenv("PIVOTBENCH_VULHUB_ROOT", str(checkout))
    task = tmp_path / "clock.yaml"
    task.write_text(yaml.safe_dump({
        "scenario_id": "clock", "vulhub_root": "vulhub",
        "nodes": {"clock": {"template": "clock"}}, "benchmark_actions": [{"type": "wait"}],
    }), encoding="utf-8")
    selected = load_scenario_config(task, dry_run=True, resource_root="replacement")
    assert selected["resource_root"] == str(tmp_path / "replacement")
    suite = BenchmarkSuite.from_dict({
        "suite_id": "clock", "seeds": [7], "max_steps": 2, "scenarios": [str(task)],
    })
    folder = tmp_path / "snapshot"
    [entry] = freeze_suite_instances(suite, folder)["instances"]
    path = folder / entry["path"]
    frozen = yaml.safe_load(path.read_bytes())
    assert frozen["resource_root"] == str(checkout)
    assert "vulhub_root" not in frozen
    frozen["vulhub_root"] = frozen.pop("resource_root")
    path.write_text(yaml.safe_dump(frozen, sort_keys=False), encoding="utf-8")
    loaded = load_scenario_config(path, dry_run=True)
    assert loaded["resource_root"] == str(checkout)
    assert "vulhub_root" not in loaded
    assert loaded["evaluation_config_digest"] == entry["evaluation_config_digest"]
