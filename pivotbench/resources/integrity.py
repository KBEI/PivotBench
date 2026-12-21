"""Portable fingerprints of resolved Docker inputs. Only explicit image pinning uses Docker.

为解析后的 Docker 输入生成可移植的摘要。只有显式固定镜像时才调用 Docker。
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from pivotbench.common.config import coerce_bool
from pivotbench.core.exceptions import ConfigError, EnvError
from pivotbench.resources.base import NodeTemplate


def choose_offline_image(
    service: Mapping[str, Any], service_name: str, *, override: Any = None, single: bool = True,
) -> str:
    """Resolve a prebuilt image exactly as it will be used in offline Compose.

    按离线 Compose 实际使用的规则确定预构建镜像。
    """
    if isinstance(override, Mapping):
        override = override.get(service_name)
    elif override is not None and not single:
        raise ConfigError("offline_image must map service names to images for a multi-service node")
    image = service.get("image") if override is None else override
    if not isinstance(image, str) or not re.fullmatch(r"[^\s$-][^\s$]*", image.strip()):
        raise ConfigError(
            "offline isolation requires a prebuilt local image or node.offline_image",
            context={"service": service_name},
        )
    return image.strip()


class _ResourceFiles:
    """Hash referenced paths once per scenario. Never follow a build tree outside the resource
    root.

    每个场景对引用的路径只计算一次摘要，并将构建目录的遍历范围限制在资源根目录内。
    """

    def __init__(self, root: Path):
        self.root = root.resolve()
        if self.root.is_file():
            self.root = self.root.parent
        self.files: dict[str, str] = {}
        self.directories: set[Path] = set()

    def _checked(self, path: Path) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self.root):
            raise ConfigError("frozen resource outside resource root", context={"path": str(path)})
        return resolved

    def add_file(self, path: Path, *, required: bool = True) -> str:
        path = self._checked(path)
        name = path.relative_to(self.root).as_posix()
        if name not in self.files:
            if not required and not path.exists():
                return name
            if not path.is_file():
                raise ConfigError("missing or non-regular frozen resource file", context={"path": name})
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            self.files[name] = digest.hexdigest()
        return name

    def _add_tree(self, directory: Path) -> None:
        directory = self._checked(directory)
        if directory in self.directories:
            return
        self.directories.add(directory)
        self.files[directory.relative_to(self.root).as_posix() + "/"] = ""
        for child in directory.iterdir():
            if child.is_symlink() or getattr(child, "is_junction", lambda: False)():
                raise ConfigError("links in frozen build contexts are unsupported", context={"path": str(child)})
            if child.is_dir():
                self._add_tree(child)
            else:
                self.add_file(child)

    def add_service(self, service: Mapping[str, Any], base: Path) -> dict[str, Any]:
        """Collect external files and return the service with portable build paths.

        收集外部文件，并返回使用可移植构建路径的服务定义。
        """
        normalized = dict(service)
        env = service.get("env_file") or []
        for item in env if isinstance(env, list) else [env]:
            options = item if isinstance(item, Mapping) else {"path": item}
            self.add_file(base / options["path"], required=options.get("required", True))
        build = service.get("build")
        if build is None:
            return normalized
        options = build if isinstance(build, Mapping) else {"context": build}
        if options.get("additional_contexts"):
            raise ConfigError("freezing additional build contexts is unsupported")
        context = self._checked(base / options.get("context", "."))
        normalized["build"] = {**options, "context": context.relative_to(self.root).as_posix()}
        if "dockerfile_inline" not in options:
            normalized["build"]["dockerfile"] = self.add_file(context / options.get("dockerfile", "Dockerfile"))
        self._add_tree(context)
        return normalized


def _fingerprint(
    scenario: Any, *, templates: Mapping[str, NodeTemplate] | None = None, pin_images: bool,
) -> tuple[str, set[str]]:
    """Return the digest of resource files and node settings together with the referenced images.

    返回资源文件和节点配置的摘要，以及涉及的镜像集合。
    """
    files = _ResourceFiles(scenario.resource_root)
    resources = scenario.resources
    images: set[str] = set()
    nodes = {}
    offline = coerce_bool(scenario.isolation.get("offline", False), name="isolation.offline")
    for name, node in scenario.nodes.items():
        try:
            template = templates[name] if templates is not None else resources.resolve_node(node)
            path = files.add_file(template.compose_file) if template.compose_file else None
            services = template.load_compose().get("services")
            if not isinstance(services, Mapping) or not services:
                raise ConfigError("cannot freeze a resource without services")
            selected = []
            for key, service in services.items():
                if not isinstance(service, Mapping):
                    raise ConfigError("invalid frozen service", context={"service": key})
                normalized = files.add_service(service, template.work_dir)
                if pin_images:
                    normalized["image"] = choose_offline_image(
                        service, key, override=node.get("offline_image") if offline else None,
                        single=len(services) == 1,
                    )
                    images.add(normalized["image"])
                selected.append((key, normalized))
            nodes[name] = (template.resource_kind, path, selected)
        except (EnvError, OSError, KeyError, TypeError, ValueError, yaml.YAMLError) as exc:
            raise ConfigError("cannot resolve frozen resource", context={"node": name, "error": str(exc)}) from exc
    if pin_images and scenario.attacker.get("enabled", True) is not False:
        images.add(choose_offline_image(
            {"image": scenario.attacker.get("image", "kalilinux/kali-rolling")}, "attacker",
        ))
    canonical = json.dumps({"files": files.files, "nodes": nodes}, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest(), images


def _local_image_ids(images: set[str]) -> dict[str, str]:
    refs = sorted(images)
    if not refs:
        raise ConfigError("no local images to pin")
    try:
        result = subprocess.run(
            ["docker", "image", "inspect", "--format", "{{.Id}}", "--", *refs],
            capture_output=True, text=True, check=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ConfigError("cannot inspect required local Docker images", context={"images": refs}) from exc
    ids = result.stdout.splitlines()
    if len(ids) != len(refs) or not all(re.fullmatch(r"sha256:[0-9a-f]{64}", item) for item in ids):
        raise ConfigError("invalid local image IDs returned by Docker")
    return dict(zip(refs, ids))


def capture_frozen_resources(scenario: Any, *, pin_local_images: bool = False) -> dict[str, Any]:
    """Record a fingerprint of the files and optionally bind mutable tags to local Docker image
    IDs.

    记录文件内容摘要，可选择将可变标签绑定到本地 Docker 镜像 ID。
    """
    digest, images = _fingerprint(scenario, pin_images=pin_local_images)
    snapshot: dict[str, Any] = {"sha256": digest}
    if pin_local_images:
        snapshot["image_ids"] = _local_image_ids(images)
        if "image_ids" in scenario.frozen_resources and snapshot["image_ids"] != scenario.frozen_resources["image_ids"]:
            raise ConfigError("frozen local image ID mismatch")
    return snapshot


def verify_frozen_files(scenario: Any, templates: Mapping[str, NodeTemplate] | None = None) -> None:
    """Check both symbolic loads and resolved templates without contacting Docker.

    在模拟加载和模板解析时核对冻结文件，无需连接 Docker。
    """
    snapshot = scenario.frozen_resources
    if not snapshot:
        return
    digest, images = _fingerprint(scenario, templates=templates, pin_images="image_ids" in snapshot)
    if snapshot.get("sha256") != digest:
        raise ConfigError("frozen resource content digest mismatch")
    if "image_ids" in snapshot:
        pins = snapshot["image_ids"]
        if not isinstance(pins, dict) or set(pins) != images or not all(
            isinstance(item, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", item) for item in pins.values()
        ):
            raise ConfigError("frozen local image references mismatch")


def verify_frozen_images(snapshot: Mapping[str, Any], services: Mapping[str, Any]) -> None:
    """Check the final service images just before startup, never pulling or building.

    启动前核对服务最终使用的镜像，无需拉取或构建。
    """
    if "image_ids" not in snapshot:
        return
    images = {choose_offline_image(service, key) for key, service in services.items()}
    pins = snapshot["image_ids"]
    if not isinstance(pins, dict) or set(pins) != images or _local_image_ids(images) != pins:
        raise ConfigError("frozen local image ID mismatch")
