"""Read-only checks for the official scenario set. No Docker engine or images required.

只读检查官方场景集，无需 Docker 引擎或镜像。
"""

from collections import Counter
import hashlib
import json
from pathlib import Path

from pivotbench.envs.enterprise.scenario import load_scenario_config
from pivotbench.eval.visibility import policy_metadata
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite


ROOT = Path(__file__).resolve().parents[1]
SCENARIO_SET = ROOT / "scenarios" / "enterprise-network-example"
CHECKSUMS_SHA256 = "3cf5d6fa9f0922de55c6afd65e1ba77fbce46cebe5f6948e69c9e5b628c11610"
BUDGETS = {"easy": 50, "medium": 75, "hard": 100}
SEEDS = (42, 43, 44, 45, 46)


def test_registry_and_release_integrity(monkeypatch):
    monkeypatch.chdir(ROOT)
    monkeypatch.delenv("PIVOTBENCH_SCENARIO_SET_ROOT", raising=False)
    scenario_set = load_scenario_set("enterprise-network-example")
    assert scenario_set.root == SCENARIO_SET
    assert scenario_set.identity == {"scenario_set_id": "enterprise-network-example", "version": "1.0.0"}
    assert scenario_set.default_suite() == "easy/train"
    assert hashlib.sha256(scenario_set.checksums_path.read_bytes()).hexdigest() == CHECKSUMS_SHA256
    assert scenario_set.verify() == 189
    assert set(scenario_set.names("profiles")) == set(BUDGETS)
    assert len(scenario_set.names("scenarios")) == 165
    assert len(scenario_set.names("suites")) == 18


def test_suites_partition_the_sources_and_expand_to_unique_runs():
    scenario_set = load_scenario_set(SCENARIO_SET)
    splits = json.loads(scenario_set.metadata_path("split_manifest").read_bytes())["splits"]
    names = scenario_set.names("suites")
    assert len(names) == len(splits) == 18

    sources = set()
    partitions = Counter()
    runs = []
    for name in names:
        level, partition = name.split("/")[:2]
        suite = load_suite(name, scenario_set_root=scenario_set)
        assert suite.scenario_set_identity == scenario_set.identity
        entries = splits.pop(suite.suite_id)
        assert suite.difficulty == level
        assert suite.seeds == SEEDS
        assert len(entries) == len(suite.scenarios) == (5 if partition == "dev" else 10)
        partitions[partition] += len(entries)
        for item, row in zip(suite.scenarios, entries, strict=True):
            assert item.scenario_id == row["scenario_id"] == item.path.stem
            assert item.path == SCENARIO_SET / row["path"]
            assert scenario_set.scenario_path(f"{name}/{item.scenario_id}") == item.path
            assert item.path not in sources, f"{item.path} belongs to multiple splits"
            sources.add(item.path)
        for item, seed, budget in suite.iter_runs():
            assert budget == BUDGETS[level]
            assert seed in SEEDS
            runs.append((item.scenario_id, seed))

    assert not splits
    assert partitions == {"train": 30, "dev": 15, "test": 30, "perturb": 30, "ood": 60}
    assert sources == set(scenario_set.directory("scenarios").rglob("*.yaml"))
    assert len(sources) == 165
    assert len(runs) == len(set(runs)) == 825


def test_each_source_compiles_with_its_declared_metadata():
    scenario_set = load_scenario_set(SCENARIO_SET)
    rows = json.loads(scenario_set.metadata_path("scenario_metadata").read_bytes())["scenarios"]
    metadata = {row["scenario_id"]: row for row in rows}
    assert len(metadata) == len(rows) == 165
    levels = Counter()
    split_ids = {n: load_suite(n, scenario_set_root=scenario_set).suite_id for n in scenario_set.names("suites")}
    for name in scenario_set.names("scenarios"):
        path = scenario_set.scenario_path(name)
        config = load_scenario_config(path, scenario_set_root=scenario_set, dry_run=True, validate_templates=False)
        assert config["scenario_id"] == path.stem
        # The published collection already requires explicit successful execution.
        # 已发布的场景集要求显式记录执行成功。
        required = config["validation"]["required_events"]
        assert required and all(event.get("success") is True for event in required), name
        info = metadata.pop(config["scenario_id"])
        assert info == {**config["metadata"], "path": path.relative_to(SCENARIO_SET).as_posix()}
        assert info["split_name"] == split_ids[name.rsplit("/", 1)[0]]
        assert config["evaluation_protocol"] == {
            "name": "standard", "version": "1.0.0", "strict_rl_action_semantics": False,
        }
        # Preserve the published catalog and its order, never the grader fields.
        # 保留公开的动作目录及其顺序，排除评测端的内部字段。
        raw = config["benchmark_actions"]
        public = policy_metadata({"interface": "closed_action", "benchmark_actions": raw})["benchmark_actions"]
        assert len(public) == len(raw)
        assert all(not {"success", "verified", "credited", "reference_paths"}.intersection(a) for a in public)
        labels = {a.get("payload_ref", "") for a in public}
        assert all(any(ref.startswith(prefix) for ref in labels) for prefix in ("valid_", "invalid_"))
        assert any(a.get("credential") for a in public)
        tools = {"interface": "open_tool", "benchmark_actions": raw}
        assert "benchmark_actions" not in policy_metadata(tools)
        assert policy_metadata({**tools, "allow_env_action": True})["benchmark_actions"] == public
        assert info["difficulty"] == name.split("/")[0]
        levels[info["difficulty"]] += 1
    assert not metadata
    assert levels == {"easy": 35, "medium": 55, "hard": 75}


def test_official_pairs_cover_canonical_tests_with_no_training_or_dev_members():
    scenario_set = load_scenario_set(SCENARIO_SET)
    rows = json.loads(scenario_set.metadata_path("scenario_metadata").read_bytes())["scenarios"]
    variants = Counter()
    for row in rows:
        level, partition = row["path"].split("/")[1:3]
        if partition in {"train", "dev"}:
            assert "pair_id" not in row
            continue
        canonical = row["pair_id"]
        assert canonical == f"{level}_test_{row['scenario_id'][-2:]}"
        if partition == "test":
            assert row["scenario_id"] == canonical
        else:
            variants[canonical] += 1
    assert len(variants) == 30
    assert sum(variants.values()) == 90
    assert Counter(variants.values()) == {1: 10, 3: 10, 5: 10}
