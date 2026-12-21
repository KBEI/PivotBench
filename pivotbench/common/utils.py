"""General utilities: provide timestamp, hashing, path, and dictionary helpers.

通用辅助函数：提供时间戳、哈希、路径与字典处理能力。
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def get_timestamp() -> str:
    """Generate a UTC ISO timestamp.

    生成 UTC ISO 时间戳。
    """
    return datetime.now(timezone.utc).isoformat()


def compute_hash(data: str | bytes, algorithm: str = "sha256") -> str:
    """Compute a hash for string or bytes data.

    计算字符串或字节数据哈希。
    """
    payload = data.encode("utf-8") if isinstance(data, str) else data
    hasher = hashlib.new(algorithm)
    hasher.update(payload)
    return hasher.hexdigest()


def ensure_dir(path: str | Path) -> Path:
    """Ensure a directory exists and return its Path object.

    确保目录存在并返回路径对象。
    """
    directory = Path(path)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def resolve_path(path: str | Path, base: str | Path | None = None) -> Path:
    """Resolve a path with an optional base directory.

    解析路径，支持相对基准目录。
    """
    candidate = Path(path)
    if not candidate.is_absolute() and base is not None:
        candidate = Path(base) / candidate
    return candidate.resolve()


def deep_merge(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge two dictionaries and return a new dictionary.

    递归合并两个字典并返回新字典。
    """
    result = dict(base)
    for key, value in overrides.items():
        if isinstance(result.get(key), dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result
