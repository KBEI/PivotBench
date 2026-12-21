"""Detect the resource format of a local directory. Select the Vulhub, Compose or Dockerfile
adapter according to the layout, or use explicit image references from scenario nodes.

自动识别本地目录中不同类型的资源。根据目录结构选择 Vulhub、Compose 或 Dockerfile 适配器，
也支持场景节点中声明的 Docker 镜像。
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import cached_property
from typing import Any

from pivotbench.core.exceptions import EnvError
from pivotbench.resources.base import (
    LEGACY_ROOT_FIELD,
    FileBackedResourceAdapter,
    NodeTemplate,
)
from pivotbench.resources.compose import ComposeResourceAdapter
from pivotbench.resources.dockerfile import DockerfileResourceAdapter, _node_build_reference
from pivotbench.resources.image import DockerImageResourceAdapter
from pivotbench.resources.vulhub import TemplateScanner as VulhubTemplateScanner, _looks_like_vulhub_assets_root


class LocalResourceAdapter(FileBackedResourceAdapter):
    """Discover the resource kind from a local directory or file.

    根据本地目录或文件识别资源类型。
    """

    source_id = "local"
    aliases = ("auto", "directory", "filesystem", "docker")
    root_fields = (
        "resource_root",
        "resources_root",
        "resource_dir",
        "resource_path",
        "source_root",
        "root",
        LEGACY_ROOT_FIELD,
    )

    @classmethod
    def node_reference(cls, node_config: Mapping[str, Any]) -> str | None:
        """Extract a resource reference from the node's template, image, Compose file or build
        settings.

        从节点的模板、镜像、Compose 文件或构建配置中提取资源引用。
        """
        for key in ("template", "image", "compose_file"):
            value = node_config.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return _node_build_reference(node_config)

    def _is_vulhub_root(self) -> bool:
        return self.root.is_dir() and _looks_like_vulhub_assets_root(self.root)

    @cached_property
    def _compose_adapter(self) -> ComposeResourceAdapter:
        return ComposeResourceAdapter(self.root, options=self.options)

    def _dockerfile_adapter(self) -> DockerfileResourceAdapter:
        return DockerfileResourceAdapter(self.root, options=self.options)

    def _image_adapter(self) -> DockerImageResourceAdapter:
        return DockerImageResourceAdapter(self.root, options=self.options)

    def _vulhub_adapter(self) -> VulhubTemplateScanner:
        return VulhubTemplateScanner(self.root, options=self.options)

    def scan(self) -> list[NodeTemplate]:
        """List available templates for the resource types in a local file or directory.

        根据本地文件或目录的资源类型列出可用模板。
        """
        if not self.root.exists():
            raise EnvError(
                "resource root does not exist",
                context={"resource_source": type(self).source_id, "path": str(self.root)},
            )
        if self.root.is_file():
            if self.root.suffix.lower() in {".yml", ".yaml"}:
                return self._compose_adapter.scan()
            return self._dockerfile_adapter().scan()
        if self._is_vulhub_root():
            return self._vulhub_adapter().scan()

        templates: list[NodeTemplate] = []
        templates.extend(self._compose_adapter.scan())
        templates.extend(self._dockerfile_adapter().scan())
        templates.sort(key=lambda item: (item.relative_path.lower(), item.template_id))
        return templates

    def find(self, reference: str) -> NodeTemplate:
        """Find the referenced template using the appropriate local adapter.

        使用对应的本地适配器查找引用的模板。
        """
        return self._resolve(reference, node=None)

    def resolve(
        self,
        reference: str,
        *,
        node: Mapping[str, Any] | None = None,
    ) -> NodeTemplate:
        """Select a local adapter and resolve the template with the node settings.

        选择本地适配器并按节点配置解析模板。
        """
        return self._resolve(reference, node=node)

    def resolve_node(self, node_config: Mapping[str, Any]) -> NodeTemplate:
        """Extract the node's resource reference and resolve it through the appropriate local
        adapter.

        提取节点的资源引用并交由相应的本地适配器解析。
        """
        reference = type(self).node_reference(node_config)
        if reference is None:
            raise EnvError(
                "node requires a resource reference",
                context={
                    "resource_source": type(self).source_id,
                    "hint": "set node.template, node.image, or node.dockerfile",
                },
            )
        return self._resolve(reference, node=node_config)

    def _resolve(self, reference: str, *, node: Mapping[str, Any] | None) -> NodeTemplate:
        """Select an adapter for a local reference and its node configuration.

        根据本地资源引用和节点配置选择适配器。
        """
        if not self.root.exists():
            raise EnvError(
                "resource root does not exist",
                context={"resource_source": type(self).source_id, "path": str(self.root)},
            )
        node_map = dict(node or {})
        explicit_image = node_map.get("image")
        template = node_map.get("template")
        if isinstance(explicit_image, str) and explicit_image.strip():
            if not isinstance(template, str) or not template.strip() or template.strip() == explicit_image.strip():
                return self._image_adapter().resolve(explicit_image, node=node)

        if not (isinstance(template, str) and template.strip()):
            # A node may describe a Dockerfile through its build settings alone. Delegate that case
            # to the Dockerfile adapter.
            # 节点可只用构建字段描述 Dockerfile，无需指定模板名。此时由 Dockerfile 适配器解析。
            has_build_form = any(
                key in node_map for key in ("dockerfile", "build", "build_context", "context")
            )
            build_reference = _node_build_reference(node_map) if has_build_form else None
            if build_reference:
                return self._dockerfile_adapter().resolve(build_reference, node=node)

        if self.root.is_file():
            if self.root.suffix.lower() in {".yml", ".yaml"}:
                return self._compose_adapter.resolve(reference, node=node)
            return self._dockerfile_adapter().resolve(reference, node=node)
        if self._is_vulhub_root():
            return self._vulhub_adapter().resolve(reference, node=node)

        failures: list[str] = []
        try:
            return self._compose_adapter.resolve(reference, node=node)
        except EnvError as exc:
            failures.append(str(exc))
        try:
            return self._dockerfile_adapter().resolve(reference, node=node)
        except EnvError as exc:
            failures.append(str(exc))

        looks_like_image = (
            isinstance(explicit_image, str)
            or ":" in reference
            or "@" in reference
        )
        if looks_like_image:
            try:
                return self._image_adapter().resolve(reference, node=node)
            except EnvError as exc:
                failures.append(str(exc))

        raise EnvError(
            "local resource reference could not be resolved",
            context={
                "reference": reference,
                "resource_root": str(self.root),
                "available": [item.relative_path for item in self.scan()],
                "details": failures,
            },
        )


LocalTemplateScanner = LocalResourceAdapter
LocalScanner = LocalResourceAdapter
TemplateScanner = LocalResourceAdapter


__all__ = ["LocalResourceAdapter", "LocalScanner", "LocalTemplateScanner", "TemplateScanner"]
