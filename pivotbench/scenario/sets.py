"""Versioned, data-only scenario sets.

The framework has no built-in scenario list. A scenario set supplies names, optional
profiles and suite path conventions. Explicit files never need a default scenario set.

场景集以带版本的数据文件定义。场景名称、可选共享配置和套件路径规则均由场景集提供。框架不内置场景列表，直接指定文件时无需设置默认场景集。
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from functools import lru_cache
import hashlib
import os
from pathlib import Path
from typing import Any

from pivotbench.core.exceptions import ConfigError
from pivotbench.core.portable import parse_json
from pivotbench.scenario.yaml_io import parse_yaml

SCENARIO_SET_SCHEMA = "pivotbench.scenario-set/v1"
REGISTRY_SCHEMA = "pivotbench.scenario-set-registry/v1"
ENV_ROOT = "PIVOTBENCH_SCENARIO_SET_ROOT"


def _mapping(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ConfigError(f"{name} must be a mapping with string keys")
    return value


def _label(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value.strip() != value:
        raise ConfigError(f"{name} must be a non-empty string")
    return value


def _inside(root: Path, relative: str) -> Path:
    """Resolve a manifest reference without following links outside its owner.

    解析清单引用的路径，确保解析后的文件仍位于所属目录内。
    """
    relative = _label(relative, "scenario set path").replace("\\", "/")
    path = Path(relative)
    if path.anchor or ".." in path.parts or ":" in relative:
        raise ConfigError("scenario set path must stay within its directory", context={"path": relative})
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root):
        raise ConfigError("scenario set path escapes its directory", context={"path": relative})
    return resolved


@lru_cache(maxsize=128)
def _cached_yaml(path: Path, contents: bytes) -> dict[str, Any]:
    # The key includes the file contents, not just a name or modification time.
    # 缓存键包含文件内容，避免仅凭文件名或修改时间复用旧配置。
    import yaml
    try:
        return _mapping(parse_yaml(contents.decode("utf-8")), str(path))
    except (ValueError, yaml.YAMLError) as exc:
        raise ConfigError("invalid scenario set YAML", context={"path": str(path), "error": str(exc)}) from exc


def _contents(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise ConfigError("cannot read scenario set file", context={"path": str(path), "error": str(exc)}) from exc


def _document(path: Path) -> dict[str, Any]:
    return _cached_yaml(path, _contents(path))


def _stem(name: str) -> str:
    return _label(name, "scenario set reference").replace("\\", "/").removesuffix(".yaml")


@dataclass(frozen=True)
class ScenarioSet:
    """A resolved scenario set. YAML files cannot select Python modules or run hooks.

    已解析的场景集。YAML 文件不能指定 Python 模块或执行回调。
    """

    root: Path
    scenario_set_id: str
    version: str
    _manifest: dict[str, Any] = field(repr=False, compare=False)

    @property
    def identity(self) -> dict[str, str]:
        """Return the scenario set identifier and version.

        返回场景集标识和版本号。
        """
        return {"scenario_set_id": self.scenario_set_id, "version": self.version}

    @property
    def defaults(self) -> dict[str, Any]:
        """Return an independent copy of the manifest defaults.

        返回清单中默认配置的独立副本。
        """
        return deepcopy(_mapping(self._manifest.get("defaults", {}), "defaults"))

    def directory(self, group: str) -> Path:
        """Resolve the directory for a manifest group, using its name as the default.

        解析清单中指定分组的目录，缺省时使用分组名。
        """
        directories = _mapping(self._manifest.get("directories", {}), "directories")
        return _inside(self.root, directories.get(group, group))

    def aliases(self, group: str) -> dict[str, str]:
        """Return the mapping from aliases to canonical names for a group.

        返回指定分组中别名到规范名称的映射。
        """
        aliases = _mapping(self._manifest.get("aliases", {}), "aliases")
        return dict(_mapping(aliases.get(group, {}), f"aliases.{group}"))

    def canonical_name(self, group: str, name: str) -> str:
        """Resolve a reference or alias to its canonical name without the .yaml suffix.

        将引用或别名规范化为不含 .yaml 后缀的名称。
        """
        name = _stem(name)
        return _stem(self.aliases(group).get(name, name))

    def names(self, group: str, *, include_aliases: bool = False) -> list[str]:
        """List group entries in sorted order, optionally including aliases.

        按名称排序列出指定分组的条目，可选择包含别名。
        """
        directory = self.directory(group)
        names = {
            p.relative_to(directory).with_suffix("").as_posix()
            for p in directory.rglob("*.yaml") if p.is_file() and p.resolve().is_relative_to(directory)
        }
        if include_aliases:
            names.update(self.aliases(group))
        return sorted(names)

    def _path(self, group: str, name: str) -> Path:
        path = _inside(self.directory(group), self.canonical_name(group, name) + ".yaml")
        if not path.is_file():
            raise ConfigError(
                f"scenario set {group[:-1]} does not exist",
                context={**self.identity, "name": name, "path": str(path)},
            )
        return path

    def scenario_path(self, name: str) -> Path:
        """Resolve a name or alias to an existing scenario file.

        按名称或别名返回已存在的场景文件路径。
        """
        return self._path("scenarios", name)

    def suite_path(self, name: str) -> Path:
        """Resolve a name or alias to an existing suite file.

        按名称或别名返回已存在的评测套件文件路径。
        """
        return self._path("suites", name)

    def default_suite(self) -> str:
        """Verify that the default suite exists and return its declared name.

        核对默认套件文件是否存在，并返回清单中的默认套件名称。
        """
        name = _label(self.defaults.get("suite"), "defaults.suite")
        self.suite_path(name)
        return name

    def suite_base(self, suite_path: Path) -> Path:
        """Return the base directory for relative suite paths according to the manifest.

        根据清单约定返回解析套件内相对路径的基准目录。
        """
        return self.root if self._manifest.get("suite_paths") == "scenario_set" else suite_path.parent

    def profile(self, name: str) -> dict[str, Any]:
        """Load the named profile and return an independent copy.

        加载指定名称的共享配置并返回独立副本。
        """
        profiles = _mapping(self._manifest.get("profiles", {}), "profiles")
        if name not in profiles:
            raise ConfigError("unknown scenario profile", context={**self.identity, "profile": name})
        return deepcopy(_document(_inside(self.root, profiles[name])))

    def definition_files(self) -> set[Path]:
        """Inputs that a frozen output or report must not overwrite.

        列出冻结实例或写入报告时需要保留的输入文件。
        """
        paths = {self.root / "manifest.yaml"}
        for group in ("profiles", "metadata"):
            paths.update(_inside(self.root, name) for name in self._manifest.get(group, {}).values())
        if "alias_index" in self._manifest:
            paths.add(_inside(self.root, self._manifest["alias_index"]))
        if "checksums" in self._manifest:
            paths.add(self.checksums_path)
        return paths

    def metadata_path(self, name: str) -> Path:
        """Resolve a metadata name to the file path declared in the manifest.

        返回清单中指定名称对应的元数据文件路径。
        """
        mapping = _mapping(self._manifest.get("metadata", {}), "metadata")
        if name not in mapping:
            raise ConfigError("unknown scenario set metadata", context={**self.identity, "key": name})
        return _inside(self.root, mapping[name])

    @property
    def checksums_path(self) -> Path:
        """Return the path to the checksum file declared in the manifest.

        返回清单指定的校验和文件路径。
        """
        return _inside(self.root, self._manifest.get("checksums"))

    @property
    def has_checksums(self) -> bool:
        """Check whether the manifest declares a checksum file.

        判断清单是否声明了校验和文件。
        """
        return "checksums" in self._manifest

    def verify(self) -> int:
        """Check release membership and file hashes against the scenario set lock.

        对照场景集的校验清单核对发布文件列表和各文件的摘要。
        """
        lock = self.checksums_path
        try:
            expected = _mapping(parse_json(lock.read_text(encoding="utf-8")), "scenario set checksums")
        except (OSError, ValueError) as exc:
            raise ConfigError("cannot read scenario set checksums", context={"path": str(lock)}) from exc
        if not expected:
            raise ConfigError("empty scenario set checksums")
        tracked = {"manifest.yaml"}
        if "alias_index" in self._manifest:
            tracked.add(self._manifest["alias_index"])
        for group in ("scenarios", "suites"):
            for name in self.names(group):
                tracked.add(self._path(group, name).relative_to(self.root).as_posix())
            for alias in self.aliases(group):
                self._path(group, alias)
        for group in ("profiles", "metadata"):
            tracked.update(_mapping(self._manifest.get(group, {}), group).values())
        if tracked != set(expected):
            raise ConfigError("scenario set membership mismatch", context={"paths": sorted(tracked ^ set(expected))})
        for name, checksum in expected.items():
            file = _inside(self.root, name)
            if not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest() != checksum:
                raise ConfigError("scenario set checksum mismatch", context={"file": name})
        return len(expected)


def _read_manifest(path: Path) -> ScenarioSet:
    return _manifest_from_bytes(path, _contents(path))


def _manifest_from_bytes(path: Path, contents: bytes) -> ScenarioSet:
    data = _cached_yaml(path, contents)
    if "alias_index" not in data:
        return _validated_manifest(path, contents)
    if "aliases" in data:
        raise ConfigError("declare either aliases or alias_index")
    index = _inside(path.parent, data["alias_index"])
    return _validated_manifest(path, contents, index, _contents(index))


@lru_cache(maxsize=32)
def _validated_manifest(
    path: Path, contents: bytes, index: Path | None = None, index_bytes: bytes = b"",
) -> ScenarioSet:
    """Validate a scenario set manifest and use the aliases from a separate index when supplied.

    校验场景集清单，并在提供独立索引时使用其中的别名。
    """
    data = _cached_yaml(path, contents)
    if index is not None:
        aliases = _cached_yaml(index, index_bytes).get("aliases")
        data = {**data, "aliases": _mapping(aliases, "aliases")}
    if data.get("schema") != SCENARIO_SET_SCHEMA:
        raise ConfigError("unsupported scenario set schema", context={"path": str(path)})
    if data.get("suite_paths", "suite") not in ("scenario_set", "suite"):
        raise ConfigError("suite_paths must be scenario_set or suite")
    scenario_set = ScenarioSet(
        path.parent, _label(data.get("scenario_set_id"), "scenario_set_id"), _label(data.get("version"), "version"), data,
    )
    for group in ("suites", "scenarios"):
        base = scenario_set.directory(group)
        for key, target in scenario_set.aliases(group).items():
            _inside(base, _stem(key))
            _inside(base, _stem(target))
    for key in ("profiles", "metadata"):
        for item in _mapping(data.get(key, {}), key).values():
            _inside(scenario_set.root, item)
    return scenario_set


def read_registry(registry: Path) -> tuple[str | None, dict[str, dict[str, Any]]]:
    """Read local bindings and optional catalog metadata without loading any tasks.

    读取本地绑定及可选的目录元数据，无需加载任务。
    """
    data = _document(registry)
    if data.get("schema") != REGISTRY_SCHEMA:
        raise ConfigError("unsupported scenario set registry", context={"path": str(registry)})
    entries = {}
    for key, value in _mapping(data.get("scenario_sets"), "scenario_sets").items():
        _label(key, "scenario_set_id")
        # Original path-only registries remain valid for runtime use.
        # 运行时仍可读取只记录路径的早期注册表。
        entry = {"path": value} if isinstance(value, str) else _mapping(value, key)
        if "path" in entry:
            _label(entry["path"], "scenario set path")
        elif not (entry.get("source") == "community" and entry.get("url")):
            raise ConfigError("missing local scenario set path", context={"scenario_set": key})
        entries[key] = deepcopy(entry)
    default = data.get("default")
    if default is not None and "path" not in entries.get(_label(default, "default"), {}):
        raise ConfigError("registry default must name a local scenario set")
    return default, entries


def registered_collection(registry: Path, key: str, entry: dict[str, Any]) -> ScenarioSet:
    """Resolve only a local path, with the registry directory as the boundary.

    以注册表所在目录为边界，仅解析其内部的本地路径。
    """
    path = _inside(registry.parent.resolve(), entry["path"])
    collection = load_scenario_set(path)
    if collection.scenario_set_id != key:
        raise ConfigError("registry ID does not match manifest", context={"id": key, **collection.identity})
    return collection


def _registered(reference: str | None) -> ScenarioSet:
    """A checkout may opt in through its external registry, never a bundled fallback.

    本地仓库可通过外部注册表声明场景集，框架不回退到内置副本。
    """
    for directory in dict.fromkeys((Path.cwd(), Path(__file__).resolve().parents[2])):
        registry = directory / "scenarios" / "registry.yaml"
        if not registry.is_file():
            continue
        default, entries = read_registry(registry)
        requested = reference if reference is not None else default
        if requested is not None and "path" in entries.get(requested, {}):
            return registered_collection(registry, requested, entries[requested])
    raise ConfigError(
        "No matching scenario set. Supply a scenario or suite file, a scenario set root, or PIVOTBENCH_SCENARIO_SET_ROOT",
        context={"scenario_set": reference},
    )


def load_registered_scenario_set(name: str) -> ScenarioSet:
    """Look up an identifier strictly in the registry, even if a local file shadows it.

    严格按注册表中的标识查找场景集，即使有同名本地文件也使用注册项。
    """
    return _registered(_label(name, "scenario_set_id"))


def load_scenario_set(reference: str | Path | ScenarioSet | None = None) -> ScenarioSet:
    """Select an explicit directory, manifest, registry name or configured default.

    按显式目录、清单文件、注册名称或已配置的默认值选择场景集。
    """
    if isinstance(reference, ScenarioSet):
        return reference
    if reference is None:
        reference = os.environ.get(ENV_ROOT) or None
    if reference is None:
        return _registered(None)
    else:
        path = Path(reference).expanduser()
        if isinstance(reference, str) and not path.exists() and path.name == reference:
            return _registered(reference)
    if path.is_dir():
        path = path / "manifest.yaml"
    if path.name != "manifest.yaml" or path.resolve().parent != path.parent.resolve():
        raise ConfigError("a scenario set must supply its own manifest.yaml", context={"path": str(path)})
    return _read_manifest(path.resolve())


def scenario_set_for_file(path: Path, group: str) -> ScenarioSet | None:
    """Find an owning manifest by schema and membership, never by directory name.

    根据清单格式和文件归属查找场景集，目录名不参与判断。
    """
    file = path.expanduser().resolve()
    for parent in file.parents:
        manifest = parent / "manifest.yaml"
        if not manifest.is_file():
            continue
        contents = _contents(manifest)
        # An unrelated application or a frozen run may own a manifest.yaml.
        # 其他应用程序和已冻结的评测也可能使用 manifest.yaml。
        if SCENARIO_SET_SCHEMA.encode() not in contents:
            continue
        if _cached_yaml(manifest, contents).get("schema") != SCENARIO_SET_SCHEMA:
            continue
        if manifest.resolve().parent != parent:
            raise ConfigError("scenario set manifest escapes its directory")
        scenario_set = _manifest_from_bytes(manifest, contents)
        if file.is_relative_to(scenario_set.directory(group)):
            return scenario_set
    return None


def resolve_scenario_reference(
    reference: str | Path, *, scenario_set_root: str | Path | ScenarioSet | None = None,
) -> Path:
    """Use an existing local file first, then look up a scenario by name in the scenario set.

    优先解析已有的本地文件，否则按场景集中的场景名称查找路径。
    """
    path = Path(reference).expanduser()
    if path.is_file():
        return path.resolve()
    return load_scenario_set(scenario_set_root).scenario_path(str(reference))


def resolve_suite_reference(
    reference: str | Path, *, scenario_set_root: str | Path | ScenarioSet | None = None,
) -> tuple[Path, Path]:
    """Resolve a suite file or logical name and return its path and base directory for relative
    references.

    解析套件文件或逻辑名称，返回文件路径和套件内相对路径的基准目录。
    """
    path = Path(reference).expanduser()
    if path.is_file():
        path = path.resolve()
        scenario_set = scenario_set_for_file(path, "suites")
        return path, scenario_set.suite_base(path) if scenario_set else path.parent
    scenario_set = load_scenario_set(scenario_set_root)
    path = scenario_set.suite_path(str(reference))
    return path, scenario_set.suite_base(path)
