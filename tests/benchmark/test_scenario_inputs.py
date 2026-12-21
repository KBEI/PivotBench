"""Configuration checks only. No environment, service or agent is started.

只检查配置，不启动环境、服务或智能体。
"""

from copy import deepcopy

import pytest
import yaml

from pivotbench.core.exceptions import ConfigError
from pivotbench.core.protocol import resolve_evaluation_protocol
from pivotbench.envs.enterprise.scenario import Scenario, ScenarioLoader, load_scenario_config
from pivotbench.scenario import load_scenario
from pivotbench.scenario.profiles import merge_profile
from pivotbench.score.attack import normalize_cost_score


@pytest.fixture
def clock():
    return {
        "scenario_id": "clock",
        "resource_source": "image",
        "nodes": {"clock": {"image": "example.invalid/clock:1"}},
        "benchmark_actions": [{"type": "wait"}],
        "max_steps": 3,
    }


@pytest.mark.parametrize("extra", [
    "max_steps: 9",
    "evaluation_protocol: {name: standard, name: custom}",
])
def test_all_scenario_loaders_reject_duplicate_keys(tmp_path, clock, extra):
    path = tmp_path / "clock.yaml"
    path.write_text(yaml.safe_dump(clock) + extra + "\n", encoding="utf-8")
    for load in (load_scenario, ScenarioLoader().load_file, load_scenario_config):
        with pytest.raises(ValueError, match="Duplicate key"):
            load(path)


def test_yaml_merge_allows_an_explicit_field_to_override_a_default(tmp_path, clock):
    path = tmp_path / "clock.yaml"
    path.write_text("<<: {max_steps: 10}\n" + yaml.safe_dump(clock), encoding="utf-8")
    assert load_scenario_config(path, dry_run=True)["max_steps"] == 3


@pytest.mark.parametrize("original,replacement", [("standard", "custom"), ("custom", "standard")])
def test_protocol_replacement_has_identical_profile_and_runtime_semantics(tmp_path, clock, original, replacement):
    old = resolve_evaluation_protocol({"evaluation_protocol": {"name": original}})
    defaults = {
        "evaluation_protocol": old, "strict_rl_action_semantics": old["strict_rl_action_semantics"],
        "metadata": {"first": 1},
    }
    before = deepcopy(defaults)
    override = {"evaluation_protocol": {"name": replacement}, "metadata": {"second": 2}}
    expected = resolve_evaluation_protocol(override)
    merged = merge_profile({**clock, **override}, {"defaults": defaults})
    path = tmp_path / "clock.yaml"
    path.write_text(yaml.safe_dump({**clock, **defaults}), encoding="utf-8")
    runtime = load_scenario_config(path, dry_run=True, **override)
    assert resolve_evaluation_protocol(merged) == runtime["evaluation_protocol"] == expected
    assert merged["metadata"] == runtime["metadata"] == {"first": 1, "second": 2}
    assert defaults == before
    with pytest.raises(ConfigError, match="conflicting strict_rl_action_semantics"):
        load_scenario_config(path, dry_run=True, evaluation_protocol=expected,
                             strict_rl_action_semantics=not expected["strict_rl_action_semantics"])


@pytest.mark.parametrize("invalid", [None, {"id": "tick"}, ["tick"], [None], [{"id": "tick"}, 1]])
def test_objectives_must_be_a_list_of_mappings(clock, invalid):
    with pytest.raises(ConfigError, match="objectives"):
        Scenario.from_dict({**clock, "objectives": invalid})


@pytest.mark.parametrize("invalid", [True, False, 0, -1, 1.5, "12"])
def test_token_budget_is_not_coerced_or_treated_as_absent(tmp_path, clock, invalid):
    path = tmp_path / "clock.yaml"
    path.write_text(yaml.safe_dump(clock), encoding="utf-8")
    with pytest.raises(ConfigError, match="token_budget"):
        load_scenario_config(path, dry_run=True, token_budget=invalid)
    with pytest.raises(ConfigError, match="token_budget"):
        load_scenario_config(path, dry_run=True, perturbations={
            "enabled": True, "dimensions": ["budget"], "budget": {"token_budget": invalid},
        })
    with pytest.raises(ConfigError, match="token_budget"):
        normalize_cost_score(token_cost=1, token_budget=invalid, max_steps=3)


@pytest.mark.parametrize("budget", [None, 20])
def test_valid_config_preserves_objectives_and_optional_budget(clock, budget):
    scenario = Scenario.from_dict({**clock, "objectives": [{"id": "tick"}], "token_budget": budget})
    assert ScenarioLoader().summary(scenario)["objectives"] == ["tick"]
    assert scenario.token_budget == budget
    if budget is not None:
        assert normalize_cost_score(token_cost=5, token_budget=budget, max_steps=3) == 0.75
