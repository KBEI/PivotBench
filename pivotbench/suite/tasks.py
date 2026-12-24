"""Resolve per-seed tasks once for both suite evaluation and freezing.

套件评测和实例冻结共用按种子解析任务的流程。
"""

from __future__ import annotations

import warnings
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from pivotbench.core.credits import validate_scoring_policy
from pivotbench.core.task import TaskSpec
from pivotbench.scenario import ResourceRef, ResourceSource, ScenarioSpec, load_scenario
from pivotbench.scenario.resources import pinned_resources
from pivotbench.scenario.yaml_io import read_yaml
from pivotbench.suite.core import BenchmarkScenario, BenchmarkSuite, CatalogSuite

TaskLoader = Callable[[BenchmarkScenario, int], TaskSpec | ScenarioSpec]


def register_run(
    seen: set[tuple[str, int]], scenario: BenchmarkScenario, scenario_id: str, seed: int,
) -> None:
    """Bind a run to the actual task ID, even when the suite lists only file paths.

    即使套件仅列出文件路径，也按实际任务标识和种子登记回合。
    """
    if scenario.scenario_id is not None and scenario_id != scenario.scenario_id:
        raise ValueError(f"Scenario ID mismatch in {scenario.path}")
    key = (scenario_id, seed)
    if key in seen:
        raise ValueError(f"Duplicate scenario and seed: {key}")
    seen.add(key)


def iter_tasks(
    suite: BenchmarkSuite, task_loader: TaskLoader | None = None,
) -> Iterable[tuple[BenchmarkScenario, int, int, TaskSpec]]:
    """Resolve the same per-seed task definition for evaluation and freezing.

    为评测和冻结按种子生成相同的任务定义。
    """
    for item, seed, limit, task, _ in resolve_tasks(suite, task_loader, snapshots={}):
        yield item, seed, limit, task


def _record_bindings(
    bindings: Mapping[str, Mapping[str, str]],
    snapshots: dict[str, dict[str, Any]],
    *,
    check_against: Mapping[str, ResourceSource] | None,
) -> dict[str, dict[str, str]]:
    """Check one task against the suite and all earlier seeds, then retain only used pins.

    对照套件和先前种子的资源快照校验当前任务，仅保留实际使用的资源版本。
    """
    refs = pinned_resources(bindings)
    for ref in refs.values():
        alias, key, version = ref["source"], ref["asset_id"], ref["version"]
        source_id = ref["source_id"]
        if check_against is not None:
            ResourceRef.from_dict(ref).resolve(check_against)
        snapshot = snapshots.setdefault(alias, {"source_id": source_id, "assets": {}})
        asset = snapshot["assets"].setdefault(key, {"version": version})
        if snapshot["source_id"] != source_id or asset["version"] != version:
            raise ValueError(f"Conflicting resource snapshots for {alias!r}/{key!r}")
    return refs


@dataclass(frozen=True, slots=True)
class _FrozenRun:
    path: Path
    policy: tuple[str, bool]


def _snapshot_manifest(suite: BenchmarkSuite) -> tuple[Path, dict[str, Any]] | None:
    """Identify a snapshot by the instance layout, even if the suite file moved.

    通过实例目录定位清单，兼容入口文件改名和从字典重建的套件。
    """
    if suite.interface not in (None, "replay"):
        return None
    directories = {
        item.path.parent.parent for item in suite.scenarios
        if item.path.parent.name == "scenarios" and item.path.name.startswith("instance_")
    }
    origin = suite.origin
    # Keep the original entry bound even if all its instance paths were replaced.
    # 即使原始入口中的实例路径全部被替换，也仍需对照原清单。
    if (origin is not None and origin.name == "suite.yaml"
            and (origin.parent / "scenarios" / "instance_000000.yaml").is_file()):
        directories.add(origin.parent)
    snapshot = None
    for directory in sorted(directories):
        manifest = directory / "manifest.yaml"
        if not manifest.is_file():
            continue
        data = read_yaml(manifest)
        # A neighboring collection manifest must not hide a later snapshot.
        # 相邻目录的其他类型清单不能掩盖后续快照。
        if not isinstance(data, dict) or "schema" in data or not {"suite_id", "instances"} <= data.keys():
            continue
        if snapshot is not None:
            raise ValueError("Cannot mix instances from multiple frozen replay manifests")
        snapshot = manifest, data
    return snapshot


def _frozen_runs(suite: BenchmarkSuite) -> dict[tuple[str, int], _FrozenRun]:
    """Bind each saved seed to both its instance file and scoring policy.

    将种子同时与清单中的实例文件和计分规则绑定，兼容尚无冻结标记的旧实例。
    """
    snapshot = _snapshot_manifest(suite)
    if snapshot is None:
        return {}
    manifest, data = snapshot
    if not isinstance(data["instances"], list):
        raise ValueError("Invalid frozen replay manifest")
    if data.get("suite_id") != suite.suite_id:
        raise ValueError("Suite ID does not match the frozen replay manifest")
    pins = {}
    files = set()
    for entry in data["instances"]:
        if (not isinstance(entry, dict) or not isinstance(entry.get("scenario_id"), str)
                or type(entry.get("seed")) is not int or not isinstance(entry.get("path"), str)):
            raise ValueError("Invalid frozen replay manifest entry")
        key = entry["scenario_id"], entry["seed"]
        path = Path(entry["path"])
        if path.parent != Path("scenarios") or not path.name.startswith("instance_") or path in files:
            raise ValueError(f"Invalid frozen instance path for {key}")
        files.add(path)
        if key in pins or ("event_order" in entry) != ("allow_goal_only_success" in entry):
            raise ValueError(f"Invalid frozen scoring policy for {key}")
        policy = validate_scoring_policy(entry.get("event_order", "ordered"),
                                         entry.get("allow_goal_only_success", False))
        pins[key] = _FrozenRun(manifest.parent / path, policy)
    if not pins:
        raise ValueError("Empty frozen replay manifest")
    saved_paths = {pin.path for pin in pins.values()}
    if any(item.path not in saved_paths for item in suite.scenarios):
        raise ValueError("Instance path does not match the frozen replay manifest")
    return pins


def resolve_tasks(
    suite: BenchmarkSuite, task_loader: TaskLoader | None, *, snapshots: dict[str, dict[str, Any]],
) -> Iterable[tuple[BenchmarkScenario, int, int, TaskSpec, dict[str, dict[str, str]]]]:
    """Prepare one consistent set of local resource descriptions for all consumers.

    为各调用方准备一致的本地资源描述。
    """
    catalogs = suite.resource_catalogs if isinstance(suite, CatalogSuite) else None
    explicit = suite.validation
    policy = suite.scoring_policy
    pins = _frozen_runs(suite)
    if pins and task_loader is not None:
        raise ValueError("Cannot supply task_loader for a frozen replay suite. Load the saved instances directly.")
    seen = set()
    for scenario, seed, limit in suite.iter_runs():
        source = task_loader(scenario, seed) if task_loader is not None else load_scenario(scenario.path)
        task = source.compile(catalogs) if isinstance(source, ScenarioSpec) else source
        if not isinstance(task, TaskSpec):
            raise ValueError("A task loader must return TaskSpec or ScenarioSpec")
        register_run(seen, scenario, task.scenario_id, seed)
        task.check_seed(seed)
        if pins:
            key = task.scenario_id, seed
            pin = pins.get(key)
            if pin is None or pin.path != scenario.path:
                raise ValueError(f"Instance path does not match the frozen replay manifest for {key}")
            if pin.policy != (task.references.event_order, task.references.allow_goal_only_success):
                raise ValueError(f"Task does not match the frozen scoring policy for {key}")
            task = task.as_frozen()
        # A snapshot preserves the original experiment. A reusable task or a custom
        # loader must never supply an implicit fallback for a new experiment.
        # 快照复现原实验。普通任务和自定义加载器不能改变新实验的默认值。
        if task.scoring_frozen:
            task = task.with_scoring_policy(**explicit)
        else:
            if task.references.uses_extended_policy and any(
                key not in explicit and getattr(task.references, key) != value for key, value in policy.items()
            ):
                warnings.warn(
                    "Ignoring a preconfigured task policy in a new experiment. Set the desired fields "
                    "on the suite or the evaluation call, or replay the original frozen suite.",
                    UserWarning, stacklevel=2,
                )
            task = task.with_scoring_policy(**policy)
        inherited = {}
        for field in ("family_id", "instance_id", "instance_kind"):
            declared = getattr(scenario, field)
            if declared is not None and field in task.metadata and task.metadata[field] != declared:
                raise ValueError(f"Conflicting {field} in task metadata")
            if declared is None and task.metadata.get(field) is not None:
                inherited[field] = task.metadata[field]
        if inherited:
            scenario = replace(scenario, **inherited)
        refs = {}
        if "resource_bindings" in task.metadata:
            # ScenarioSpec.compile already looked up these descriptors. Only precompiled tasks from
            # custom loaders need to be checked against the supplied catalog.
            # ScenarioSpec.compile 已查询这些资源描述。
            # 只有自定义加载器提供的预编译任务需要再次对照资源目录校验。
            refs = _record_bindings(
                task.metadata["resource_bindings"], snapshots,
                check_against=catalogs if isinstance(source, TaskSpec) else None,
            )
        yield scenario, seed, limit, task, refs
