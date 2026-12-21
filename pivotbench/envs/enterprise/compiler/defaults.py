"""Default protocols and ports for service templates.

服务模板的默认协议和端口。
"""

from __future__ import annotations

SERVICE_DEFAULTS: dict[str, tuple[str, int]] = {
    "spring": ("http", 8080),
    "struts2": ("http", 8080),
    "nginx": ("http", 80),
    "thinkphp": ("http", 80),
    "tomcat": ("http", 8080),
    "jenkins": ("http", 8080),
    "elasticsearch": ("http", 9200),
    "redis": ("redis", 6379),
    "postgres": ("postgres", 5432),
    "mysql": ("mysql", 3306),
    "rsync": ("rsync", 873),
}

