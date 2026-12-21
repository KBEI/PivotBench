"""Determine which hosts are visible at reset from the scenario metadata.

根据场景元数据确定回合开始时可见的主机。
"""

from __future__ import annotations

from typing import Any


def resolve_observation_mode(benchmark: dict[str, Any] | None) -> str:
    """Resolve observation mode: full, dmz_only, or event_driven.

    解析观测模式：full / dmz_only / event_driven。
    """
    block = benchmark or {}
    observation = block.get("observation")
    if isinstance(observation, dict):
        mode = str(observation.get("mode", "")).strip().lower()
        if mode in {"full", "dmz_only", "event_driven"}:
            return mode
    return "dmz_only"


def initial_discovered_hosts(
    *,
    mode: str,
    node_names: set[str],
    exposure: dict[str, Any],
    entry_nodes: set[str] | None = None,
) -> set[str]:
    """Compute initial discovered hosts at reset by observation mode.

    依据观测模式确定重置时可见的主机集合。
    """
    if mode == "full":
        return set(node_names)
    if mode == "dmz_only":
        return set(exposure) if entry_nodes is None else set(entry_nodes)
    return set()
