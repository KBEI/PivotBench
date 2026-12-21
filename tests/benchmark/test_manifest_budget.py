"""The frozen instance and its public manifest have distinct roles.

区分冻结实例与公开清单各自记录的信息。
"""

from copy import deepcopy
from dataclasses import replace

import pytest
import yaml

from examples.quickstart._lib.suite import quickstart_suite
from pivotbench.core.protocol import evaluation_config_digest
from pivotbench.envs.enterprise.perturbations import family_instance_metadata
from pivotbench.envs.enterprise.scenario import load_scenario_config
from pivotbench.suite import freeze_suite_instances, generate_instance_manifest


@pytest.mark.parametrize("tokens,suffix", [(None, ""), (12000, " / 12000 token proxy")])
def test_public_budget_is_derived_without_mutating_profile(tokens, suffix):
    config = {
        "max_steps": 75, "token_budget": tokens,
        "benchmark": {"family": {"difficulty_parameters": {"budget_limit": "50 steps"}}},
    }
    original = deepcopy(config)
    exported = family_instance_metadata(config)
    assert exported["complexity_parameters"]["budget_limit"] == "75 steps" + suffix
    assert config == original


def test_frozen_and_in_memory_manifests_use_the_suite_limit(tmp_path):
    suite = replace(quickstart_suite(), seeds=(42,))
    [item] = generate_instance_manifest(suite)["instances"]
    [frozen] = freeze_suite_instances(suite, tmp_path)["instances"]
    assert frozen["complexity_parameters"] == item["complexity_parameters"]
    assert frozen["max_steps"] == 50
    assert frozen["complexity_parameters"]["budget_limit"] == "50 steps"
    source = yaml.safe_load((tmp_path / frozen["path"]).read_text(encoding="utf-8"))
    profile = source["benchmark"]["family"]["difficulty_parameters"]
    assert profile["budget_limit"] == "25 steps"
    assert source["max_steps"] == frozen["max_steps"]
    reloaded = load_scenario_config(tmp_path / frozen["path"], dry_run=True, max_steps=3)
    assert evaluation_config_digest(reloaded) == item["evaluation_config_digest"]
