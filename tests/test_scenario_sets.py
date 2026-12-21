"""External scenario sets keep their identity across selection, freezing and reporting.

选择、冻结和生成报告时应保留外部场景集的身份信息。
"""

import json
from pathlib import Path
import shutil

import pytest
import yaml

from pivotbench.cli.main import main as benchmark_cli
from pivotbench.cli.replay import main as replay_cli
from pivotbench.cli.stream import main as stream_cli
from pivotbench.core.exceptions import ConfigError
from pivotbench.scenario import ScenarioSet, load_scenario_set
from pivotbench.suite import BenchmarkSuite, freeze_suite_instances, load_suite


EXAMPLE = Path(__file__).resolve().parent / "fixtures" / "parcel"
IDENTITY = {"scenario_set_id": "shipping", "version": "2.3.0"}


@pytest.fixture
def shipping(tmp_path):
    root = tmp_path / "external"
    (root / "sources").mkdir(parents=True)
    (root / "suites").mkdir()
    shutil.copyfile(EXAMPLE / "parcel.yaml", root / "sources/parcel.yaml")
    manifest = {
        "schema": "pivotbench.scenario-set/v1", **IDENTITY,
        "directories": {"scenarios": "sources", "suites": "suites"},
        "suite_paths": "scenario_set", "defaults": {"suite": "deliveries"},
    }
    (root / "manifest.yaml").write_text(yaml.safe_dump(manifest), encoding="utf-8")
    suite = yaml.safe_load((EXAMPLE / "suite.yaml").read_bytes())
    suite["scenarios"] = ["sources/parcel.yaml"]
    (root / "suites/deliveries.yaml").write_text(yaml.safe_dump(suite), encoding="utf-8")
    return root


def test_versioned_reference_and_selection(shipping, monkeypatch):
    monkeypatch.setenv("PIVOTBENCH_SCENARIO_SET_ROOT", str(shipping))
    selected = load_scenario_set()
    assert isinstance(selected, ScenarioSet)
    assert selected == load_scenario_set(shipping / "manifest.yaml")
    assert selected.identity == IDENTITY
    assert selected.scenario_path("parcel") == shipping / "sources/parcel.yaml"
    reference = {"scenario_set": IDENTITY, "suite": "deliveries"}
    suite = BenchmarkSuite.from_dict(reference)
    assert suite.scenario_set_identity == IDENTITY
    assert suite.iter_runs() == load_suite("deliveries").iter_runs()
    with pytest.raises(ConfigError, match="identity mismatch"):
        BenchmarkSuite.from_dict({**reference, "scenario_set": {**IDENTITY, "version": "2.4.0"}})


def test_freeze_and_replay_without_original_set(shipping, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    benchmark_cli(["--scenario-set-root", str(shipping), "--freeze-instances", "--output-dir", "frozen"])
    manifest = yaml.safe_load(Path("frozen/manifest.yaml").read_bytes())
    assert manifest["schema_version"] == "1.0.0"
    assert manifest["scenario_set"] == IDENTITY
    assert len(manifest["instances"]) == 2
    monkeypatch.setenv("PIVOTBENCH_SCENARIO_SET_ROOT", str(tmp_path / "unavailable"))
    frozen = Path("frozen/suite.yaml")
    assert yaml.safe_load(frozen.read_bytes())["scenario_set_identity"] == IDENTITY
    assert load_suite(frozen).scenario_set_identity == IDENTITY
    replay_cli(["--suite", str(frozen), "--episodes", str(EXAMPLE / "episodes.jsonl"),
                "--output-dir", "report"])
    report = json.loads(Path("report/benchmark_report.json").read_bytes())
    assert report["scenario_set"] == IDENTITY
    assert report["aggregate"]["success_rate"] == 0.5
    assert "Scenario set: shipping (2.3.0)" in Path("report/benchmark_report.md").read_text(encoding="utf-8")


def test_replay_and_stream_by_suite_name(shipping, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    options = ["--scenario-set-root", str(shipping), "--suite", "deliveries"]
    episodes = EXAMPLE / "episodes.jsonl"
    replay_cli([*options, "--episodes", str(episodes), "--output-dir", "batch"])
    with Path("messages.jsonl").open("w", encoding="utf-8") as out:
        for line in episodes.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            for event in row.pop("events"):
                print(json.dumps({**row, "kind": "event", "event": event}), file=out)
            print(json.dumps({**row, "kind": "end"}), file=out)
    stream_cli([*options, "--input", "messages.jsonl", "--output-dir", "stream"])
    # Both input formats must produce identical reports for the same recorded events.
    # 同一组已记录事件以两种格式输入，生成的三份报告应逐字节相同。
    for name in ("benchmark_report.json", "episodes.jsonl", "benchmark_report.md"):
        assert (Path("batch") / name).read_bytes() == (Path("stream") / name).read_bytes()
    for output in ("batch", "stream"):
        report = json.loads((Path(output) / "benchmark_report.json").read_bytes())
        assert report["scenario_set"] == IDENTITY
        assert all(row["scenario_set"] == IDENTITY for row in report["episodes"])
        rows = (Path(output) / "episodes.jsonl").read_text(encoding="utf8").splitlines()
        assert rows and all(json.loads(row)["scenario_set"] == IDENTITY for row in rows)
        assert report["execution_backend"] == "replay"
        assert report["aggregate"]["success_rate"] == 0.5
        assert report["aggregate"]["event_completion_rate"] == 0.75
        assert [row["first_incomplete_stage"] for row in report["episodes"]] == ["done", "delivery"]


@pytest.mark.parametrize("schema", ["pivotbench.scenario-set/v1", "other.manifest/v2"])
def test_freeze_preserves_existing_scenario_manifests(tmp_path, schema):
    manifest = tmp_path / "manifest.yaml"
    original = yaml.safe_dump({"schema": schema, **IDENTITY}).encode()
    manifest.write_bytes(original)
    with pytest.raises(ValueError, match="freeze directory"):
        freeze_suite_instances(EXAMPLE / "suite.yaml", tmp_path)
    assert manifest.read_bytes() == original
