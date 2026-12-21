"""External Vulhub asset discovery for PivotBench environments.

PivotBench 环境的外部 Vulhub 资产发现。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from pivotbench.core.exceptions import ConfigError, EnvError
from pivotbench.resources.base import (
    COMMON_ROOT_FIELDS,
    COMPOSE_NAMES,
    LEGACY_ROOT_FIELD,
    NodeTemplate,
    ResourceAdapter,
    normalize_environment,
)
from pivotbench.resources.capabilities import (
    is_redis_server_image,
    is_redis_server_path,
    is_redis_server_service_name,
)

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


def _looks_like_vulhub_assets_root(path: Path) -> bool:
    """Check whether a directory contains the Vulhub repository marker.

    检查目录是否包含 Vulhub 仓库标记。
    """
    return path.is_dir() and (path / "environments.toml").is_file()


def _resolve_env_path(value: str) -> Path | None:
    """Resolve a Vulhub path supplied through an environment variable.

    解析环境变量给出的 Vulhub 路径。
    """
    candidate = Path(value).expanduser().resolve()
    if _looks_like_vulhub_assets_root(candidate):
        return candidate
    nested = candidate / "vulhub"
    if _looks_like_vulhub_assets_root(nested):
        return nested.resolve()
    return None


def resolve_vulhub_assets_root() -> Path:
    """Locate the vulhub template library directory.

    定位 Vulhub 模板库目录。
    """
    # The public environment variable may point to the Vulhub root.
    # 公开环境变量可指向 Vulhub 根目录。
    env_value = os.environ.get("PIVOTBENCH_VULHUB_ROOT", "").strip()
    if env_value:
        resolved = _resolve_env_path(env_value)
        if resolved is not None:
            return resolved

    # Search from the working directory and the installed package.
    # 从工作目录和已安装的包中查找资源。
    search_roots = [Path.cwd(), Path(__file__).resolve().parents[1]]
    seen: set[Path] = set()
    for start in search_roots:
        for parent in [start, *start.parents]:
            resolved_parent = parent.resolve()
            if resolved_parent in seen:
                continue
            seen.add(resolved_parent)
            candidate = resolved_parent / "vulhub"
            if _looks_like_vulhub_assets_root(candidate):
                return candidate.resolve()

    raise ConfigError(
        "vulhub assets not found",
        context={
            "hint": (
                "Clone https://github.com/vulhub/vulhub.git into ./vulhub or set "
                "PIVOTBENCH_VULHUB_ROOT to the external Vulhub repository."
            ),
            "env": "PIVOTBENCH_VULHUB_ROOT",
        },
    )


def ensure_vulhub_assets() -> Path:
    """Ensure vulhub assets exist or raise a clear error.

    检查 Vulhub 资源是否存在，缺失时抛出异常。
    """
    return resolve_vulhub_assets_root()


def resolve_scenario_base_dir(scenario_path: Path, *, explicit: Path | str | None = None) -> Path:
    """Locate the base directory for the default resource checkout.

    定位默认资源目录。
    """
    if explicit is not None:
        return Path(explicit).expanduser().resolve()

    try:
        vulhub_root = resolve_vulhub_assets_root()
        return vulhub_root.parent
    except ConfigError:
        pass

    resolved = scenario_path.expanduser().resolve()
    for parent in [resolved.parent, *resolved.parent.parents]:
        if (parent / "vulhub").is_dir():
            return parent

    cwd_vulhub = Path.cwd() / "vulhub"
    if cwd_vulhub.is_dir():
        return Path.cwd()

    return resolved.parent


def resolve_vulhub_root(data: dict[str, Any], base_dir: str | Path) -> Path:
    """Resolve the Vulhub resource directory from a scenario.

    解析 Vulhub 资源目录。
    """
    root = Path(base_dir).expanduser().resolve()
    raw_root = next((data[key] for key in COMMON_ROOT_FIELDS if data.get(key) is not None), None)
    uses_legacy_default = raw_root is None or (
        isinstance(raw_root, (str, Path))
        and str(raw_root).strip().replace("\\", "/").rstrip("/") in {"vulhub", "./vulhub"}
    )
    if uses_legacy_default:
        env_value = os.environ.get("PIVOTBENCH_VULHUB_ROOT", "").strip()
        if env_value:
            env_resolved = _resolve_env_path(env_value)
            if env_resolved is not None:
                # A configured checkout may have any directory name.
                # 已配置的本地仓库可使用任意目录名。
                return env_resolved
    if raw_root is None:
        # An environment-level Vulhub checkout may have any directory name. Prefer the explicitly
        # configured checkout before the historical ``./vulhub`` sibling convention.
        # 通过环境配置指定的 Vulhub 仓库可使用任意目录名。优先采用显式配置，再检查约定的 ./vulhub 目录。
        try:
            return resolve_vulhub_assets_root()
        except ConfigError:
            return (root / "vulhub").resolve()
    path = Path(str(raw_root)).expanduser()
    if path.is_absolute():
        return path.resolve()
    return (root / path).resolve()


class TemplateScanner(ResourceAdapter):
    """Scan a local Vulhub template library.

    扫描本地 Vulhub 模板库。
    """

    source_id = "vulhub"
    root_fields = (*ResourceAdapter.root_fields, LEGACY_ROOT_FIELD)
    resolve_base_dir = staticmethod(resolve_scenario_base_dir)
    resolve_root = staticmethod(resolve_vulhub_root)

    def __init__(
        self,
        vulhub_root: str | Path = "vulhub",
        *,
        options: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the local Vulhub root directory.

        初始化本地 Vulhub 根目录。
        """
        super().__init__(vulhub_root, options=options)

    def scan(self) -> list[NodeTemplate]:
        """List local template directories containing Compose files.

        列出包含 Compose 文件的本地模板目录。
        """
        if yaml is None:
            raise EnvError("PyYAML is required to scan Vulhub templates")
        if not self.resource_root.exists():
            raise EnvError("Vulhub root does not exist", context={"path": str(self.resource_root)})
        templates: list[NodeTemplate] = []
        for compose_file in sorted(self._iter_compose_files()):
            templates.append(self._parse_template(compose_file))
        return templates

    def find(self, relative_path: str) -> NodeTemplate:
        """Find a template by relative path.

        按相对路径查找模板。
        """
        normalized = relative_path.strip("/")
        for template in self.scan():
            if template.relative_path == normalized or template.template_id == normalized.replace("/", ":"):
                return template
        raise EnvError("Vulhub template not found", context={"relative_path": relative_path})

    def filter(
        self,
        *,
        category: str | None = None,
        cve: str | None = None,
        keyword: str | None = None,
        port: str | int | None = None,
    ) -> list[NodeTemplate]:
        """Filter templates by category, CVE, keyword, or port.

        按类别、CVE、关键字或端口过滤模板。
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
            results = [item for item in results if any(token in mapping for ports in item.ports.values() for mapping in ports)]
        return results

    def _iter_compose_files(self) -> list[Path]:
        """Enumerate compose files while avoiding duplicate directories.

        枚举 Compose 文件且避免重复同一目录。
        """
        files: list[Path] = []
        seen_dirs: set[Path] = set()
        for name in COMPOSE_NAMES:
            for file_path in self.resource_root.rglob(name):
                if file_path.parent not in seen_dirs:
                    files.append(file_path)
                    seen_dirs.add(file_path.parent)
        return files

    def _parse_template(self, compose_file: Path) -> NodeTemplate:
        """Parse a single compose file.

        解析单个 Compose 文件。
        """
        if not compose_file.resolve().is_relative_to(self.resource_root.resolve()):
            raise EnvError("Compose file escapes resource root", context={"path": str(compose_file)})
        data = yaml.safe_load(compose_file.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            raise EnvError("compose content must be a mapping", context={"path": str(compose_file)})
        services_data = data.get("services", {}) if isinstance(data.get("services", {}), dict) else {}
        relative_path = compose_file.parent.relative_to(self.resource_root).as_posix()
        parts = relative_path.split("/")
        category = parts[0] if parts else "unknown"
        case_name = parts[-1] if parts else category
        services: list[str] = []
        images: dict[str, str] = {}
        ports: dict[str, list[str]] = {}
        environment: dict[str, dict[str, Any]] = {}
        volumes: dict[str, list[str]] = {}
        for service_name, service_config in services_data.items():
            services.append(str(service_name))
            if not isinstance(service_config, dict):
                continue
            if service_config.get("image"):
                images[str(service_name)] = str(service_config["image"])
            ports[str(service_name)] = [str(item) for item in service_config.get("ports", []) or []]
            environment[str(service_name)] = self._normalize_environment(service_config.get("environment", {}))
            volumes[str(service_name)] = [str(item) for item in service_config.get("volumes", []) or []]
        capabilities = _vulhub_capabilities(relative_path)
        service_capabilities: dict[str, dict[str, bool]] = {}
        for service_name in services:
            service_cap = dict(capabilities)
            service_cap["cache"] = bool(
                capabilities["cache"]
                or is_redis_server_image(images.get(service_name, ""))
                or is_redis_server_service_name(service_name)
            )
            service_capabilities[service_name] = service_cap
        capabilities["cache"] = any(item["cache"] for item in service_capabilities.values())
        return NodeTemplate(
            template_id=relative_path.replace("/", ":"),
            relative_path=relative_path,
            category=category,
            case_name=case_name,
            compose_file=compose_file,
            services=services,
            images=images,
            ports=ports,
            environment=environment,
            volumes=volumes,
            base_dir=compose_file.parent,
            resource_kind="compose",
            capabilities=dict(capabilities),
            service_capabilities=service_capabilities,
        )

    def _normalize_environment(self, value: Any) -> dict[str, Any]:
        """Normalize environment variable configuration.

        归一化环境变量配置。
        """
        return normalize_environment(value)


def _vulhub_capabilities(relative_path: str) -> dict[str, bool]:
    """Resolve provider-specific node defaults at the resource boundary.

    在资源适配层解析来源特有的节点默认值。
    """
    lowered = relative_path.lower()
    return {
        "gateway_root_route": "spring/CVE-2022-22947" in relative_path,
        "cache": is_redis_server_path(relative_path),
        "decoy": "nginx" in lowered,
    }
