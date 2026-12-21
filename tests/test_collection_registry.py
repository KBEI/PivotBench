"""A second official collection should need only files, a registry entry and docs.

验证新增官方场景集只需提供场景文件、注册信息和对应文档。
"""

from pathlib import Path
import re
import shutil

import pytest
import yaml

from pivotbench.core.exceptions import ConfigError
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite
from scripts.maintain_scenarios import catalog


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def registry(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PIVOTBENCH_SCENARIO_SET_ROOT", raising=False)
    path = tmp_path / "scenarios/registry.yaml"
    path.parent.mkdir()
    data = {"schema": "pivotbench.scenario-set-registry/v1", "default": "other-lab", "scenario_sets": {}}
    page = (ROOT / "docs/content/zh/collections/contribute.md").read_text(encoding="utf-8")
    entry = yaml.safe_load(re.search(r"```yaml\n(.*?)\n```", page, re.S).group(1))["gateway-lab"]
    assert entry["source"] == "community"
    for key in ("other-lab", "gateway-lab"):
        folder = path.parent / key
        shutil.copytree(ROOT / "examples/gateway-lab", folder)
        manifest = folder / "manifest.yaml"
        manifest.write_text(manifest.read_text(encoding="utf-8").replace("gateway-lab", key), encoding="utf-8")
        data["scenario_sets"][key] = dict(entry, path=key, source="official")
        for lang in ("en", "zh"):
            docs = tmp_path / "docs/content" / lang / "collections" / key
            docs.mkdir(parents=True)
            (docs / "index.md").write_text("# " + key, encoding="utf-8")
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def test_two_local_collections_and_pinned_suite(registry):
    assert load_scenario_set().scenario_set_id == "other-lab"
    assert load_scenario_set("gateway-lab").root == registry.parent / "gateway-lab"
    Path("selection.yaml").write_text(
        "scenario_set: {scenario_set_id: gateway-lab, version: '1.0.0'}\nsuite: test\n", encoding="utf-8")
    assert load_suite("selection.yaml").scenario_set_identity["scenario_set_id"] == "gateway-lab"
    items = {row["id"]: row for row in catalog(registry)}
    assert set(items) == {"gateway-lab", "other-lab"}
    for key, row in items.items():
        assert row["source"] == "official" and row["path"] == f"/docs/collections/{key}/"
        assert (row["version"], row["scenarios"], row["suites"], row["instances"]) == ("1.0.0", 1, 2, 3)
        assert row["sections"][0]["pages"] == ["index"]
        assert row["files"] == []
    test = registry.parent / "gateway-lab/suites/test.yaml"
    test.write_text(test.read_text(encoding="utf-8").replace("[42, 43]", "[6, 7, 8]"), encoding="utf-8")
    assert {row["id"]: row["instances"] for row in catalog(registry)} == {"gateway-lab": 4, "other-lab": 3}


def test_unrelated_collections_cannot_hide_broken_suite(registry):
    path = registry.parent / "gateway-lab/suites/test.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("access.yaml", "missing.yaml"), encoding="utf-8")
    with pytest.raises(ValueError, match="gateway-lab"):
        catalog(registry)


def test_public_files_and_chapter_validation(registry, tmp_path):
    data = yaml.safe_load(registry.read_bytes())
    entry = data["scenario_sets"]["gateway-lab"]
    entry["public_files"] = ["resources/compose.yaml"]
    registry.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported public file"):
        catalog(registry)
    entry["public_files"] = ["manifest.yaml"]
    registry.write_text(yaml.safe_dump(data), encoding="utf-8")
    assert next(row for row in catalog(registry) if row["id"] == "gateway-lab")["files"] == [
        "scenarios/gateway-lab/manifest.yaml"]
    (tmp_path / "docs/content/en/collections/gateway-lab/extra.md").write_text("# Extra", encoding="utf-8")
    with pytest.raises(ValueError, match="chapter lists differ"):
        catalog(registry)


def test_changelogs_follow_registered_paths_and_independent_versions(registry):
    data = yaml.safe_load(registry.read_bytes())
    entry = data["scenario_sets"]["other-lab"]
    folder = registry.parent / "renamed"
    (registry.parent / entry["path"]).rename(folder)
    entry.update(path=folder.name, changelog=True)
    registry.write_text(yaml.safe_dump(data), encoding="utf-8")
    manifest = folder / "manifest.yaml"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace("1.0.0", "2.0.0"), encoding="utf-8")
    (folder / "CHANGELOG.md").write_text("# Changes\n\n## v2.0.0\n\n## v1.0.0\n", encoding="utf-8")
    zh = folder / "CHANGELOG.zh-CN.md"
    with pytest.raises(ValueError, match="Missing or linked changelog"):
        catalog(registry)
    zh.write_text("# 更新日志\n\n## v1.0.0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="latest changelog entry v2.0.0"):
        catalog(registry)
    zh.write_text("# 更新日志\n\n## v2.0.0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Changelog versions differ"):
        catalog(registry)
    zh.write_text("# 更新日志\n\n## v2.0.0\n\n## v1.0.0\n", encoding="utf-8")
    rows = {item["id"]: item for item in catalog(registry)}
    assert rows["other-lab"]["changelog"] == "/docs/collections/other-lab/changelog/"
    assert rows["other-lab"]["changelogFiles"]["zh"] == "scenarios/renamed/CHANGELOG.zh-CN.md"
    assert "changelog" not in rows["gateway-lab"]


def test_registry_identity_must_match_and_paths_stay_local(registry):
    data = yaml.safe_load(registry.read_bytes())
    for path, reason in (("other-lab", "registry ID"), ("../gateway-lab", "within its directory")):
        data["scenario_sets"]["gateway-lab"]["path"] = path
        registry.write_text(yaml.safe_dump(data), encoding="utf-8")
        with pytest.raises(ConfigError, match=reason):
            load_scenario_set("gateway-lab")
    data["scenario_sets"]["gateway-lab"] = "gateway-lab"
    registry.write_text(yaml.safe_dump(data), encoding="utf-8")
    assert load_scenario_set("gateway-lab").scenario_set_id == "gateway-lab"


def test_external_community_link_is_catalog_only(registry):
    data = yaml.safe_load(registry.read_bytes())
    data["scenario_sets"]["external-lab"] = dict(
        source="community", name={"en": "External", "zh": "外部项目"},
        summary={"en": "Example", "zh": "示例"}, version="2.1", scenarios=4, suites=2, instances=8,
        url="https://example.org/collection/")
    registry.write_text(yaml.safe_dump(data), encoding="utf-8")
    row = next(i for i in catalog(registry) if i["id"] == "external-lab")
    assert row["path"] == "https://example.org/collection/" and "sections" not in row
    with pytest.raises(ConfigError):
        load_scenario_set("external-lab")
