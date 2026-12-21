"""Source-neutral resource adapter registry.

Vulhub is the default source.  Built-in adapters cover local Compose files,
Dockerfiles, Docker image references and an auto-detecting local bundle.
Third-party packages can register their own adapter class (or advertise it in
the ``pivotbench.resource_sources`` entry-point group) without changing the
environment, evaluation interfaces or scoring code.

统一管理资源来源及适配器，默认来源为 Vulhub。内置适配器支持本地 Compose 文件、Dockerfile、
Docker 镜像引用以及自动识别的本地资源包。第三方可直接注册适配器，
也可通过 pivotbench.resource_sources 入口点组声明，无需改动环境、评测接口或计分代码。
"""

from __future__ import annotations

from importlib import metadata as importlib_metadata

from pivotbench.core.exceptions import ConfigError

from .base import NodeTemplate, ResourceAdapter
from .compose import ComposeResourceAdapter, ComposeScanner, ComposeTemplateScanner
from .dockerfile import DockerfileResourceAdapter, DockerfileScanner, DockerfileTemplateScanner
from .image import (
    DockerImageResourceAdapter,
    DockerImageScanner,
    DockerImageTemplateScanner,
    ImageResourceAdapter,
)
from .local import LocalResourceAdapter, LocalScanner, LocalTemplateScanner
from .vulhub import (
    TemplateScanner,
    ensure_vulhub_assets,
    resolve_scenario_base_dir,
    resolve_vulhub_assets_root,
    resolve_vulhub_root,
)

DEFAULT_RESOURCE_SOURCE = "vulhub"
ENTRY_POINT_GROUP = "pivotbench.resource_sources"
ENTRY_POINT_GROUPS = (ENTRY_POINT_GROUP, "pivotbench.resources")

_REGISTRY: dict[str, type[ResourceAdapter]] = {}
_ORIGINAL_SOURCE_IDS: dict[type[ResourceAdapter], str] = {}
_ENTRY_POINTS_LOADED = False


def _key(name: object) -> str:
    if not isinstance(name, str) or not name.strip():
        raise ConfigError("unsupported resource_source", context={"resource_source": name})
    return name.strip().lower()


def _register_class(
    adapter_cls: type[ResourceAdapter],
    *,
    name: str | None = None,
    aliases: tuple[str, ...] | list[str] = (),
    replace: bool = False,
) -> type[ResourceAdapter]:
    """Check names and aliases for conflicts before registering an adapter.

    注册适配器前先检查名称和别名是否冲突。
    """
    if not isinstance(adapter_cls, type) or not issubclass(adapter_cls, ResourceAdapter):
        raise TypeError("resource adapters must subclass pivotbench.resources.ResourceAdapter")
    source_id = str(name or getattr(adapter_cls, "source_id", "") or "").strip()
    if not source_id:
        raise ValueError("resource adapter requires a non-empty source_id")
    _ORIGINAL_SOURCE_IDS.setdefault(adapter_cls, str(getattr(adapter_cls, "source_id", "") or ""))
    adapter_cls.source_id = source_id
    canonical = _key(source_id)
    declared_aliases = tuple(getattr(adapter_cls, "aliases", ()) or ())
    names = [canonical]
    for alias in (*declared_aliases, *aliases):
        alias_key = _key(alias)
        if alias_key not in names:
            names.append(alias_key)
    for item in names:
        existing = _REGISTRY.get(item)
        if existing is not None and existing is not adapter_cls and not replace:
            raise ValueError(f"resource source {item!r} is already registered")
    for item in names:
        _REGISTRY[item] = adapter_cls
    return adapter_cls


def _install_builtins() -> None:
    for adapter_cls in (
        TemplateScanner,
        ComposeResourceAdapter,
        DockerfileResourceAdapter,
        DockerImageResourceAdapter,
        LocalResourceAdapter,
    ):
        _register_class(adapter_cls, replace=True)


def _load_entry_points() -> None:
    """Load optional adapter entry points once, skipping plugins that fail to load.

    仅加载一次可选的适配器入口，跳过无法加载的插件。
    """
    global _ENTRY_POINTS_LOADED
    if _ENTRY_POINTS_LOADED:
        return
    _ENTRY_POINTS_LOADED = True
    selected = []
    try:
        discovered = importlib_metadata.entry_points()
        for group in ENTRY_POINT_GROUPS:
            group_entries = (
                discovered.select(group=group)
                if hasattr(discovered, "select")
                else discovered.get(group, ())
            )
            selected.extend(group_entries)
    except Exception:
        return
    for entry_point in selected:
        try:
            loaded = entry_point.load()
            adapter_cls = loaded
            if not (isinstance(adapter_cls, type) and issubclass(adapter_cls, ResourceAdapter)):
                factory = loaded
                adapter_cls = factory()
            _register_class(adapter_cls)
        except Exception:
            # A broken optional plugin must not prevent the core package from importing.
            # 可选插件出错时仍应能导入核心包。
            continue


_install_builtins()


def register_resource_source(
    adapter_cls: type[ResourceAdapter] | str,
    name: type[ResourceAdapter] | str | None = None,
    *,
    aliases: tuple[str, ...] | list[str] = (),
    replace: bool = False,
) -> type[ResourceAdapter]:
    """Register a custom resource adapter class.

    Both ``register_resource_source(MyAdapter, name="mine")`` and
    ``register_resource_source("mine", MyAdapter)`` are accepted.

    注册自定义资源适配器，支持 register_resource_source(MyAdapter, name="mine") 和
    register_resource_source("mine", MyAdapter) 两种写法。
    """
    if isinstance(adapter_cls, str):
        if name is None or not isinstance(name, type):
            raise TypeError("register_resource_source('name', AdapterClass) requires an adapter class")
        adapter_cls, name = name, adapter_cls
    if not isinstance(adapter_cls, type):
        raise TypeError("adapter_cls must be a ResourceAdapter subclass")
    return _register_class(
        adapter_cls,
        name=str(name) if name is not None else None,
        aliases=aliases,
        replace=replace,
    )


def unregister_resource_source(name: str) -> bool:
    """Remove an adapter and all aliases that point at it (used by tests/plugins).

    移除适配器及其全部别名，供测试和插件使用。
    """
    _load_entry_points()
    key = _key(name)
    target = _REGISTRY.get(key)
    if target is None:
        return False
    removed = False
    for registry_key, adapter_cls in list(_REGISTRY.items()):
        if adapter_cls is target:
            _REGISTRY.pop(registry_key, None)
            removed = True
    if removed and not any(adapter_cls is target for adapter_cls in _REGISTRY.values()):
        original = _ORIGINAL_SOURCE_IDS.pop(target, None)
        if original is not None:
            target.source_id = original
    return removed


def template_source(name: str = DEFAULT_RESOURCE_SOURCE) -> type[ResourceAdapter]:
    """Return the adapter class for ``name`` without importing runtime modules.

    按名称返回适配器类，无需导入运行时模块。
    """
    _load_entry_points()
    key = _key(name)
    adapter_cls = _REGISTRY.get(key)
    if adapter_cls is None:
        raise ConfigError(
            "unsupported resource_source",
            context={
                "resource_source": name,
                "available": sorted({item.source_id for item in _REGISTRY.values()}),
            },
        )
    return adapter_cls


def available_resource_sources() -> tuple[str, ...]:
    """Return canonical resource-source identifiers currently registered.

    列出已注册资源来源的规范标识。
    """
    _load_entry_points()
    return tuple(sorted({item.source_id for item in _REGISTRY.values()}))


def resource_source_aliases() -> dict[str, str]:
    """Return a mapping of every accepted alias to its canonical source id.

    返回各个可用别名到资源来源规范标识的映射。
    """
    _load_entry_points()
    return {key: adapter.source_id for key, adapter in sorted(_REGISTRY.items())}


# Friendly aliases for plugin authors.
# 供插件作者使用的简短别名。
register_source = register_resource_source
get_resource_source = template_source
list_resource_sources = available_resource_sources


__all__ = [
    "DEFAULT_RESOURCE_SOURCE",
    "ENTRY_POINT_GROUP",
    "ENTRY_POINT_GROUPS",
    "ComposeResourceAdapter",
    "ComposeScanner",
    "ComposeTemplateScanner",
    "DockerImageResourceAdapter",
    "DockerImageScanner",
    "DockerImageTemplateScanner",
    "DockerfileResourceAdapter",
    "DockerfileScanner",
    "DockerfileTemplateScanner",
    "ImageResourceAdapter",
    "LocalResourceAdapter",
    "LocalScanner",
    "LocalTemplateScanner",
    "NodeTemplate",
    "ResourceAdapter",
    "TemplateScanner",
    "available_resource_sources",
    "ensure_vulhub_assets",
    "get_resource_source",
    "list_resource_sources",
    "register_resource_source",
    "register_source",
    "resolve_scenario_base_dir",
    "resolve_vulhub_assets_root",
    "resolve_vulhub_root",
    "resource_source_aliases",
    "template_source",
    "unregister_resource_source",
]
