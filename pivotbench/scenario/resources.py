"""Read-only, versioned resource descriptions for standalone scenarios.

Catalog entries are data. Resolution never imports plugins, visits URLs or
constructs a runtime environment.

独立场景使用的只读资源描述，包含版本信息。解析目录条目时只读取数据，无需导入插件、访问网址或创建运行环境。
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .yaml_io import read_yaml


def _label(value: object, name: str) -> str:
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ValueError(f"{name} must be a non-empty string without surrounding whitespace")
    return value


def _mapping(data: object, name: str) -> Mapping:
    if not isinstance(data, Mapping):
        raise ValueError(f"{name} must be a mapping")
    for key in data:
        _label(key, f"{name} key")
    return data


def _check_fields(data: Mapping, allowed: set[str], name: str) -> None:
    extra = data.keys() - allowed
    if extra:
        raise ValueError(f"Unknown {name} fields: {sorted(extra)}")


@dataclass(frozen=True, slots=True)
class ResourceDescriptor:
    """Small, passive description of a catalog entry.

    仅包含版本和元数据的资源目录条目。
    """

    version: str
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _label(self.version, "version")
        _mapping(self.metadata, "asset metadata")

    def to_dict(self) -> dict[str, Any]:
        """Return a dictionary containing the resource version and a copy of its metadata.

        返回包含资源版本和元数据副本的字典。
        """
        return {"version": self.version, "metadata": deepcopy(dict(self.metadata))}


class ResourceSource(Protocol):
    """An application may supply an existing read-only catalog by this contract.

    应用程序可通过此接口接入已有的只读资源目录。
    """

    @property
    def source_id(self) -> str:
        """Return the identifier of the resource source.

        返回资源来源标识。
        """
        ...

    def lookup(self, asset_id: str) -> ResourceDescriptor:
        """Return one descriptor or raise KeyError if the asset does not exist.

        返回资源描述，资源不存在时抛出 KeyError。
        """
        ...


@dataclass(frozen=True, slots=True)
class ResourceCatalog:
    """A read-only catalog indexed by asset ID, with a source identifier and an optional local
    file path.

    按资源标识索引的只读目录，记录资源来源和可选的本地文件路径。
    """
    source_id: str
    assets: Mapping[str, ResourceDescriptor]
    origin: Path | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        _label(self.source_id, "source_id")
        _mapping(self.assets, "assets")
        if not self.assets or not all(isinstance(item, ResourceDescriptor) for item in self.assets.values()):
            raise ValueError("assets must be a non-empty mapping of resource descriptors")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], *, origin: Path | None = None) -> ResourceCatalog:
        """Validate the catalog fields and build entries from their versions and metadata.

        校验目录字段，根据各条目的版本和元数据构建资源目录。
        """
        _check_fields(_mapping(data, "catalog"), {"source_id", "assets"}, "catalog")
        assets = {}
        for asset_id, raw in _mapping(data.get("assets"), "assets").items():
            _check_fields(_mapping(raw, "asset"), {"version", "metadata"}, "asset")
            assets[asset_id] = ResourceDescriptor(raw.get("version"), deepcopy(raw.get("metadata", {})))
        return cls(data.get("source_id"), assets, origin)

    def lookup(self, asset_id: str) -> ResourceDescriptor:
        """Return the descriptor for an asset ID or raise KeyError if it is missing.

        按资源标识返回相应描述，未找到时抛出 KeyError。
        """
        return self.assets[asset_id]

    def to_dict(self) -> dict[str, Any]:
        """Export the source identifier and all catalog entries as a dictionary.

        将来源标识和全部资源条目导出为字典。
        """
        return {"source_id": self.source_id, "assets": {key: item.to_dict() for key, item in self.assets.items()}}


@dataclass(frozen=True, slots=True)
class ResourceRef:
    """A logical source alias and key with optional version and source identity pins.

    用来源别名和资源标识引用资源，可选定版本及来源标识。
    """

    source: str
    asset_id: str
    version: str | None = None
    source_id: str | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        _label(self.source, "source")
        _label(self.asset_id, "asset_id")
        if self.version is not None:
            _label(self.version, "version")
        if self.source_id is not None:
            _label(self.source_id, "source_id")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ResourceRef:
        """Validate a resource reference and read its alias, asset ID and optional version and
        source constraints.

        校验引用字段，读取来源别名、资源标识和可选的版本及来源约束。
        """
        _check_fields(_mapping(data, "resource"), {"source", "asset_id", "version", "source_id"}, "resource")
        for key in ("version", "source_id"):
            if key in data:
                _label(data[key], key)
        return cls(data.get("source"), data.get("asset_id"), data.get("version"), source_id=data.get("source_id"))

    def resolve(self, sources: Mapping[str, ResourceSource]) -> dict[str, str]:
        """Look up the asset, check its source and version constraints, and return the resolved
        binding.

        查找资源并校验指定的来源和版本，返回实际绑定信息。
        """
        if self.source not in sources:
            raise ValueError(f"Missing resource source {self.source!r}")
        provider = sources[self.source]
        source_id = _label(provider.source_id, "source_id")
        if self.source_id is not None and self.source_id != source_id:
            raise ValueError(f"Conflicting resource source for {self.source!r}: "
                             f"expected {self.source_id!r}, found {source_id!r}")
        try:
            item = provider.lookup(self.asset_id)
        except KeyError as exc:
            raise ValueError(f"Missing asset {self.asset_id!r} in source {self.source!r}") from exc
        if not isinstance(item, ResourceDescriptor):
            raise ValueError(f"Invalid descriptor for {self.source}/{self.asset_id}")
        if self.version is not None and self.version != item.version:
            raise ValueError(f"Version mismatch for {self.source}/{self.asset_id}: "
                             f"expected {self.version!r}, found {item.version!r}")
        return {"source": self.source, "source_id": source_id, "asset_id": self.asset_id, "version": item.version}


def pinned_resources(bindings: object) -> dict[str, dict[str, str]]:
    """Check provenance supplied by custom task loaders before freezing a task.

    冻结任务前校验自定义任务加载器提供的资源来源信息。
    """
    rows = _mapping(bindings, "resource_bindings")
    if not rows:
        raise ValueError("resource_bindings must contain at least one binding")
    refs = {}
    for slot, row in rows.items():
        fields = ("source", "source_id", "asset_id", "version")
        if _mapping(row, "resource binding").keys() != set(fields):
            raise ValueError(f"Incomplete or unknown resource binding fields for {slot!r}")
        refs[slot] = {k: _label(row[k], k) for k in fields}
    return refs


def catalog_path(path: str | Path, *, base_dir: Path | None = None) -> Path:
    """Resolve a local catalog file path relative to the supplied base or the working directory.

    以给定目录或当前工作目录为基准解析本地资源目录文件路径。
    """
    if (not isinstance(path, (str, Path)) or not str(path).strip()
            or "://" in str(path) or str(path).replace("\\", "/").startswith("//")):
        raise ValueError("Catalog references must be local file paths")
    return ((base_dir or Path.cwd()) / Path(path).expanduser()).resolve()


def load_catalog(path: str | Path) -> ResourceCatalog:
    """Read exactly one local catalog and retain its origin for output collision checks.

    只读取一个本地资源目录文件，保留其路径以检查输出是否会覆盖输入。
    """
    origin = catalog_path(path)
    return ResourceCatalog.from_dict(read_yaml(origin), origin=origin)
