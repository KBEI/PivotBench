"""Passive checks for portable frozen resources and optional local image pins.

静态检查冻结资源的可移植性和可选的本地镜像版本锁定。
"""

import shutil
import subprocess

import pytest
import yaml

from pivotbench.core.exceptions import ConfigError
from pivotbench.core.protocol import DIGEST_CONFIG_KEY
from pivotbench.envs.enterprise.scenario import Scenario, load_scenario_config
from pivotbench.resources import NodeTemplate, ResourceAdapter, register_resource_source, unregister_resource_source
from pivotbench.resources.integrity import verify_frozen_files, verify_frozen_images
from pivotbench.suite import BenchmarkSuite, freeze_suite_instances, generate_instance_manifest


def _suite(tmp_path, resource_source="compose", node=None, attacker=None):
    path = tmp_path / "task.yaml"
    config = {
        "scenario_id": "asset_test",
        "resource_source": resource_source,
        "resource_root": "resources",
        "networks": {"front": {}, "back": {}},
        "nodes": {"web": node or {"template": "web"}},
        "attacker": attacker or {"enabled": False},
        "benchmark_actions": [{"type": "wait"}],
        "validation": {},
        "isolation": {"offline": True},
    }
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return BenchmarkSuite.from_dict({
        "suite_id": "assets", "interface": "closed_action", "seeds": [42],
        "max_steps": 5, "scenarios": [str(path)],
    })


def _compose(tmp_path, services):
    path = tmp_path / "resources" / "web" / "compose.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"services": services}, sort_keys=False), encoding="utf-8")
    return path


def _freeze(tmp_path, suite, **options):
    output = tmp_path / "frozen"
    generated = generate_instance_manifest(suite, **options)["instances"][0]
    frozen = freeze_suite_instances(suite, output, **options)["instances"][0]
    assert generated[DIGEST_CONFIG_KEY] == frozen[DIGEST_CONFIG_KEY]
    assert generated.get("frozen_resources") == frozen.get("frozen_resources")
    path = output / frozen["path"]
    config = load_scenario_config(path, dry_run=True)
    assert config.get("frozen_resources") == frozen.get("frozen_resources")
    return path, config


def test_network_order_binds_default_membership(tmp_path):
    path, config = _freeze(tmp_path, _suite(tmp_path, "image", {"image": "example/app:1"}))
    networks = dict(reversed(config["networks"].items()))
    with pytest.raises(ConfigError, match="digest mismatch"):
        Scenario.from_dict({**config, "networks": networks})
    assert "frozen_resources" not in load_scenario_config(path, dry_run=True)


@pytest.mark.parametrize("source", ["local", "compose"])
def test_compose_snapshot_portable_but_rejects_content_drift(tmp_path, source, monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("unexpected Docker call"))
    file = _compose(tmp_path, {"app": {"image": "example/app:1", "env_file": "app.env"}})
    env = file.with_name("app.env")
    env.write_text("EXAMPLE=one", encoding="utf-8")
    suite = _suite(tmp_path, source)
    path, config = _freeze(tmp_path, suite)
    scenario = Scenario.from_dict(config)
    relocated = tmp_path / "copy"
    shutil.copytree(tmp_path / "resources", relocated)
    moved = load_scenario_config(path, resource_root=relocated, dry_run=True)
    assert moved[DIGEST_CONFIG_KEY] == config[DIGEST_CONFIG_KEY]
    assert set(config["frozen_resources"]) == {"sha256"}
    (file.parent / "unrelated").write_text("ignored", encoding="utf-8")
    assert load_scenario_config(path, dry_run=True)[DIGEST_CONFIG_KEY] == config[DIGEST_CONFIG_KEY]
    env.write_text("EXAMPLE=two", encoding="utf-8")
    with pytest.raises(ConfigError, match="resource content digest mismatch"):
        verify_frozen_files(scenario)
    env.write_text("EXAMPLE=one", encoding="utf-8")
    _compose(tmp_path, {"app": {"image": "example/app:2", "env_file": "app.env"}})
    with pytest.raises(ConfigError, match="resource content digest mismatch"):
        load_scenario_config(path, dry_run=True)
    assert generate_instance_manifest(suite)["instances"][0][DIGEST_CONFIG_KEY] != config[DIGEST_CONFIG_KEY]
    file.unlink()
    with pytest.raises(ConfigError, match="resolve frozen resource"):
        load_scenario_config(path, dry_run=True)


@pytest.mark.parametrize("source", ["compose", "dockerfile", "local"])
def test_build_files_are_covered_including_changed_or_missing_context(tmp_path, source):
    root = tmp_path / "resources" / "web"
    root.mkdir(parents=True)
    if source == "compose":
        _compose(tmp_path, {"app": {"build": "."}})
    recipe = root / "Dockerfile"
    recipe.write_text("FROM scratch", encoding="utf-8")
    content = root / "content"
    content.write_text("one", encoding="utf-8")
    path, config = _freeze(tmp_path, _suite(tmp_path, source, {"template": "web", "offline_image": "app:1"}))
    shutil.copytree(root.parent, tmp_path / "copy")
    moved = load_scenario_config(path, resource_root=tmp_path / "copy", dry_run=True)
    assert moved[DIGEST_CONFIG_KEY] == config[DIGEST_CONFIG_KEY]
    content.write_text("two", encoding="utf-8")
    with pytest.raises(ConfigError, match="resource content digest mismatch"):
        load_scenario_config(path, dry_run=True)
    content.unlink()
    with pytest.raises(ConfigError, match="resource content digest mismatch"):
        load_scenario_config(path, dry_run=True)
    content.write_text("one", encoding="utf-8")
    recipe.write_text("FROM scratch\nLABEL revision=2", encoding="utf-8")
    with pytest.raises(ConfigError, match="resource content digest mismatch"):
        load_scenario_config(path, dry_run=True)


@pytest.mark.parametrize("service", [
    {"image": "app:1", "env_file": "../../external"},
    {"build": {"context": "../.."}},
    {"build": {"context": ".", "dockerfile": "../../external"}},
])
def test_freeze_rejects_external_inputs(tmp_path, service):
    _compose(tmp_path, {"app": service})
    with pytest.raises(ConfigError, match="outside resource root"):
        generate_instance_manifest(_suite(tmp_path))


def test_malformed_compose_after_freeze_is_a_configuration_error(tmp_path):
    file = _compose(tmp_path, {"app": {"image": "example/app:1"}})
    path, _ = _freeze(tmp_path, _suite(tmp_path))
    file.write_text("services: [", encoding="utf-8")
    with pytest.raises(ConfigError, match="cannot resolve frozen resource"):
        load_scenario_config(path, dry_run=True)


def test_registered_adapter_binds_effective_service_without_a_compose_file(tmp_path):
    class Catalog(ResourceAdapter):
        source_id = "snapshot_catalog_test"

        def find(self, reference):
            value = (self.root / "value").read_text(encoding="utf-8")
            return NodeTemplate(
                template_id=reference, relative_path=reference, category="catalog", case_name=reference,
                compose={"services": {"web": {"image": "app:1", "environment": {"VALUE": value}}}},
                base_dir=self.root, resource_kind="custom",
            )

    root = tmp_path / "resources"
    root.mkdir()
    (root / "value").write_text("one", encoding="utf-8")
    register_resource_source(Catalog)
    try:
        path, _ = _freeze(tmp_path, _suite(tmp_path, Catalog.source_id))
        (root / "value").write_text("two", encoding="utf-8")
        with pytest.raises(ConfigError, match="resource content digest mismatch"):
            load_scenario_config(path, dry_run=True)
    finally:
        unregister_resource_source(Catalog.source_id)


def test_opt_in_pins_final_multi_service_images_and_attacker(tmp_path, monkeypatch):
    _compose(tmp_path, {"first": {"image": "upstream:1"}, "second": {"image": "app:2"}})
    suite = _suite(
        tmp_path, node={"template": "web", "offline_image": {"first": "cached:1"}},
        attacker={"enabled": True, "image": "client:1"},
    )
    ids = {"app:2": "sha256:" + "a" * 64, "cached:1": "sha256:" + "b" * 64, "client:1": "sha256:" + "c" * 64}
    calls = []

    def inspect(command, **kwargs):
        assert command == ["docker", "image", "inspect", "--format", "{{.Id}}", "--", *sorted(ids)]
        assert kwargs["check"] is True
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "\n".join(ids[ref] for ref in sorted(ids)))

    monkeypatch.setattr(subprocess, "run", inspect)
    path, config = _freeze(tmp_path, suite, pin_local_images=True)
    snapshot = config["frozen_resources"]
    assert snapshot["image_ids"] == ids
    # manifest and freeze, never symbolic loads
    # 仅生成清单和冻结实例时各调用一次，模拟加载不会调用。
    assert len(calls) == 2
    services = {f"service{i}": {"image": ref} for i, ref in enumerate(ids)}
    verify_frozen_images(snapshot, services)
    with pytest.raises(ConfigError, match="image ID mismatch"):
        verify_frozen_images(snapshot, {"unexpected": {"image": "different:1"}})
    ids["cached:1"] = "sha256:" + "d" * 64
    with pytest.raises(ConfigError, match="image ID mismatch"):
        verify_frozen_images(snapshot, services)
    assert load_scenario_config(path, dry_run=True)["frozen_resources"] == snapshot
    del snapshot["image_ids"]
    with pytest.raises(ConfigError, match="digest mismatch"):
        Scenario.from_dict(config)


def test_missing_local_image_does_not_trigger_a_pull(tmp_path, monkeypatch):
    suite = _suite(tmp_path, "image", {"image": "uncached:1"})

    def inspect(command, **kwargs):
        assert command[:3] == ["docker", "image", "inspect"]
        assert command[6:] == ["uncached:1"]
        raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(subprocess, "run", inspect)
    with pytest.raises(ConfigError, match="cannot inspect"):
        freeze_suite_instances(suite, tmp_path / "out", pin_local_images=True)
    assert not (tmp_path / "out").exists()
