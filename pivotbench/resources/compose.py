"""Adapt local Docker Compose files or directories into templates, one per file. Nodes may refer
to a file, its directory or a service in it. This adapter reads local files without invoking
Docker.

本地 Docker Compose 模板适配器。资源可以是单个文件或包含多个文件的目录树。每个文件对应一个模板，节点可引用整个文件、
所在目录或其中的服务。适配器只读取本地文件，无需调用 Docker。
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path, PurePosixPath
from typing import Any

from pivotbench.core.exceptions import EnvError
from pivotbench.resources.base import (
    COMPOSE_GLOBS,
    COMPOSE_NAMES,
    LEGACY_ROOT_FIELD,
    FileBackedResourceAdapter,
    NodeTemplate,
    normalize_environment,
)
from pivotbench.resources.capabilities import redis_capability_for_service


def _safe_child(root: Path, candidate: Path) -> Path | None:
    """Resolve ``candidate`` and return it only when it stays under ``root``.

    解析候选路径，仅在其位于根目录内时返回。
    """
    try:
        resolved = candidate.expanduser().resolve()
        resolved.relative_to(root)
    except (OSError, ValueError):
        return None
    return resolved


def _without_suffix(value: str) -> str:
    path = PurePosixPath(value)
    return path.with_suffix("").as_posix() if path.suffix else value


class ComposeResourceAdapter(FileBackedResourceAdapter):
    """Discover Compose files and expose their services as node templates.

    查找 Compose 文件，并通过节点模板提供其中的服务。
    """

    source_id = "compose"
    aliases = (
        "docker-compose",
        "docker_compose",
        "compose-template",
        "compose_template",
    )
    root_fields = (
        "resource_root",
        "resources_root",
        "resource_dir",
        "resource_path",
        "source_root",
        "compose_root",
        "compose_file",
        "compose_template",
        "resource_file",
        LEGACY_ROOT_FIELD,
    )

    def __init__(self, root: str | Path = ".", *, options: Mapping[str, Any] | None = None):
        super().__init__(root, options=options)
        self._parsed: dict[Path, tuple[str, NodeTemplate]] = {}

    def _is_compose_path(self, path: Path) -> bool:
        return path.suffix.lower() in {".yml", ".yaml"}

    def _iter_compose_files(self) -> list[Path]:
        if self.root.is_file():
            if not self._is_compose_path(self.root):
                raise EnvError(
                    "Compose resource must be a YAML file or directory",
                    context={"path": str(self.root)},
                )
            return [self.root]

        self.require_root()
        found: set[Path] = set()
        if not self.root.is_dir():
            return []
        for name in COMPOSE_NAMES:
            for path in self.root.rglob(name):
                if path.is_file() and not self._is_ignored(path):
                    found.add(path)
        for pattern in COMPOSE_GLOBS:
            for path in self.root.rglob(pattern):
                if path.is_file() and not self._is_ignored(path):
                    found.add(path)
        return sorted(found, key=lambda item: item.as_posix().lower())

    def _is_ignored(self, path: Path) -> bool:
        parts = set(path.relative_to(self.root).parts)
        return bool(parts & {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv"})

    def scan(self) -> list[NodeTemplate]:
        """Read each discovered Compose file into a node template.

        将找到的每个 Compose 文件读取为一个节点模板。
        """
        return [self._read_template(path) for path in self._iter_compose_files()]

    def _explicit_template(self, reference: str) -> NodeTemplate | None:
        """A direct file or directory reference needs no recursive library scan.

        直接指定文件或目录时，无需递归遍历整个资源库。
        """
        path = _safe_child(self.root, self.root / reference)
        if path is None:
            raise EnvError("Compose reference escapes resource root", context={"reference": reference})
        if path.is_file() and self._is_compose_path(path):
            return self._read_template(path)
        if not path.is_dir() or self._is_ignored(path):
            return None
        matches = [
            item for item in path.iterdir()
            if any(item.match(pattern) for pattern in COMPOSE_GLOBS) and item.is_file()
        ]
        if len(matches) == 1:
            return self._read_template(matches[0])
        if len(matches) > 1:
            raise EnvError(
                "multiple Compose templates found in directory",
                context={"reference": reference, "matches": sorted(p.name for p in matches)},
            )
        return None

    def find(self, reference: str) -> NodeTemplate:
        """Look up a Compose template by file, directory or service reference.

        根据文件、目录或服务引用查找 Compose 模板。
        """
        if not isinstance(reference, str) or not reference.strip():
            raise EnvError(
                "Compose template reference must be a non-empty string",
                context={"resource_source": type(self).source_id},
            )
        raw = reference.strip()
        if "#" in raw:
            file_reference, _, service_reference = raw.partition("#")
            file_reference = file_reference or "."
            services = [item.strip() for item in service_reference.split(",") if item.strip()]
            if not services:
                raise EnvError(
                    "Compose service selector is empty",
                    context={"reference": reference},
                )
            return self._find_file_template(file_reference).select_services(services)

        normalized = raw.replace("\\", "/")
        while normalized.startswith("./"):
            normalized = normalized[2:]
        normalized = normalized.rstrip("/") or "."
        if self.root.is_dir():
            explicit = self._explicit_template(normalized)
            if explicit is not None:
                return explicit
        templates = self.scan()
        if not templates:
            raise EnvError(
                "Compose template not found",
                context={"reference": reference, "resource_root": str(self.root)},
            )

        if self.root.is_file():
            template = templates[0]
            if normalized in {".", "*", "default", "root", self.root.name, self.root.stem}:
                return template
            if normalized in template.services:
                return template.select_services([normalized])
            if normalized == template.relative_path.replace("\\", "/"):
                return template
            raise EnvError(
                "Compose template not found",
                context={
                    "reference": reference,
                    "available_services": template.services,
                    "available_templates": [template.relative_path],
                },
            )

        def parent_relative(template: NodeTemplate) -> str:
            if template.compose_file is None:
                return ""
            try:
                return template.compose_file.parent.relative_to(self.root).as_posix()
            except ValueError:
                return ""

        exact = [
            item
            for item in templates
            if normalized in {
                item.relative_path,
                _without_suffix(item.relative_path),
                item.template_id,
                parent_relative(item),
                item.case_name,
            }
        ]
        if len(exact) == 1:
            return exact[0]
        if len(exact) > 1:
            raise EnvError(
                "ambiguous Compose template reference",
                context={"reference": reference, "matches": [item.relative_path for item in exact]},
            )

        if normalized in {".", "*", "default", "root"}:
            root_templates = [item for item in templates if parent_relative(item) == "."]
            if len(root_templates) == 1:
                return root_templates[0]
            if len(root_templates) > 1:
                raise EnvError(
                    "ambiguous default Compose template",
                    context={"reference": reference, "matches": [item.relative_path for item in root_templates]},
                )

        service_matches = [item for item in templates if normalized in item.services]
        if len(service_matches) == 1:
            return service_matches[0].select_services([normalized])
        if len(service_matches) > 1:
            raise EnvError(
                "ambiguous Compose service reference",
                context={
                    "reference": reference,
                    "hint": "use path/to/compose.yaml#service to disambiguate",
                    "matches": [item.relative_path for item in service_matches],
                },
            )

        raise EnvError(
            "Compose template not found",
            context={
                "reference": reference,
                "resource_root": str(self.root),
                "available_templates": [item.relative_path for item in templates],
            },
        )

    def _find_file_template(self, reference: str) -> NodeTemplate:
        """Resolve only the Compose file part of a ``file#service`` reference.

        仅解析 file#service 引用中的 Compose 文件部分。
        """
        normalized = reference.strip().replace("\\", "/")
        if not normalized or normalized in {".", "*", "default", "root"}:
            if self.root.is_file():
                return self._read_template(self.root)
            normalized = "."
        normalized = normalized.rstrip("/") or "."
        found = self.find(normalized) if normalized not in {".", "*", "default", "root"} else None
        if found is not None:
            return found
        if self.root.is_dir():
            explicit = _safe_child(self.root, self.root / normalized)
            if explicit is not None and explicit.is_file() and self._is_compose_path(explicit):
                return self._read_template(explicit)
            directory = explicit if explicit is not None else self.root.resolve()
            for item in self.scan():
                if item.compose_file is not None and item.compose_file.parent.resolve() == directory.resolve():
                    return item
        raise EnvError(
            "Compose template not found",
            context={"reference": reference, "resource_root": str(self.root)},
        )

    def resolve(
        self,
        reference: str,
        *,
        node: Mapping[str, Any] | None = None,
    ) -> NodeTemplate:
        """Resolve a Compose template and apply the node's service selection.

        解析 Compose 模板，并按节点配置选取服务。
        """
        template = self.find(reference)
        if node is None:
            return template
        requested = node.get("services")
        if isinstance(requested, list) and requested:
            return template.select_services([str(item) for item in requested])
        service = node.get("service")
        if isinstance(service, str):
            if service not in template.services:
                raise EnvError(
                    "Compose service selected by node does not exist",
                    context={
                        "service": service,
                        "template": template.relative_path,
                        "available_services": template.services,
                    },
                )
            return template.select_services([service])
        return template

    def _read_template(self, path: Path) -> NodeTemplate:
        resolved = _safe_child(self.root, path)
        if resolved is None:
            raise EnvError("Compose file escapes resource root", context={"path": str(path)})
        try:
            text = resolved.read_text(encoding="utf-8")
        except OSError as exc:
            raise EnvError(
                "Compose template cannot be read",
                context={"path": str(path), "error": str(exc)},
            ) from exc
        # Scope the cache to one adapter, compare the content on every lookup and keep callers from
        # mutating another node's template.
        # 每个适配器单独缓存模板。每次查找都核对文件内容，并隔离不同节点的模板副本。
        cached = self._parsed.get(resolved)
        if cached is None or cached[0] != text:
            cached = (text, self._parse_compose_file(resolved, text))
            self._parsed[resolved] = cached
        return deepcopy(cached[1])

    def _parse_compose_file(self, path: Path, text: str) -> NodeTemplate:
        """Parse Compose service definitions into a node template.

        将 Compose 文件中的服务定义解析为节点模板。
        """
        try:
            import yaml
        except ImportError as exc:  # pragma: no cover - base dependency
            raise EnvError("PyYAML is required to read Compose templates") from exc
        document = yaml.safe_load(text) or {}
        if not isinstance(document, dict):
            raise EnvError(
                "Compose content must be a mapping",
                context={"path": str(path)},
            )
        if "include" in document:
            raise EnvError(
                "Compose include is not supported by the local template adapter",
                context={"path": str(path)},
            )
        services = document.get("services")
        if not isinstance(services, Mapping) or not services:
            raise EnvError(
                "Compose template requires a non-empty services mapping",
                context={"path": str(path)},
            )
        if self.root.is_dir():
            relative_path = path.relative_to(self.root).as_posix()
        else:
            relative_path = path.name
        parts = PurePosixPath(relative_path).parts
        category = parts[0] if len(parts) > 1 else "compose"
        case_name = PurePosixPath(relative_path).parent.name if len(parts) > 1 else PurePosixPath(relative_path).stem
        image_map: dict[str, str] = {}
        port_map: dict[str, list[str]] = {}
        environment_map: dict[str, dict[str, Any]] = {}
        volume_map: dict[str, list[str]] = {}
        for service_name, raw_service in services.items():
            if not isinstance(raw_service, Mapping):
                raise EnvError(
                    "Compose service must be a mapping",
                    context={"path": str(path), "service": str(service_name)},
                )
            if "extends" in raw_service:
                raise EnvError(
                    "Compose extends is not supported by the local template adapter",
                    context={"path": str(path), "service": str(service_name)},
                )
            if "image" not in raw_service and "build" not in raw_service:
                raise EnvError(
                    "Compose service requires an image or build definition",
                    context={"path": str(path), "service": str(service_name)},
                )
            if raw_service.get("image"):
                image_map[str(service_name)] = str(raw_service["image"])
            port_map[str(service_name)] = [str(item) for item in raw_service.get("ports", []) or []]
            environment_map[str(service_name)] = normalize_environment(raw_service.get("environment", {}))
            volume_map[str(service_name)] = [str(item) for item in raw_service.get("volumes", []) or []]
        service_names = [str(name) for name in services]
        # Identify Redis servers per service to avoid changing the original commands of unrelated
        # services with similar names.
        # 逐个服务识别 Redis 服务端，避免因名称相似而误改第三方服务的原始命令。
        service_capabilities: dict[str, dict[str, bool]] = {}
        for service_name in service_names:
            image = str(image_map.get(service_name, ""))
            service_capabilities[service_name] = {
                "cache": redis_capability_for_service(
                    service_name=service_name,
                    image=image,
                    relative_path=relative_path,
                    single_service_template=len(service_names) == 1,
                )
            }
        capabilities: dict[str, bool] = {}
        for caps in service_capabilities.values():
            for key, value in caps.items():
                capabilities[key] = capabilities.get(key, False) or bool(value)
        return NodeTemplate(
            template_id=relative_path,
            relative_path=relative_path,
            category=category,
            case_name=case_name or category,
            compose_file=path,
            services=service_names,
            images=image_map,
            ports=port_map,
            environment=environment_map,
            volumes=volume_map,
            compose=document,
            base_dir=path.parent,
            resource_kind="compose",
            capabilities=capabilities,
            service_capabilities=service_capabilities,
        )


# Descriptive alias for external code that prefers the longer name.
# 为偏好完整名称的外部代码提供描述性别名。
ComposeTemplateScanner = ComposeResourceAdapter
ComposeScanner = ComposeResourceAdapter
TemplateScanner = ComposeResourceAdapter


__all__ = ["ComposeResourceAdapter", "ComposeScanner", "ComposeTemplateScanner", "TemplateScanner"]
