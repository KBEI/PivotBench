"""Adapter for local Dockerfile resources.

Each Dockerfile becomes a one-service Compose template whose ``build`` block
points at the local context.  The enterprise topology builder still supplies
networks, hostnames, environment overlays and exposure, so Dockerfile based
targets share every evaluation mechanism with Vulhub and Compose templates.

本地 Dockerfile 适配器。每个 Dockerfile 对应一个单服务 Compose 模板，
build 字段指向本地构建上下文。拓扑构建器统一处理网络、主机名、环境变量覆盖和服务公开范围。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import replace
from functools import cached_property
from pathlib import Path, PurePosixPath
from typing import Any

from pivotbench.core.exceptions import EnvError
from pivotbench.resources.base import LEGACY_ROOT_FIELD, FileBackedResourceAdapter, NodeTemplate, inline_service_options
from pivotbench.resources.compose import ComposeResourceAdapter, _safe_child, _without_suffix


_DOCKERFILE_NAMES = ("Dockerfile", "Containerfile")


def _service_token(value: str) -> str:
    token = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value)).strip("._-").lower()
    return token or "app"


def _looks_like_dockerfile(path: Path) -> bool:
    name = path.name
    lowered = name.lower()
    return (
        name in _DOCKERFILE_NAMES
        or name.startswith("Dockerfile.")
        or name.startswith("Containerfile.")
        or lowered.endswith(".dockerfile")
    )


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _join_build_reference(context: Any, dockerfile: Any) -> str | None:
    """Combine Compose build context/dockerfile fields into one template reference.

    将 Compose 的构建上下文和 Dockerfile 字段合并为一个模板引用。
    """
    context_text = _text(context)
    dockerfile_text = _text(dockerfile)
    if dockerfile_text:
        dockerfile_path = Path(dockerfile_text)
        if dockerfile_path.is_absolute():
            return dockerfile_text
        if context_text and context_text not in {".", "./"}:
            return str(Path(context_text) / dockerfile_path)
        return dockerfile_text
    return context_text


def _node_build_reference(node_config: Mapping[str, Any]) -> str | None:
    """Derive a resolvable reference from node-level build forms.

    从节点级构建配置生成可解析的模板引用。
    """
    build = node_config.get("build")
    if isinstance(build, str) and build.strip():
        return build.strip()
    if isinstance(build, Mapping):
        reference = _join_build_reference(build.get("context"), build.get("dockerfile"))
        return reference or "."
    context = node_config.get("build_context") or node_config.get("context")
    dockerfile = node_config.get("dockerfile")
    return _join_build_reference(context, dockerfile)


class DockerfileResourceAdapter(FileBackedResourceAdapter):
    """Discover Dockerfiles and expose their builds as node templates.

    查找 Dockerfile 并将构建配置转换为节点模板。
    """

    source_id = "dockerfile"
    aliases = (
        "docker-file",
        "docker_file",
        "dockerfile-build",
        "dockerfile_build",
    )
    root_fields = (
        "resource_root",
        "resources_root",
        "resource_dir",
        "resource_path",
        "source_root",
        "dockerfile_root",
        "context",
        "build_context",
        "dockerfile",
        "resource_file",
        LEGACY_ROOT_FIELD,
    )

    @classmethod
    def node_reference(cls, node_config: Mapping[str, Any]) -> str | None:
        """Use the node's template reference or derive one from its build settings.

        优先读取节点的模板引用，缺省时从构建配置推导。
        """
        template = _text(node_config.get("template"))
        if template:
            return template
        return _node_build_reference(node_config)

    def _iter_dockerfiles(self) -> list[Path]:
        if self.root.is_file():
            return [self.root]
        self.require_root()
        found: set[Path] = set()
        for path in self.root.rglob("*"):
            if not path.is_file() or not _looks_like_dockerfile(path):
                continue
            if set(path.relative_to(self.root).parts) & {".git", ".hg", ".svn", "node_modules", ".venv", "venv"}:
                continue
            found.add(path)
        return sorted(found, key=lambda item: item.as_posix().lower())

    @cached_property
    def _manifest(self) -> ComposeResourceAdapter | None:
        # Only an explicit Compose file opts in. Never discover sidecar commands when a user asks
        # for a plain Dockerfile or directory.
        # 只有显式指定 Compose 文件时才读取其中的命令。直接引用 Dockerfile 或目录时不引入附加服务的命令。
        if self.root.is_file() and self.root.suffix.lower() in {".yaml", ".yml"}:
            return ComposeResourceAdapter(self.root)
        return None

    def _recipe_template(self, template: NodeTemplate) -> NodeTemplate:
        """Bind logical names to build contexts and prebuilt images via Compose.

        通过 Compose 将逻辑名称绑定到构建上下文和预构建镜像。
        """
        root = self.root.parent
        for name, service in template.load_compose()["services"].items():
            build = service.get("build")
            options = {"context": build} if isinstance(build, str) else build
            if not isinstance(options, Mapping) or "dockerfile_inline" in options or options.get("additional_contexts"):
                raise EnvError("build binding requires a local Dockerfile", context={"service": name})
            context = _safe_child(root, root / str(options.get("context", ".")))
            if context is None or not context.is_dir():
                raise EnvError("expected a local Dockerfile build context inside the resource root",
                               context={"service": name})
            recipe = _safe_child(root, context / str(options.get("dockerfile", "Dockerfile")))
            if recipe is None or not recipe.is_file():
                raise EnvError("expected a local Dockerfile inside the resource root", context={"service": name})
        return replace(template, resource_kind="dockerfile")

    def scan(self) -> list[NodeTemplate]:
        """List node templates from Compose build definitions or local Dockerfiles.

        列出 Compose 构建配置或本地 Dockerfile 对应的节点模板。
        """
        if self._manifest is not None:
            return [self._recipe_template(t) for t in self._manifest.scan()]
        return [self._template_for_path(path) for path in self._iter_dockerfiles()]

    def find(self, reference: str) -> NodeTemplate:
        """Find a build template by reference, preserving the selected build target.

        按引用查找构建模板，保留指定的构建目标。
        """
        if self._manifest is not None:
            return self._recipe_template(self._manifest.find(reference))
        path, target = self._find_path_and_target(reference)
        return self._template_for_path(path, target_from_reference=target)

    def resolve(
        self,
        reference: str,
        *,
        node: Mapping[str, Any] | None = None,
    ) -> NodeTemplate:
        """Resolve a build template with node-specific build options.

        解析构建模板并应用节点级构建选项。
        """
        if self._manifest is not None:
            return self._recipe_template(self._manifest.resolve(reference, node=node))
        path, target = self._find_path_and_target(reference)
        return self._template_for_path(path, node=node, target_from_reference=target)

    def _find_path_and_target(self, reference: str) -> tuple[Path, str | None]:
        """Resolve a Dockerfile reference to a unique path and an optional build target.

        解析 Dockerfile 的路径和可选的构建目标，要求引用能唯一定位模板。
        """
        if not isinstance(reference, str) or not reference.strip():
            raise EnvError(
                "Dockerfile reference must be a non-empty string",
                context={"resource_source": type(self).source_id},
            )
        raw = reference.strip()
        target: str | None = None
        if "#" in raw:
            raw, _, target_text = raw.partition("#")
            raw = raw or "."
            target = target_text.strip() or None
        normalized = raw.replace("\\", "/")
        while normalized.startswith("./"):
            normalized = normalized[2:]
        normalized = normalized.rstrip("/") or "."

        if self.root.is_file():
            if normalized in {".", "*", "default", "root", self.root.name, self.root.stem}:
                return self.root.resolve(), target
            raise EnvError(
                "Dockerfile template not found",
                context={"reference": reference, "resource_root": str(self.root)},
            )

        self.require_root()
        if normalized in {".", "*", "default", "root"}:
            for name in _DOCKERFILE_NAMES:
                candidate = self.root / name
                if candidate.is_file():
                    return candidate.resolve(), target
            root_templates = [
                path
                for path in self._iter_dockerfiles()
                if path.parent.resolve() == self.root.resolve()
            ]
            if len(root_templates) == 1:
                return root_templates[0].resolve(), target
            raise EnvError(
                "Dockerfile template not found at resource root",
                context={"reference": reference, "resource_root": str(self.root)},
            )

        explicit = _safe_child(self.root, self.root / normalized)
        if explicit is not None and explicit.is_file():
            if not _looks_like_dockerfile(explicit):
                raise EnvError(
                    "explicit Dockerfile template is not a Dockerfile",
                    context={"reference": reference, "path": str(explicit)},
                )
            return explicit, target
        if explicit is not None and explicit.is_dir():
            for name in _DOCKERFILE_NAMES:
                candidate = explicit / name
                if candidate.is_file():
                    return candidate.resolve(), target
            candidates = sorted(found for found in explicit.iterdir() if found.is_file() and _looks_like_dockerfile(found))
            if len(candidates) == 1:
                return candidates[0].resolve(), target
            if len(candidates) > 1:
                raise EnvError(
                    "multiple Dockerfiles found in directory",
                    context={"reference": reference, "matches": [path.name for path in candidates]},
                )

        templates = self.scan()
        matches = [
            item
            for item in templates
            if normalized in {
                item.relative_path,
                _without_suffix(item.relative_path),
                item.template_id,
                item.case_name,
                item.category,
                PurePosixPath(item.relative_path).stem,
            }
        ]
        if len(matches) == 1:
            assert matches[0].compose is not None
            # Resolve the source path again from the inline build metadata.
            # 根据内联构建元数据重新解析源路径。
            service = next(iter(matches[0].compose.get("services", {}).values()))
            context = Path(str(service["build"]["context"]))
            dockerfile = str(service["build"].get("dockerfile", "Dockerfile"))
            path = Path(dockerfile)
            if not path.is_absolute():
                path = context / path
            return path.resolve(), target
        if len(matches) > 1:
            raise EnvError(
                "ambiguous Dockerfile template reference",
                context={"reference": reference, "matches": [item.relative_path for item in matches]},
            )

        raise EnvError(
            "Dockerfile template not found",
            context={
                "reference": reference,
                "resource_root": str(self.root),
                "available_templates": [item.relative_path for item in templates],
            },
        )

    def _template_for_path(
        self,
        path: Path,
        *,
        node: Mapping[str, Any] | None = None,
        target_from_reference: str | None = None,
    ) -> NodeTemplate:
        """Create a node template from the resolved local build configuration.

        根据已解析的本地构建配置生成节点模板。
        """
        path = path.expanduser().resolve()
        node = dict(node or {})
        if self.root.is_dir():
            relative_path = path.relative_to(self.root.resolve()).as_posix()
            root_dir = self.root.resolve()
        else:
            relative_path = path.name
            root_dir = self.root.parent.resolve()
        parent_relative = PurePosixPath(relative_path).parent.as_posix()
        category = parent_relative.split("/", 1)[0] if parent_relative != "." else "dockerfile"
        case_name = PurePosixPath(relative_path).parent.name if parent_relative != "." else PurePosixPath(relative_path).stem
        if parent_relative == ".":
            service_name = _service_token(PurePosixPath(path).stem if path.stem.lower() not in {"dockerfile", "containerfile"} else "app")
        else:
            service_name = _service_token(PurePosixPath(parent_relative).name)

        context_raw = node.get("build_context") or node.get("context")
        if isinstance(context_raw, str) and context_raw.strip():
            context_path = Path(context_raw).expanduser()
            context = context_path.resolve() if context_path.is_absolute() else (root_dir / context_path).resolve()
        else:
            context = path.parent.resolve()

        build_override = node.get("build") if isinstance(node.get("build"), Mapping) else {}
        if build_override.get("context") is not None:
            context_path = Path(str(build_override["context"])).expanduser()
            context = context_path.resolve() if context_path.is_absolute() else (root_dir / context_path).resolve()

        dockerfile_path = path
        dockerfile_override = build_override.get("dockerfile") or node.get("dockerfile_path")
        if not dockerfile_override and "template" in node and node.get("dockerfile"):
            dockerfile_override = node.get("dockerfile")
        if isinstance(dockerfile_override, str) and dockerfile_override.strip():
            override = Path(dockerfile_override).expanduser()
            if override.is_absolute():
                dockerfile_path = override.resolve()
            else:
                for base in (path.parent, context, root_dir):
                    candidate = (base / override).resolve()
                    if candidate.is_file():
                        dockerfile_path = candidate
                        break
                else:
                    dockerfile_path = (path.parent / override).resolve()

        if not context.exists() or not context.is_dir():
            raise EnvError(
                "Dockerfile build context does not exist or is not a directory",
                context={"context": str(context), "template": relative_path},
            )
        if not dockerfile_path.is_file():
            raise EnvError(
                "Dockerfile does not exist",
                context={"dockerfile": str(dockerfile_path), "template": relative_path},
            )

        try:
            dockerfile_field = dockerfile_path.relative_to(context).as_posix()
        except ValueError:
            dockerfile_field = str(dockerfile_path)

        build: dict[str, Any] = {
            "context": str(context),
            "dockerfile": dockerfile_field,
        }
        args = node.get("build_args")
        if args is None:
            args = build_override.get("args")
        if args:
            build["args"] = deepcopy(args)
        target = (
            target_from_reference
            or node.get("build_target")
            or node.get("target")
            or build_override.get("target")
        )
        if target:
            build["target"] = str(target)
        for key, value in build_override.items():
            if key in {"context", "dockerfile", "args", "target"}:
                continue
            build[key] = deepcopy(value)

        service = inline_service_options(node)
        service["build"] = build

        template_id = relative_path
        case = case_name
        if target:
            template_id = f"{relative_path}#{target}"
            case = str(target)
        document = {"services": {service_name: service}}
        return NodeTemplate(
            template_id=template_id,
            relative_path=relative_path,
            category=category,
            case_name=case,
            compose_file=None,
            services=[service_name],
            images={},
            ports={},
            environment={},
            volumes={service_name: [str(item) for item in service.get("volumes", [])]},
            compose=document,
            base_dir=context,
            resource_kind="dockerfile",
        )


DockerfileTemplateScanner = DockerfileResourceAdapter
DockerfileScanner = DockerfileResourceAdapter
TemplateScanner = DockerfileResourceAdapter


__all__ = [
    "DockerfileResourceAdapter",
    "DockerfileScanner",
    "DockerfileTemplateScanner",
    "TemplateScanner",
]
