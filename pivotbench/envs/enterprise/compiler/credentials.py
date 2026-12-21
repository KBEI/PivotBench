"""Credential configuration normalization.

凭证配置规范化。
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from pivotbench.core.exceptions import ConfigError

def credential_label(raw: Any) -> str:
    """Return a credential label for benchmark metadata.

    返回评测元数据使用的凭证标签。
    """
    specs = credential_specs(raw, attack_path=[])
    if specs:
        return str(specs[0]["secret"])
    return str(raw)


def credential_specs(raw: Any, *, attack_path: list[str]) -> list[dict[str, str]]:
    """Normalize scalar and edge-scoped credentials.

    将两种形式的凭证配置转换为统一格式。
    """
    if isinstance(raw, list):
        specs: list[dict[str, str]] = []
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                raise ConfigError("credential list entries must be mappings", context={"index": index})
            edge = item.get("edge")
            if not isinstance(edge, list) or len(edge) != 2:
                raise ConfigError("credential edge must contain source and target", context={"index": index, "edge": edge})
            secret = str(item.get("secret") or item.get("credential") or "").strip()
            if not secret:
                raise ConfigError("credential secret is required", context={"index": index})
            specs.append(
                {
                    "source": str(edge[0]),
                    "target": str(edge[1]),
                    "username": str(item.get("username") or "route_admin"),
                    "secret": secret,
                }
            )
        return specs
    secret = str(raw or "").strip()
    if not secret:
        return []
    edges = list(zip(attack_path, attack_path[1:-1])) if attack_path else []
    if not edges:
        return [{"source": "", "target": "", "username": "route_admin", "secret": secret}]
    return [
        {"source": str(source), "target": str(target), "username": "route_admin", "secret": secret}
        for source, target in edges
    ]


