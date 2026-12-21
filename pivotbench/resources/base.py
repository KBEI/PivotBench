"""Resource-source adapter contract shared by every runtime backend.

The evaluator and the enterprise-network environment consume *templates*.
An adapter turns an arbitrary local resource library (Vulhub, Compose files,
Dockerfiles, image references, or a custom source) into the same small
template model.  Nothing above this layer needs to know where a template came
from.

各运行后端共用的资源适配器接口。适配器将 Vulhub、Compose 文件、Dockerfile、
镜像引用或自定义来源的本地资源转换为统一模板。评测器和企业网络环境通过模板读取资源，无需区分具体来源。
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar

from pivotbench.core.exceptions import ConfigError, EnvError


COMPOSE_NAMES = (
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
)

COMPOSE_GLOBS = (
    "docker-compose*.yml",
    "docker-compose*.yaml",
    "compose*.yml",
    "compose*.yaml",
)

# Accepted in existing source documents and snapshots, never emitted.
# 仅在读取已有资源定义和快照时接受此写法，输出时使用规范字段。
LEGACY_ROOT_FIELD = "vulhub_root"

COMMON_ROOT_FIELDS = (
    "resource_root",
    LEGACY_ROOT_FIELD,
    "resources_root",
    "resource_dir",
    "resource_path",
    "source_root",
    "root",
    "compose_root",
    "compose_file",
    "compose_template",
    "resource_file",
    "dockerfile_root",
    "dockerfile",
    "context",
    "build_context",
)


INLINE_SERVICE_FIELDS = (
    "cap_add",
    "command",
    "entrypoint",
    "healthcheck",
    "init",
    "labels",
    "privileged",
    "read_only",
    "security_opt",
    "shm_size",
    "stdin_open",
    "tmpfs",
    "tty",
    "ulimits",
    "user",
    "working_dir",
)


def inline_service_options(node: Mapping[str, Any]) -> dict[str, Any]:
    """Materialize options owned by an inline image or Dockerfile binding.

    提取内联镜像或 Dockerfile 绑定声明的服务选项。
    """
    service: dict[str, Any] = {}
    raw_service = node.get("service") or node.get("compose_service")
    if isinstance(raw_service, Mapping):
        service.update(deepcopy(dict(raw_service)))
    for field_name in INLINE_SERVICE_FIELDS:
        if field_name in node:
            service[field_name] = deepcopy(node[field_name])
    if isinstance(node.get("volumes"), list):
        service["volumes"] = deepcopy(node["volumes"])
    if isinstance(node.get("expose"), list):
        service["expose"] = deepcopy(node["expose"])
    return service


def normalize_environment(value: Any) -> dict[str, Any]:
    """Normalize Compose's mapping or ``KEY=VALUE`` list environment form.

    将 Compose 中以映射或 KEY=VALUE 列表给出的环境变量转换为统一格式。
    """
    if isinstance(value, Mapping):
        return dict(value)
    if isinstance(value, list):
        normalized: dict[str, Any] = {}
        for item in value:
            text = str(item)
            key, separator, raw = text.partition("=")
            if key:
                # Compose treats a bare name as host pass-through (null) and only an explicit
                # equals sign as an empty-string value.
                # Compose 中只有变量名时，值由主机环境传入，解析为 null。显式写出等号并留空才表示空字符串。
                normalized[key] = raw if separator else None
        return normalized
    return {}


@dataclass(frozen=True, slots=True)
class NodeTemplate:
    """A source-neutral template that can materialize Compose services.

    File-backed templates (Vulhub and Compose) point at their original Compose
    file.  Generated templates (Dockerfile and image references) carry the
    equivalent Compose document inline.  All of them expose the same service
    metadata, and :meth:`load_compose` is the only interface the topology
    builder uses to read the definition.

    可生成 Compose 服务的通用节点模板。Vulhub 和 Compose 模板指向原始文件，
    Dockerfile 和镜像模板内嵌等价的 Compose 文档。所有模板提供相同的服务元数据，
    拓扑构建器统一通过 load_compose 读取定义。
    """

    template_id: str
    relative_path: str
    category: str
    case_name: str
    compose_file: Path | None = None
    services: list[str] = field(default_factory=list)
    images: dict[str, str] = field(default_factory=dict)
    ports: dict[str, list[str]] = field(default_factory=dict)
    environment: dict[str, dict[str, Any]] = field(default_factory=dict)
    volumes: dict[str, list[str]] = field(default_factory=dict)
    compose: Mapping[str, Any] | None = field(default=None, repr=False)
    base_dir: Path | None = field(default=None, repr=False)
    resource_kind: str = "compose"
    capabilities: Mapping[str, bool] = field(default_factory=dict)
    service_capabilities: Mapping[str, Mapping[str, bool]] = field(default_factory=dict)

    def capabilities_for_service(self, service_name: str | None = None) -> dict[str, bool]:
        """Return capabilities for one service, falling back to template-level flags.

        返回指定服务的能力标记，缺省时沿用模板级设置。
        """
        if service_name is not None and self.service_capabilities:
            return dict(self.service_capabilities.get(service_name, {}))
        return dict(self.capabilities)

    def load_compose(self) -> dict[str, Any]:
        """Return a private Compose document for this template.

        返回该模板的 Compose 文档副本。
        """
        if self.compose is not None:
            document = deepcopy(dict(self.compose))
        elif self.compose_file is not None:
            try:
                import yaml
            except ImportError as exc:  # pragma: no cover - base dependency
                raise EnvError("PyYAML is required to load resource templates") from exc
            document = yaml.safe_load(self.compose_file.read_text(encoding="utf-8")) or {}
        else:
            raise EnvError(
                "resource template has no Compose document",
                context={"template_id": self.template_id},
            )
        if not isinstance(document, dict):
            raise EnvError(
                "resource template Compose content must be a mapping",
                context={"template_id": self.template_id},
            )
        return document

    @property
    def work_dir(self) -> Path:
        """Directory against which relative Compose paths are resolved.

        解析 Compose 相对路径时使用的基准目录。
        """
        if self.base_dir is not None:
            return Path(self.base_dir)
        if self.compose_file is not None:
            return self.compose_file.parent
        return Path.cwd()

    def select_services(self, names: list[str] | tuple[str, ...]) -> "NodeTemplate":
        """Return a copy that exposes only the named services.

        返回仅包含指定服务的模板副本。
        """
        wanted = [str(name) for name in names]
        missing = [name for name in wanted if name not in self.services]
        if not wanted or missing:
            raise EnvError(
                "resource template does not define the requested service",
                context={"template_id": self.template_id, "missing": missing},
            )
        document = self.load_compose()
        services = document.get("services", {})
        if not isinstance(services, Mapping):
            raise EnvError(
                "resource template services must be a mapping",
                context={"template_id": self.template_id},
            )
        document["services"] = {name: deepcopy(services[name]) for name in wanted}
        keep = set(wanted)
        selected_service_caps: dict[str, dict[str, bool]] = {}
        if self.service_capabilities:
            for name in wanted:
                if name in self.service_capabilities:
                    selected_service_caps[name] = dict(self.service_capabilities[name])
            merged_caps: dict[str, bool] = {}
            for caps in selected_service_caps.values():
                for key, value in caps.items():
                    merged_caps[key] = merged_caps.get(key, False) or bool(value)
            capabilities = merged_caps
        else:
            capabilities = dict(self.capabilities)
        return NodeTemplate(
            template_id=f"{self.template_id}#{','.join(wanted)}",
            relative_path=self.relative_path,
            category=self.category,
            case_name=self.case_name if len(wanted) == 1 else self.case_name,
            compose_file=self.compose_file,
            services=list(wanted),
            images={key: value for key, value in self.images.items() if key in keep},
            ports={key: list(value) for key, value in self.ports.items() if key in keep},
            environment={key: deepcopy(value) for key, value in self.environment.items() if key in keep},
            volumes={key: list(value) for key, value in self.volumes.items() if key in keep},
            compose=document,
            base_dir=self.base_dir,
            resource_kind=self.resource_kind,
            capabilities=capabilities,
            service_capabilities=selected_service_caps,
        )


class ResourceAdapter:
    """Base contract for resource-source adapters.

    Subclasses declare :attr:`source_id`, optional aliases and the top-level
    scenario fields that locate their local resources.  The environment itself
    only calls :meth:`resolve_node` and :meth:`NodeTemplate.load_compose`.

    资源适配器的基础接口。子类声明 source_id、可选别名和用于定位本地资源的场景顶层字段。
    环境只调用 resolve_node 和 NodeTemplate.load_compose。
    """

    source_id: ClassVar[str] = ""
    aliases: ClassVar[tuple[str, ...]] = ()
    # Scenario top-level fields accepted to locate the resource root, in order.
    # 按优先顺序列出可用于定位资源根目录的场景顶层字段。
    root_fields: ClassVar[tuple[str, ...]] = (
        "resource_root",
        "resources_root",
        "resource_dir",
        "resource_path",
        "source_root",
    )
    # Image references are self-contained. Omit synthetic roots from serialized configurations.
    # 镜像引用自身已包含所需信息，无需写入额外的根目录。
    emit_root: ClassVar[bool] = True

    def __init__(
        self,
        root: str | Path = ".",
        *,
        options: Mapping[str, Any] | None = None,
    ) -> None:
        self.resource_root = Path(root).expanduser().resolve()
        self.options = dict(options or {})

    @property
    def root(self) -> Path:
        """Short spelling used by resource adapters.

        适配器访问资源根目录的简写。
        """
        return self.resource_root

    @classmethod
    def _root_value(cls, data: Mapping[str, Any]) -> str | Path | None:
        # Always accept resource_root, the canonical field emitted by config_fields, alongside any
        # custom adapter aliases.
        # config_fields 统一输出 resource_root。自定义适配器即使声明了其他别名，也应接受此字段。
        for field_name in (*cls.root_fields, "resource_root"):
            value = data.get(field_name)
            if isinstance(value, (str, Path)) and str(value).strip():
                return value
        return None

    @classmethod
    def resolve_base_dir(
        cls,
        scenario_path: Path,
        *,
        explicit: Path | str | None = None,
    ) -> Path:
        """Resolve the directory against which relative resource roots are read.

        确定解析相对资源根路径时使用的基准目录。
        """
        if explicit is not None:
            return Path(explicit).expanduser().resolve()
        return Path(scenario_path).expanduser().resolve().parent

    @classmethod
    def resolve_root(cls, data: Mapping[str, Any], base_dir: str | Path) -> Path:
        """Resolve a scenario's local resource root against ``base_dir``.

        以 base_dir 为基准解析场景的本地资源根目录。
        """
        raw_root = cls._root_value(data)
        root = Path(base_dir).expanduser().resolve()
        if raw_root is None:
            return root
        path = Path(str(raw_root)).expanduser()
        if path.is_absolute():
            return path.resolve()
        return (root / path).resolve()

    @classmethod
    def uses_files(cls, data: Mapping[str, Any]) -> bool:
        """Whether this particular definition needs a root and file snapshot.

        判断当前定义是否需要资源根目录和文件快照。
        """
        return cls.emit_root

    @classmethod
    def inline_nodes_with_root(cls, data: Mapping[str, Any]) -> dict[str, Any]:
        """Preserve the meaning of inline references when materializing a file root.

        写入文件根目录时保持内联引用的原有含义。
        """
        return data["nodes"]

    @classmethod
    def config_fields(cls, root: Path, *, include_source: bool) -> dict[str, str]:
        """Serialize the generic local root and optional source name.

        将通用的本地资源根目录和可选的资源来源名称写入配置。
        """
        fields: dict[str, str] = {}
        if cls.emit_root:
            fields["resource_root"] = str(root)
        if include_source and cls.source_id:
            fields["resource_source"] = cls.source_id
        return fields

    @classmethod
    def node_reference(cls, node_config: Mapping[str, Any]) -> str | None:
        """Extract the resource reference from one scenario node.

        从单个场景节点提取资源引用。
        """
        for key in ("template", "image"):
            value = node_config.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    def scan(self) -> list[NodeTemplate]:
        """Enumerate discoverable templates in this source.

        列出此资源来源中可用的模板。
        """
        raise NotImplementedError

    def find(self, reference: str) -> NodeTemplate:
        """Return one template by its reference.

        按引用查找一个模板。
        """
        raise NotImplementedError

    def resolve(
        self,
        reference: str,
        *,
        node: Mapping[str, Any] | None = None,
    ) -> NodeTemplate:
        """Resolve a template, optionally using node-level resource options.

        解析模板，可同时应用节点级资源选项。
        """
        return self.find(reference)

    def resolve_node(self, node_config: Mapping[str, Any]) -> NodeTemplate:
        """Resolve the resource template referenced by a scenario node.

        解析场景节点引用的资源模板。
        """
        reference = type(self).node_reference(node_config)
        if reference is None:
            raise ConfigError(
                "node requires a resource reference",
                context={
                    "resource_source": type(self).source_id,
                    "hint": "set node.template (or node.image for image sources)",
                },
            )
        return self.resolve(reference, node=node_config)

    def filter(
        self,
        *,
        category: str | None = None,
        cve: str | None = None,
        keyword: str | None = None,
        port: str | int | None = None,
    ) -> list[NodeTemplate]:
        """Filter scan results by category, CVE/path keyword, or declared port.

        按类别、CVE、路径关键词或声明端口筛选本地模板。
        """
        results = self.scan()
        if category:
            results = [item for item in results if item.category == category]
        if cve:
            lowered = cve.lower()
            results = [item for item in results if lowered in item.relative_path.lower()]
        if keyword:
            lowered = keyword.lower()
            results = [item for item in results if lowered in item.relative_path.lower()]
        if port is not None:
            token = str(port)
            results = [
                item
                for item in results
                if any(token in mapping for ports in item.ports.values() for mapping in ports)
            ]
        return results


class FileBackedResourceAdapter(ResourceAdapter):
    """Shared helpers for adapters that discover local template directories.

    为从本地目录读取模板的适配器提供共用工具。
    """

    def require_root(self) -> Path:
        """Return the root or raise a clear environment error when it is absent.

        返回资源根目录，若缺失则抛出明确的环境错误。
        """
        if not self.root.exists():
            raise EnvError(
                "resource root does not exist",
                context={"resource_source": type(self).source_id, "path": str(self.root)},
            )
        return self.root


__all__ = [
    "COMPOSE_GLOBS",
    "COMPOSE_NAMES",
    "COMMON_ROOT_FIELDS",
    "LEGACY_ROOT_FIELD",
    "FileBackedResourceAdapter",
    "NodeTemplate",
    "ResourceAdapter",
    "normalize_environment",
]
