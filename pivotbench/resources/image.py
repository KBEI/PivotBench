"""Convert a Docker image reference directly into a single-service Compose template. This requires
no local resource collection and uses the same topology builder and interfaces as the other
adapters.

独立 Docker 镜像引用的适配器。节点的镜像名称可直接作为资源引用，无需本地资源库。适配器生成单服务 Compose 模板，
与其他资源共用拓扑构建器和交互接口。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from functools import cached_property
from typing import Any

from pivotbench.core.exceptions import EnvError
from pivotbench.resources.base import NodeTemplate, ResourceAdapter, inline_service_options
from pivotbench.resources.capabilities import redis_capability_for_service
from pivotbench.resources.compose import ComposeResourceAdapter


_REPOSITORY_COMPONENT = re.compile(r"^[a-z0-9]+(?:[._-]+[a-z0-9]+)*$")
_TAG = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$")
_DIGEST = re.compile(r"^[A-Za-z][A-Za-z0-9]*(?:[+._-][A-Za-z][A-Za-z0-9]*)*:[0-9a-fA-F]{32,}$")
_REGISTRY_COMPONENT = re.compile(
    r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*(?::[0-9]{1,5})?$"
)


def _service_token(value: str) -> str:
    token = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value)).strip("._-").lower()
    return token or "app"


def _image_parts(reference: str) -> tuple[str, str, str]:
    """Return ``(category, case_name, service_name)`` for an image reference.

    返回镜像引用对应的类别、实例名称和服务名，即 (category, case_name, service_name)。
    """
    without_digest = reference.split("@", 1)[0]
    last = without_digest.rsplit("/", 1)[-1]
    name = last.split(":", 1)[0]
    category = without_digest.split("/", 1)[0] if "/" in without_digest else "image"
    return category or "image", name or "image", _service_token(name or "app")


class DockerImageResourceAdapter(ResourceAdapter):
    """Resolve Docker image references into inline Compose templates.

    将 Docker 镜像引用解析为内联 Compose 模板。
    """

    source_id = "image"
    aliases = (
        "docker-image",
        "docker_image",
        "dockerimage",
        "images",
    )
    root_fields = ("resource_root", "resources_root", "resource_dir", "source_root")
    emit_root = False

    @staticmethod
    def _logical_reference(node: Mapping[str, Any]) -> bool:
        # An explicit image (or tag/digest) remains a literal Docker reference.
        # 显式镜像名以及含标签或摘要的引用均按 Docker 镜像引用原样处理。
        ref = node.get("template")
        return bool(not node.get("image") and isinstance(ref, str) and ref and ":" not in ref and "@" not in ref)

    @classmethod
    def uses_files(cls, data: Mapping[str, Any]) -> bool:
        """Check whether any image node depends on local files or resource bindings.

        判断镜像节点是否依赖本地文件或资源绑定。
        """
        for node in (data.get("nodes") or {}).values():
            if not isinstance(node, Mapping):
                continue
            service = node.get("service") or node.get("compose_service") or {}
            if isinstance(service, Mapping) and any(service.get(k) for k in ("env_file", "build", "volumes")):
                return True
            if node.get("volumes") or (cls._root_value(data) and cls._logical_reference(node)):
                return True
        return False

    @classmethod
    def inline_nodes_with_root(cls, data: Mapping[str, Any]) -> dict[str, Any]:
        """Mark untagged inline images as explicit references before storing an implicit root.

        写入隐式根目录前，将未带标签的内联镜像名标记为显式镜像引用。
        """
        # An implicit base for env_file is not a request for logical bindings. Make untagged inline
        # names explicit before serializing that base.
        # 为 env_file 补充基准目录时，先明确标记无标签的内联镜像名，避免被误解为逻辑绑定。
        if cls._root_value(data):
            return data["nodes"]
        return {
            name: dict(node, image=node["template"]) if cls._logical_reference(node) else node
            for name, node in data["nodes"].items()
        }

    @cached_property
    def _bindings(self) -> ComposeResourceAdapter:
        return ComposeResourceAdapter(self.root)

    @classmethod
    def node_reference(cls, node_config: Mapping[str, Any]) -> str | None:
        """Return the node's image reference or fall back to its template name.

        读取节点的镜像引用，未指定镜像时读取模板名。
        """
        for key in ("image", "template"):
            value = node_config.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    def scan(self) -> list[NodeTemplate]:
        """Image references are declared by scenarios, not discovered on disk.

        镜像引用由场景声明，无需遍历磁盘。
        """
        return []

    def find(self, reference: str) -> NodeTemplate:
        """Return the node template for an image reference.

        按镜像引用返回对应的节点模板。
        """
        return self.resolve(reference)

    def resolve(
        self,
        reference: str,
        *,
        node: Mapping[str, Any] | None = None,
    ) -> NodeTemplate:
        """Apply node options to an image reference or a logical name bound to local Compose
        services.

        使用节点选项解析镜像引用或绑定到本地 Compose 服务的逻辑名称。
        """
        node = dict(node or {})
        if self.options.get("resource_root") and self._logical_reference(node):
            # A rooted logical reference uses a standard Compose service or file as the binding.
            # Never silently treat a missing binding as a tag.
            # 已指定资源根目录的逻辑引用必须绑定到 Compose 服务或文件。缺少绑定时不能将其名称当作镜像标签。
            bound = self._bindings.resolve(reference, node=node)
            document = bound.load_compose()
            services = document["services"]
            options = inline_service_options(node)
            if options:
                primary = node.get("primary_service") or next(iter(services))
                if primary not in services:
                    raise EnvError("image binding primary_service not found", context={"service": primary})
                options.pop("image", None)
                services[primary].update(options)
            for service in services.values():
                self._validate_image(service.get("image", ""))
                if "build" in service:
                    raise EnvError("image bindings require prebuilt services without build recipes")
            return replace(bound, compose=document, resource_kind="image")
        image = self._validate_image(reference)
        category, case_name, service_name = _image_parts(image)
        service = inline_service_options(node)
        service["image"] = image
        return self._inline_template(image, category, case_name, service_name, service)

    def _inline_template(
        self, image: str, category: str, case_name: str, service_name: str, service: dict[str, Any]
    ) -> NodeTemplate:
        document = {"services": {service_name: service}}
        cache_capability = redis_capability_for_service(service_name=service_name, image=image)
        return NodeTemplate(
            template_id=image,
            relative_path=image,
            category=category,
            case_name=case_name,
            compose_file=None,
            services=[service_name],
            images={service_name: image},
            ports={},
            environment={},
            volumes={service_name: [str(item) for item in service.get("volumes", [])]},
            compose=document,
            base_dir=self.root.parent if self.root.is_file() else self.root,
            resource_kind="image",
            capabilities={"cache": cache_capability},
            service_capabilities={service_name: {"cache": cache_capability}},
        )

    def _validate_image(self, reference: str) -> str:
        """Validate the image reference syntax and return the checked name.

        检查镜像引用的格式，返回通过校验的名称。
        """
        if not isinstance(reference, str) or not reference.strip():
            raise EnvError(
                "Docker image reference must be a non-empty string",
                context={"resource_source": type(self).source_id},
            )
        image = reference.strip()
        if any(char.isspace() for char in image) or "$" in image:
            raise EnvError(
                "Docker image reference must be literal and contain no whitespace",
                context={"reference": reference},
            )
        if image.startswith(("/", ".", "~", "-")) or "\\" in image or ".." in image:
            raise EnvError(
                "Docker image reference is not a valid image name",
                context={"reference": reference},
            )
        if image.endswith(("/", ":", "@")) or "//" in image:
            raise EnvError(
                "Docker image reference is not a valid image name",
                context={"reference": reference},
            )

        name_and_tag = image
        if "@" in image:
            if image.count("@") != 1:
                raise EnvError(
                    "Docker image digest syntax is invalid",
                    context={"reference": reference},
                )
            name_and_tag, digest = image.split("@", 1)
            if not name_and_tag or not _DIGEST.fullmatch(digest):
                raise EnvError(
                    "Docker image digest syntax is invalid",
                    context={"reference": reference},
                )

        components = name_and_tag.split("/")
        if any(not component for component in components):
            raise EnvError(
                "Docker image reference is not a valid image name",
                context={"reference": reference},
            )

        last = components[-1]
        if ":" in last:
            repository, tag = last.rsplit(":", 1)
            if not repository or not _TAG.fullmatch(tag):
                raise EnvError(
                    "Docker image tag syntax is invalid",
                    context={"reference": reference},
                )
            components[-1] = repository
        if any(not component for component in components):
            raise EnvError(
                "Docker image reference is not a valid image name",
                context={"reference": reference},
            )

        first = components[0]
        if len(components) > 1 and (
            "." in first or ":" in first or first == "localhost" or any(char.isupper() for char in first)
        ):
            if not _REGISTRY_COMPONENT.fullmatch(first):
                raise EnvError(
                    "Docker registry syntax is invalid",
                    context={"reference": reference},
                )
            if ":" in first:
                port_text = first.rsplit(":", 1)[1]
                if not 0 < int(port_text) <= 65535:
                    raise EnvError(
                        "Docker registry port is invalid",
                        context={"reference": reference},
                    )
            repository_components = components[1:]
        else:
            repository_components = components
        if not all(_REPOSITORY_COMPONENT.fullmatch(component) for component in repository_components):
            raise EnvError(
                "Docker repository name must use lowercase path components",
                context={"reference": reference},
            )
        if len(name_and_tag) > 255:
            raise EnvError(
                "Docker image reference is too long",
                context={"reference": reference},
            )
        return image


DockerImageTemplateScanner = DockerImageResourceAdapter
DockerImageScanner = DockerImageResourceAdapter
ImageResourceAdapter = DockerImageResourceAdapter
TemplateScanner = DockerImageResourceAdapter


__all__ = [
    "DockerImageResourceAdapter",
    "DockerImageScanner",
    "DockerImageTemplateScanner",
    "ImageResourceAdapter",
    "TemplateScanner",
]
