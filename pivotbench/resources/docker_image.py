"""Compatibility module for the Docker image resource adapter.

为 Docker 镜像资源适配器提供兼容导入路径。
"""

from pivotbench.resources.image import (
    DockerImageResourceAdapter,
    DockerImageScanner,
    DockerImageTemplateScanner,
    ImageResourceAdapter,
)

ImageSourceAdapter = DockerImageResourceAdapter

__all__ = [
    "DockerImageResourceAdapter",
    "DockerImageScanner",
    "DockerImageTemplateScanner",
    "ImageResourceAdapter",
    "ImageSourceAdapter",
]
