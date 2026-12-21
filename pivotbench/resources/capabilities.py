"""Infer template capabilities conservatively. Runtime initialization can change a service's
original command, so distinguish Redis servers from monitoring and management tools using more
than a name substring.

谨慎推断资源模板支持的能力。运行时会据此调整服务的初始化设置，误判可能改变第三方服务的原始命令。
仅凭名称中包含 redis 无法区分 Redis 服务与监控、管理工具。
"""

from __future__ import annotations

from pathlib import PurePosixPath

_REGISTRY_PREFIXES = (
    "docker.io/",
    "index.docker.io/",
    "registry-1.docker.io/",
    "registry.hub.docker.com/",
)

_REDIS_SERVER_REPOSITORIES = frozenset(
    {
        "redis",
        "redis-server",
        "bitnami/redis",
        "bitnami/redis-cluster",
        "redis/redis-stack",
        "redis/redis-stack-server",
        "redis/redis-enterprise",
    }
)

_REDIS_PATH_TOKENS = frozenset(
    {"redis", "redis-server", "redis-stack", "redis-stack-server", "redis-cluster"}
)


def normalize_image_repository(image: str) -> str:
    """Return a lowercase repository name without registry, tag or digest.

    去除注册服务器地址、标签和摘要，返回小写的镜像仓库名。
    """
    text = str(image or "").strip().lower()
    if not text:
        return ""
    text = text.split("@", 1)[0].strip("/")
    slash = text.rfind("/")
    colon = text.rfind(":")
    if colon > slash:
        text = text[:colon]
    for prefix in _REGISTRY_PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix) :]
            break
    if text.startswith("library/"):
        text = text[len("library/") :]
    return text


def is_redis_server_image(image: str) -> bool:
    """Whether an image reference denotes a Redis server (not exporter/commander).

    判断镜像引用是否对应 Redis 服务端，排除监控和管理工具。
    """
    repository = normalize_image_repository(image)
    if not repository:
        return False
    if repository in _REDIS_SERVER_REPOSITORIES:
        return True
    last = repository.rsplit("/", 1)[-1]
    # Use repository names to distinguish Redis servers from tools such as redis_exporter and
    # redis-commander.
    # 按仓库名称区分 Redis 服务端镜像与 redis_exporter、redis-commander 等辅助工具的镜像。
    return last == "redis"


def is_redis_server_service_name(service_name: str) -> bool:
    """Whether a Compose service name conventionally denotes a Redis server.

    判断 Compose 服务名是否符合 Redis 服务端的常用命名方式。
    """
    name = str(service_name or "").strip().lower()
    return name in {"redis", "redis-server"} or name.startswith("redis-server-")


def is_redis_server_path(relative_path: str) -> bool:
    """Whether any path token denotes a Redis server template directory.

    判断路径中是否有表示 Redis 服务端模板目录的片段。
    """
    text = str(relative_path or "").replace("\\", "/").strip().lower()
    if not text:
        return False
    path = PurePosixPath(text)
    tokens: set[str] = {part for part in path.parts if part and part != "."}
    if path.suffix:
        tokens.add(path.stem)
    return bool(tokens & _REDIS_PATH_TOKENS)


def redis_capability_for_service(
    *,
    service_name: str,
    image: str = "",
    relative_path: str = "",
    single_service_template: bool = True,
) -> bool:
    """Infer whether one selected service is a Redis server requiring init.

    判断所选服务是否为需要初始化的 Redis 服务端。
    """
    # An explicit image takes precedence over an ambiguous service or folder name. Keep the
    # name/path fallback for build-only Compose definitions.
    # 优先使用明确声明的镜像。仅提供构建配置的 Compose 服务仍可依据服务名或目录名判断。
    if str(image or "").strip():
        return is_redis_server_image(image)
    return is_redis_server_service_name(service_name) or (
        single_service_template and is_redis_server_path(relative_path)
    )
