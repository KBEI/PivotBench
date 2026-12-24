"""Manifest and file writing for standalone and bundled scenario providers.

为独立场景和内置场景生成实例清单并写入文件。
"""

from __future__ import annotations

from collections.abc import Iterator
from copy import deepcopy
from pathlib import Path
from typing import Any

from pivotbench.core.events import same_condition
from pivotbench.core.exceptions import ConfigError
from pivotbench.core.outputs import staged_outputs
from pivotbench.core.paths import POLICY_SCHEMA_VERSION
from pivotbench.core.portable import plain_text
from pivotbench.scenario.profiles import prepare_document
from pivotbench.scenario.sets import ScenarioSet, scenario_set_for_file
from pivotbench.scenario.yaml_io import read_yaml
from pivotbench.score.attack import score_weights
from pivotbench.suite.core import BenchmarkSuite, catalog_inputs, load_suite
from pivotbench.suite.tasks import TaskLoader, resolve_tasks

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None
else:
    class _SnapshotDumper(yaml.SafeDumper):
        def represent_scalar(self, tag, value, style=None):
            # YAML folds a literal NEL on load. Only quote affected scalars,
            # leaving the rest of each Unicode document readable.
            # YAML 读取时会折叠 NEL。只转义含该字符的标量，保留中文等可读文本。
            return super().represent_scalar(tag, value, style='"' if "\x85" in value else style)

    # PyYAML dispatches by exact type. Keep string subclasses portable on this dumper only.
    # PyYAML 按具体类型选择序列化方法，仅为快照写入器注册字符串子类。
    _SnapshotDumper.add_multi_representer(str, lambda dumper, value: dumper.represent_str(plain_text(value)))


INSTANCE_SCHEMA_VERSION = "1.0.0"


def _standalone(suite: BenchmarkSuite, task_loader: TaskLoader | None) -> bool:
    if task_loader is not None or suite.interface == "replay":
        return True
    if suite.interface is not None:
        return False
    # Older manifests may omit the interface. Identify simple task files by their own schema,
    # without treating a directory name as a provider.
    # 部分早期清单可能省略接口字段。根据文件结构识别独立任务，不从目录名称推断场景来源。
    for item in suite.scenarios:
        data, _ = prepare_document(read_yaml(item.path), item.path)
        if not isinstance(data, dict) or "validation" not in data:
            return False
        if data.keys() - {"scenario_id", "validation", "resources", "metadata", "description", "description_zh",
                         "event_order", "allow_goal_only_success"}:
            return False
    return True


def _instances(
    suite: BenchmarkSuite, task_loader: TaskLoader | None, *, standalone: bool,
    snapshots: dict[str, dict[str, Any]],
    bundled_options: dict[str, Any] | None = None,
) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    """Yield each instance's manifest entry and its corresponding definition.

    逐个生成实例的清单条目及其对应的定义。
    """
    if not standalone:
        if suite.validation:
            raise ConfigError("Suite validation overrides require a standalone replay suite")
        from pivotbench.adapters.bundled import iter_bundled_instances

        yield from iter_bundled_instances(suite, **(bundled_options or {}))
        return

    if (bundled_options or {}).get("pin_local_images"):
        raise ConfigError("pin_local_images requires a Docker scenario suite")

    for item, seed, limit, task, refs in resolve_tasks(suite, task_loader, snapshots=snapshots):
        entry = {
            "scenario_id": task.scenario_id, "seed": seed, "max_steps": limit,
            "family_id": item.family_id, "instance_id": item.instance_id, "instance_kind": item.instance_kind,
        }
        definition = task.as_frozen().to_dict()
        if suite.validation or task.references.uses_extended_policy:
            entry["event_order"] = task.references.event_order
            entry["allow_goal_only_success"] = task.references.allow_goal_only_success
        if refs:
            definition["resources"] = refs
            entry["resource_bindings"] = definition["metadata"].pop("resource_bindings")
        yield entry, definition


def _manifest(suite: BenchmarkSuite, entries: list[dict[str, Any]]) -> dict[str, Any]:
    extended = any(entry.get("event_order", "ordered") != "ordered" or entry.get("allow_goal_only_success", False)
                   for entry in entries)
    return {
        "schema_version": POLICY_SCHEMA_VERSION if extended else INSTANCE_SCHEMA_VERSION,
        **({"scenario_set": dict(suite.scenario_set_identity)} if suite.scenario_set_identity else {}),
        "suite_id": suite.suite_id,
        "suite_version": suite.suite_version,
        "interface": suite.interface,
        "difficulty": suite.difficulty,
        "scoring_profile": deepcopy(suite.scoring_profile),
        "attack_score_weights": score_weights(suite.attack_score_weights),
        "instances": entries,
    }


def generate_instance_manifest(
    suite: BenchmarkSuite,
    *,
    task_loader: TaskLoader | None = None,
    event_order: str | None = None,
    allow_goal_only_success: bool | None = None,
    resource_source: str | None = None,
    resource_overrides: dict[str, Any] | None = None,
    pin_local_images: bool = False,
) -> dict[str, Any]:
    """Expand a suite without importing a runtime adapter for standalone tasks.

    将套件展开为实例清单，处理独立任务时无需导入运行时适配器。
    """
    suite = suite.with_scoring_policy(event_order=event_order, allow_goal_only_success=allow_goal_only_success)
    bundled_options = {
        "resource_source": resource_source,
        "resource_overrides": resource_overrides,
        "pin_local_images": pin_local_images,
    }
    runs = _instances(
        suite,
        task_loader,
        standalone=_standalone(suite, task_loader),
        snapshots={},
        bundled_options=bundled_options,
    )
    return _manifest(suite, [entry for entry, _ in runs])


def _replay_definition(suite: BenchmarkSuite, entries: list[dict[str, Any]]) -> dict[str, Any]:
    scenarios = []
    for entry in entries:
        item = {key: value for key, value in entry.items()
                if key not in {"seed", "resource_bindings", "event_order", "allow_goal_only_success"}
                and value is not None}
        scenarios.append({**item, "seeds": [entry["seed"]]})
    return {
        **suite.metadata_dict(), "interface": "replay", "suite_id": suite.suite_id,
        "suite_version": suite.suite_version, "package_version": suite.package_version,
        **({"validation": suite.validation} if suite.validation else {}),
        "scoring_profile": suite.scoring_profile, "attack_score_weights": suite.attack_score_weights,
        "seeds": list(suite.seeds), "max_steps": suite.max_steps, "scenarios": scenarios,
    }


def _write_yaml(path: Path, data: dict[str, Any]) -> None:
    text = yaml.dump(data, Dumper=_SnapshotDumper, sort_keys=False, allow_unicode=True)
    path.write_text(text, encoding="utf-8")


def _check_freeze_layout(output: Path, files: dict[str, Any]) -> None:
    """Never publish a new manifest alongside a stale replay entry point or instance.

    防止新清单与旧的回放入口或实例文件混用。
    """
    if not output.is_dir():
        return
    previous = {
        path.relative_to(output).as_posix()
        for pattern in ("suite.yaml", "scenarios/instance_[0-9]*.yaml", "catalogs/catalog_[0-9]*.yaml")
        for path in output.glob(pattern) if path.is_file()
    }
    if previous and (not (output / "manifest.yaml").is_file() or previous.difference(files)):
        raise ValueError("Choose a new freeze directory to avoid mixing files from different runs")


def freeze_suite_instances(
    suite_reference: str | Path | BenchmarkSuite,
    output_dir: str | Path,
    *,
    scenario_set_root: str | Path | ScenarioSet | None = None,
    task_loader: TaskLoader | None = None,
    event_order: str | None = None,
    allow_goal_only_success: bool | None = None,
    resource_source: str | None = None,
    resource_overrides: dict[str, Any] | None = None,
    pin_local_images: bool = False,
) -> dict[str, Any]:
    """Freeze seeded tasks. Standalone suites are directly replayable from the output directory.

    按种子冻结各任务实例。独立套件可直接从输出目录回放。
    """
    if yaml is None:
        raise RuntimeError("PyYAML is required to freeze benchmark instances")
    suite = suite_reference if isinstance(suite_reference, BenchmarkSuite) else load_suite(
        suite_reference, scenario_set_root=scenario_set_root,
    )
    suite = suite.with_scoring_policy(event_order=event_order, allow_goal_only_success=allow_goal_only_success)
    output = Path(output_dir)
    existing = output / "manifest.yaml"
    if existing.is_file():
        descriptor = read_yaml(existing)
        # A manifest can belong to another version of the scenario set format. Only an earlier
        # freeze is a valid output location for another freeze.
        # 已有清单也可能来自其他版本的场景集格式。仅当它是之前生成的冻结清单时，才允许复用该目录。
        if not (
            isinstance(descriptor, dict)
            and "schema" not in descriptor
            and descriptor.get("schema_version") in (INSTANCE_SCHEMA_VERSION, POLICY_SCHEMA_VERSION)
            and isinstance(descriptor.get("suite_id"), str)
            and isinstance(descriptor.get("instances"), list)
        ):
            raise ValueError("Choose a freeze directory separate from a scenario set or other manifest")
    # Resolve all seeds before writing so a malformed task cannot leave a partial suite.
    # 写入前先解析全部种子的任务，避免因个别任务无效而留下不完整的套件。
    standalone = _standalone(suite, task_loader)
    entries = []
    files = {}
    snapshots = {}
    runs = _instances(
        suite,
        task_loader,
        standalone=standalone,
        snapshots=snapshots,
        bundled_options={
            "resource_source": resource_source,
            "resource_overrides": resource_overrides,
            "pin_local_images": pin_local_images,
        },
    )
    for ordinal, (entry, definition) in enumerate(runs):
        entry["path"] = f"scenarios/instance_{ordinal:06d}.yaml"
        files[entry["path"]] = definition
        entries.append(entry)
    manifest = _manifest(suite, entries)
    if standalone:
        definition = _replay_definition(suite, entries)
        catalogs = {}
        for index, (alias, snapshot) in enumerate(snapshots.items()):
            filename = f"catalogs/catalog_{index:06d}.yaml"
            catalogs[alias] = filename
            files[filename] = snapshot
        if catalogs:
            definition["resource_catalogs"] = catalogs
        files["suite.yaml"] = definition
    files["manifest.yaml"] = manifest
    _check_freeze_layout(output, files)

    inputs = catalog_inputs(suite) | {item.path.resolve() for item in suite.scenarios}
    for item in suite.scenarios:
        owner = scenario_set_for_file(item.path, "scenarios")
        if owner:
            inputs.update(owner.definition_files())
    with staged_outputs(output, files, inputs=inputs, kind="freeze") as staging:
        for name, data in files.items():
            _write_yaml(staging / name, data)
        _verify_frozen(staging, entries)
        if standalone:
            for name, expected in files.items():
                if not same_condition(read_yaml(staging / name), expected):
                    raise ValueError(f"Frozen replay data changed on reload: {name}")
    return manifest


def _verify_frozen(output: Path, entries: list[dict[str, Any]]) -> None:
    """Reload frozen instances and check that the protocol and configuration digest survive
    serialization.

    重新读取冻结实例，检查保存前后的评测协议和配置摘要是否一致。
    """
    if any("evaluation_protocol" in entry for entry in entries):
        # Reload each frozen bundled instance and check its evaluation protocol, step limit and
        # effective configuration digest.
        # 重新加载每个已冻结的内置实例，核对评测协议、步数上限和有效配置摘要。
        from pivotbench.core.protocol import (
            DIGEST_CONFIG_KEY,
            PROTOCOL_CONFIG_KEY,
            evaluation_config_digest,
        )
        from pivotbench.envs.enterprise.scenario import load_scenario_config

        for entry in entries:
            restored = load_scenario_config(output / entry["path"], dry_run=True)
            protocol = restored.get(PROTOCOL_CONFIG_KEY)
            digest = evaluation_config_digest(restored)
            if restored.get("max_steps") != entry["max_steps"]:
                raise ConfigError(
                    "frozen max_steps does not match the instance manifest",
                    context={
                        "instance_id": entry.get("instance_id"),
                        "expected_max_steps": entry["max_steps"],
                        "restored_max_steps": restored.get("max_steps"),
                    },
                )
            if protocol != entry.get(PROTOCOL_CONFIG_KEY):
                raise ConfigError(
                    "frozen evaluation protocol changed on reload",
                    context={
                        "instance_id": entry.get("instance_id"),
                        "expected_protocol": entry.get(PROTOCOL_CONFIG_KEY),
                        "restored_protocol": protocol,
                    },
                )
            if digest != entry.get(DIGEST_CONFIG_KEY) or restored.get(DIGEST_CONFIG_KEY) != digest:
                raise ConfigError(
                    "frozen evaluation digest mismatch on reload",
                    context={
                        "instance_id": entry.get("instance_id"),
                        "expected_digest": entry.get(DIGEST_CONFIG_KEY),
                        "restored_digest": digest,
                    },
                )
