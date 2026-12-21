"""The official indexes are reproducible from the public YAML files alone.

仅凭公开的 YAML 文件即可重建官方索引。
"""

from pathlib import Path
import runpy
import shutil
import subprocess
import sys

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/maintain_scenarios.py"
OFFICIAL = ROOT / "scenarios/enterprise-network-example"
maintain = runpy.run_path(str(SCRIPT.with_name("paired_scenarios.py")))["maintain"]


def test_official_metadata_matches_generator(tmp_path):
    subprocess.run([sys.executable, "-B", str(SCRIPT), "--check"], cwd=tmp_path, check=True)


@pytest.fixture
def sample(tmp_path):
    root = tmp_path / "sample"
    shutil.copytree(OFFICIAL / "profiles", root / "profiles")
    shutil.copyfile(OFFICIAL / "manifest.yaml", root / "manifest.yaml")
    for directory in ("suites/easy", "sources/easy/train"):
        (root / directory).mkdir(parents=True)
    suite = yaml.safe_load((OFFICIAL / "suites/easy/train.yaml").read_bytes())
    suite["scenarios"] = suite["scenarios"][:1]
    (root / "suites/easy/train.yaml").write_bytes(yaml.safe_dump(suite).encode())
    path = suite["scenarios"][0]["path"]
    shutil.copyfile(OFFICIAL / path, root / path)
    return root


def test_rebuild_missing_and_stale_files_without_touching_inputs(sample):
    before = {p: p.read_bytes() for p in sample.rglob("*.yaml")}
    with pytest.raises(ValueError, match="Missing or stale"):
        maintain(sample)
    assert not (sample / "metadata").exists()
    pin = maintain(sample, write=True)
    assert maintain(sample) == pin
    index = sample / "metadata/scenario_metadata.json"
    index.write_bytes(b"{}")
    with pytest.raises(ValueError, match="Missing or stale"):
        maintain(sample)
    assert index.read_bytes() == b"{}"
    assert maintain(sample, write=True) == pin
    assert maintain(sample) == pin
    assert before == {p: p.read_bytes() for p in sample.rglob("*.yaml")}


def test_reject_path_outside_scenario_set(sample):
    suite_path = sample / "suites/easy/train.yaml"
    suite = yaml.safe_load(suite_path.read_bytes())
    suite["scenarios"][0]["path"] = "../outside.yaml"
    suite_path.write_bytes(yaml.safe_dump(suite).encode())
    with pytest.raises(ValueError, match="Unknown or repeated source"):
        maintain(sample, write=True)
    assert not (sample / "metadata").exists()


def test_reject_redirected_checksum_location(sample):
    path = sample / "manifest.yaml"
    manifest = yaml.safe_load(path.read_bytes())
    manifest["checksums"] = "../elsewhere.json"
    path.write_bytes(yaml.safe_dump(manifest).encode())
    with pytest.raises(ValueError, match="Unexpected checksums"):
        maintain(sample, write=True)
    assert not (sample / "metadata").exists()
    assert not (sample.parent / "elsewhere.json").exists()
