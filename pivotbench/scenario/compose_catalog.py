"""Read static image references as an inventory for offline evidence provenance.

读取静态镜像引用并生成资源清单，用于追溯离线证据的来源。
"""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from .resources import ResourceCatalog, ResourceDescriptor, _label, _mapping, catalog_path
from .yaml_io import read_yaml


def load_compose_catalog(path: str | Path, *, source_id: str) -> ResourceCatalog:
    """Read one local file without contacting Docker or resolving external references. The version
    identifies the declared image string only. Other service fields, including environment
    variables, stay outside the catalog.

    仅读取一个本地文件，不连接 Docker 或解析外部引用。版本摘要根据声明的镜像字符串计算，无法代表镜像内容。
    环境变量等其他服务字段不会写入目录。
    """
    _label(source_id, "source_id")
    origin = catalog_path(path)
    document = _mapping(read_yaml(origin), "Compose document")
    if "include" in document:
        raise ValueError("Compose inventories require a single file without include")
    services = _mapping(document.get("services"), "services")
    assets = {}
    for name, raw in services.items():
        service = _mapping(raw, f"service {name}")
        if "build" in service or "extends" in service:
            raise ValueError(f"Service {name!r} uses build or extends, which cannot be inventoried")
        image = _label(service.get("image"), f"image for {name!r}")
        if "$" in image or any(char.isspace() for char in image):
            raise ValueError(f"Service {name!r} requires a literal image reference")
        version = "image-ref-sha256:" + sha256(image.encode("utf-8")).hexdigest()
        assets[name] = ResourceDescriptor(version)
    return ResourceCatalog(source_id, assets, origin=origin)
