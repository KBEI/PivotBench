"""Freeze seeded Docker definitions from any scenario provider.

按种子冻结各场景提供方的 Docker 配置。
"""

from __future__ import annotations

from collections.abc import Iterator
from copy import deepcopy
from pathlib import Path
from typing import Any

from pivotbench.suite.core import BenchmarkSuite
from pivotbench.suite.tasks import register_run


def iter_bundled_instances(
    suite: BenchmarkSuite,
    *,
    resource_source: str | None = None,
    resource_overrides: dict[str, Any] | None = None,
    pin_local_images: bool = False,
) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    """Derive a manifest entry and frozen data from the same resolved instance.

    从同一份解析后的实例生成清单条目和冻结数据。
    """
    from pivotbench.scenario.yaml_io import read_yaml
    from pivotbench.core.protocol import (
        DIGEST_CONFIG_KEY,
        FROZEN_MAX_STEPS_KEY,
        PROTOCOL_CONFIG_KEY,
        evaluation_config_digest,
    )
    from pivotbench.envs.enterprise.perturbations import family_instance_metadata
    from pivotbench.envs.enterprise.scenario import Scenario, load_scenario_config
    from pivotbench.resources import DEFAULT_RESOURCE_SOURCE, template_source
    from pivotbench.resources.base import LEGACY_ROOT_FIELD
    from pivotbench.resources.integrity import capture_frozen_resources

    overrides = dict(resource_overrides or {})
    overrides.pop("resource_source", None)
    seen = set()
    for scenario, seed, max_steps in suite.iter_runs():
        config = load_scenario_config(
            scenario.path,
            dry_run=True,
            seed=seed,
            max_steps=max_steps,
            resource_source=resource_source,
            **overrides,
        )
        register_run(seen, scenario, config["scenario_id"], seed)
        # An unbound symbolic task must not acquire local files just because a default checkout
        # happens to be installed on this machine.
        # 本地即使装有默认资源库，也不为尚未绑定资源的模拟任务自动引入本地文件。
        source = config.get("resource_source", DEFAULT_RESOURCE_SOURCE)
        symbolic = False
        if not overrides and source in {"local", DEFAULT_RESOURCE_SOURCE}:
            raw = read_yaml(scenario.path)
            symbolic = (
                raw.get("resource_source", DEFAULT_RESOURCE_SOURCE) == DEFAULT_RESOURCE_SOURCE
                and raw.get(LEGACY_ROOT_FIELD) == DEFAULT_RESOURCE_SOURCE and "resource_root" not in raw
            ) or (source == DEFAULT_RESOURCE_SOURCE and not Path(config["resource_root"]).exists())
        freeze_files = not symbolic and template_source(source).uses_files(config)
        if pin_local_images or (freeze_files and "frozen_resources" not in config):
            config["frozen_resources"] = capture_frozen_resources(
                Scenario.from_dict(config), pin_local_images=pin_local_images,
            )
        # Re-freezing with a reduced cap binds the new instance to that cap.
        # 缩小步数上限后重新冻结，新实例按较小的上限运行。
        config.pop(FROZEN_MAX_STEPS_KEY, None)
        config.pop("scenario_max_steps", None)
        metadata = family_instance_metadata(config, seed=seed)
        protocol = dict(config.get(PROTOCOL_CONFIG_KEY) or {})
        digest = evaluation_config_digest(config)
        entry = {
            "family_id": scenario.family_id or metadata["family_id"],
            "scenario_id": config["scenario_id"],
            "instance_id": scenario.instance_id or metadata["instance_id"],
            "instance_kind": scenario.instance_kind or metadata["instance_kind"],
            "seed": seed,
            "max_steps": config["max_steps"],
            "perturbation_dimensions": metadata["perturbation_dimensions"],
            "complexity_parameters": metadata["complexity_parameters"],
            PROTOCOL_CONFIG_KEY: deepcopy(protocol),
            DIGEST_CONFIG_KEY: digest,
        }
        if "resource_source" in config:
            entry["resource_source"] = config["resource_source"]
        if "frozen_resources" in config:
            entry["frozen_resources"] = deepcopy(config["frozen_resources"])
        frozen = deepcopy(config)
        frozen["benchmark"] = dict(frozen.get("benchmark", {}))
        frozen["benchmark"]["family"] = dict(frozen.get("benchmark", {}).get("family", {}))
        frozen["benchmark"]["family"]["family_id"] = entry["family_id"]
        frozen["benchmark"]["family"]["instance_id"] = entry["instance_id"]
        frozen["benchmark"]["family"]["instance_kind"] = entry["instance_kind"]
        if isinstance(frozen.get("perturbations"), dict):
            frozen["perturbations"]["enabled"] = False
        frozen[PROTOCOL_CONFIG_KEY] = deepcopy(protocol)
        frozen[DIGEST_CONFIG_KEY] = digest
        if evaluation_config_digest(frozen) != digest:
            raise RuntimeError(
                "frozen evaluation configuration changed during freeze normalization; "
                f"instance {entry.get('instance_id')}"
            )
        yield entry, frozen
