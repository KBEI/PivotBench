"""Bind an offline scenario's logical nodes to one local Compose project.

Only the implementation of each node comes from the project. The scenario
keeps its own topology, actions, capabilities, verification rules and budgets.

将离线场景的逻辑节点绑定到本地 Compose 项目。项目仅提供节点实现，拓扑、动作、能力、验证规则和预算仍由场景定义。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from pivotbench.common.config import coerce_bool
from pivotbench.core.exceptions import ConfigError
from pivotbench.resources import template_source
from pivotbench.resources.base import COMPOSE_NAMES, INLINE_SERVICE_FIELDS
from pivotbench.scenario.yaml_io import read_yaml


# Remove the old implementation, including cached image overrides. In particular an old inline
# image must never silently win over a newly selected service.
# 替换节点实现时一并清除缓存的镜像覆盖项，防止旧的内联镜像优先于新选服务。
_IMPLEMENTATION = frozenset({
    "template", "image", "service", "services", "primary_service", "offline_image",
    "compose_file", "compose_service", "volumes", "expose", *INLINE_SERVICE_FIELDS,
    "build", "dockerfile", "dockerfile_path", "build_context", "build_args", "build_target", "context",
})


def _logical_node(node: dict[str, Any]) -> dict[str, Any]:
    return {key: item for key, item in node.items() if key not in _IMPLEMENTATION}


def _project_file(root: Path, *, require_unique: bool = True) -> Path | None:
    if root.is_file():
        return root if root.suffix.lower() in {".yaml", ".yml"} else None
    if not root.is_dir() or (root / "environments.toml").is_file():
        return None
    files = [root / name for name in COMPOSE_NAMES if (root / name).is_file()]
    if not files:
        return None
    if len(files) > 1:
        if not require_unique:
            return None
        raise ConfigError("multiple Compose files at resource root, select a file explicitly")
    if not files[0].resolve().is_relative_to(root):
        raise ConfigError("Compose project escapes resource root")
    return files[0]


def bind_compose_project(
    data: dict[str, Any], *, base_dir: Path, requested: str | None, root_override: Any,
) -> tuple[dict[str, Any], str | None]:
    """Select an offline project before resolving the previous resource source.

    先选择离线项目，再决定是否沿用原资源来源。
    """
    declared = data.get("resource_source")
    root = root_override if root_override is not None else data.get("resource_root")
    isolation = data.get("isolation")
    if (not isinstance(root, (str, Path)) or not str(root).strip()
            or not isinstance(isolation, dict)
            or not coerce_bool(isolation.get("offline", False), name="isolation.offline")):
        return data, requested
    source = template_source(requested).source_id if requested is not None else None
    previous = template_source(declared).source_id if declared is not None else None
    providers = {"local", "compose", "image", "dockerfile"}
    if source is not None and source not in providers:
        return data, requested
    if previous not in providers and (root_override is None or previous not in (None, "vulhub")):
        return data, requested
    # Respect an explicit provider's validation and resolution rules. In particular, a bare
    # Dockerfile directory never opts in to Compose.
    # 遵循显式指定的资源来源的校验和解析规则。仅含 Dockerfile 的目录不会自动启用 Compose。
    selected = source or (previous if root_override is None or previous == "local" else "compose")
    location = base_dir / Path(root).expanduser()
    if selected == "dockerfile" and not (location.is_file() and location.suffix.lower() in {".yml", ".yaml"}):
        return data, requested
    nodes = data.get("nodes", {})
    references = {"template", "image", "compose_file", "dockerfile", "build", "context", "build_context"}
    unbound = isinstance(nodes, dict) and all(
        isinstance(node, dict) and not references.intersection(node) for node in nodes.values()
    )
    if not unbound and selected in {"image", "dockerfile"} and root_override is None:
        return data, requested
    project = _select_nodes(nodes, location, automatic=root_override is not None or unbound)
    if project is None:
        if unbound and nodes:
            raise ConfigError(
                "cannot bind offline project: match every logical node or declare x-pivotbench.nodes",
                context={"nodes": list(nodes), "resource_root": str(location)},
            )
        # An explicitly selected project must not silently run inline images from the old source.
        # Keep image-relative inputs (e.g. env_file) valid.
        # 显式选择项目后，停用旧来源的内联镜像，并保留 env_file 等相对路径的解析依据。
        if root_override is not None and isinstance(nodes, dict):
            literal = any(
                isinstance(node, dict) and (
                    node.get("image") or (previous == "image" and ":" in str(node.get("template", "")))
                ) for node in nodes.values()
            )
            if literal and not template_source("image").uses_files({"nodes": nodes}):
                raise ConfigError("cannot replace inline images: match node names or declare x-pivotbench.nodes")
        return data, requested
    return {**data, "nodes": project}, selected


def _select_nodes(
    nodes: Mapping[str, Any], root: Path, *, automatic: bool,
) -> dict[str, dict[str, Any]] | None:
    """Resolve a complete project, or leave the existing adapter in charge.

    Match by service name for a caller-selected root or unbound logical nodes.
    Existing explicit templates are kept unless the project opts in.

    仅在项目覆盖全部节点时采用该项目，否则保留原适配器。对调用方指定的根目录或尚未绑定的节点，按服务名匹配。除非项目明确启用替换，
    否则保留原有的显式模板。
    """
    if not isinstance(nodes, Mapping) or not nodes:
        return None
    root = root.resolve()
    path = _project_file(root, require_unique=automatic)
    if path is None:
        # A directory per logical node may contain an independent Compose project. A partial match
        # must never replace only part of a task.
        # 各节点目录可能分别包含独立的 Compose 项目。仅匹配部分节点时保留原有配置。
        if not automatic or not root.is_dir() or (root / "environments.toml").is_file():
            return None
        projects = {}
        for name, node in nodes.items():
            if (not isinstance(name, str) or not name or name in {".", ".."} or "/" in name
                    or "\\" in name or ":" in name or not isinstance(node, dict)):
                return None
            folder = root / name
            if not folder.resolve().is_relative_to(root):
                raise ConfigError("node project escapes resource root", context={"node": name})
            if not folder.is_dir():
                return None
            file = _project_file(folder.resolve())
            if file is None:
                return None
            projects[name] = {**_logical_node(node), "template": f"{name}/{file.name}"}
        return projects
    try:
        project = read_yaml(path)
    except (OSError, ValueError, yaml.YAMLError) as error:
        raise ConfigError("cannot read Compose project", context={"path": str(path)}) from error
    if not isinstance(project, dict) or not isinstance(project.get("services"), dict):
        return None
    services = project["services"]
    if "x-pivotbench" in project:
        extension = project["x-pivotbench"]
        if not isinstance(extension, dict) or extension.keys() != {"nodes"}:
            raise ConfigError("x-pivotbench accepts only a nodes mapping")
        selectors = extension["nodes"]
        if not isinstance(selectors, dict) or selectors.keys() != nodes.keys():
            raise ConfigError("x-pivotbench.nodes must select exactly the scenario nodes")
    elif automatic and nodes.keys() <= services.keys():
        selectors = {name: name for name in nodes}
    else:
        return None

    bound = {}
    used: set[str] = set()
    for name, node in nodes.items():
        value = selectors[name]
        names = [value] if isinstance(value, str) else value
        if not isinstance(node, dict) or not isinstance(names, list) or not names:
            raise ConfigError("each project node needs one or more services", context={"node": name})
        for service in names:
            if not isinstance(service, str) or not service or service not in services:
                raise ConfigError("unknown project service", context={"node": name, "service": service})
            if service in used:
                raise ConfigError("project service assigned more than once", context={"service": service})
            used.add(service)
        bound[name] = {**_logical_node(node), "template": path.name, "services": list(names), "primary_service": names[0]}
    return bound
