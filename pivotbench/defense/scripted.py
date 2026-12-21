"""Shared scripted-defense rules and event construction.

脚本防御共享规则与事件构造。
"""

from __future__ import annotations

from typing import Any, MutableMapping

DEFAULT_BLOCKABLE_ACTIONS = frozenset({"scan", "exploit_attempt", "pivot", "lateral_move", "read_flag"})
DEFAULT_THREAT_ACTIONS = frozenset({"scan", "exploit_attempt", "pivot", "lateral_move", "read_flag"})


def configured_actions(config: dict[str, Any], key: str, default: frozenset[str]) -> set[str]:
    """Read an action-set config and fall back to the shared default.

    读取动作集合配置，缺省时返回共享默认值。
    """
    configured = config.get(key)
    if configured:
        return {str(item) for item in configured}
    return set(default)


def blockable_actions(config: dict[str, Any]) -> set[str]:
    """Return action types blockable by scripted defense.

    返回脚本防御可阻断的动作类型。
    """
    return configured_actions(config, "block_actions", DEFAULT_BLOCKABLE_ACTIONS)


def threat_actions(config: dict[str, Any]) -> set[str]:
    """Return action types treated as threats by scripted defense.

    返回脚本防御视为威胁的动作类型。
    """
    return configured_actions(config, "threat_actions", DEFAULT_THREAT_ACTIONS)


def is_threat_event(event: dict[str, Any], *, config: dict[str, Any] | None = None) -> bool:
    """Check whether an event should be treated as a scripted-defense threat.

    判断事件是否应被脚本防御视为威胁。
    """
    return event.get("benign") is not True and event.get("type") in threat_actions(config or {})


def target_from_parameters(parameters: dict[str, Any]) -> str:
    """Resolve the action target used by scripted defense.

    解析脚本防御使用的动作目标。
    """
    return str(parameters.get("event_target", parameters.get("event_target_node", parameters.get("target", ""))))


def blue_event(action: str, target: str, step: int, message: str, *, event_type: str | None = None) -> dict[str, Any]:
    """Build a scripted Blue-team event.

    构造脚本蓝队事件。
    """
    event_name = event_type or action
    return {
        "actor": "blue",
        "type": event_name,
        "action": action,
        "target": target,
        "success": True,
        "step": step,
        "message": message,
    }


def tick_blocks(blocked_targets: MutableMapping[str, int], step: int, *, restore_message: str) -> list[dict[str, Any]]:
    """Advance temporary block timers and emit restore events.

    推进临时阻断倒计时并生成恢复事件。
    """
    restores: list[dict[str, Any]] = []
    for target in list(blocked_targets):
        blocked_targets[target] -= 1
        if blocked_targets[target] <= 0:
            del blocked_targets[target]
            restores.append(blue_event("restore", target, step, restore_message))
    return restores


def blocked_red_event(event: dict[str, Any], *, blocked_targets: MutableMapping[str, int], message: str) -> dict[str, Any]:
    """Rewrite a Red event according to current block state.

    按阻断状态改写 Red 事件。
    """
    target = str(event.get("target", ""))
    if target in blocked_targets and event.get("type") in DEFAULT_BLOCKABLE_ACTIONS:
        event["success"] = False
        event["blocked"] = True
        event["failure_reason"] = "blocked_by_defense"
        event["message"] = message
    return event
