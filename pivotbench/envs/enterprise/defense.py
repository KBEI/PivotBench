"""Manage scripted defense rules and state.

管理脚本化防御规则与状态。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pivotbench.core.types import Action
from pivotbench.defense.scripted import (
    blockable_actions,
    blue_event,
    target_from_parameters,
    threat_actions,
    tick_blocks,
)


@dataclass(slots=True)
class ScriptedDefenseState:
    """Short-lived state for scripted defense.

    脚本防御的短期状态。
    """

    failed_scans: dict[str, int] = field(default_factory=dict)
    blocked_targets: dict[str, int] = field(default_factory=dict)


def scripted_defense_enabled(defense: dict[str, Any]) -> bool:
    """Return whether fixed scripted defense is enabled.

    返回是否启用固定脚本防御。
    """
    return bool(defense.get("scripted_defender"))


def scripted_defense_blockable_actions(defense: dict[str, Any]) -> set[str]:
    """Return action types blockable by scripted defense.

    返回脚本防御可阻断的动作类型。
    """
    return blockable_actions(defense)


def scripted_defense_threat_actions(defense: dict[str, Any]) -> set[str]:
    """Return action types treated as threats by scripted defense.

    返回脚本防御视为威胁的动作类型。
    """
    return threat_actions(defense)


def scripted_defense_target_for_action(action: Action) -> str:
    """Resolve the action target used by scripted defense.

    解析脚本防御使用的动作目标。
    """
    return target_from_parameters(action.parameters)


def scripted_blocked_target(action: Action, *, defense: dict[str, Any], state: ScriptedDefenseState) -> str:
    """Return the target if the action is currently blocked by scripted defense.

    若动作当前被脚本防御阻断则返回目标。
    """
    if not scripted_defense_enabled(defense) or action.tool_name not in scripted_defense_blockable_actions(defense):
        return ""
    target = scripted_defense_target_for_action(action)
    return target if target and state.blocked_targets.get(target, 0) > 0 else ""


def scripted_block_event(action: Action, target: str) -> dict[str, Any]:
    """Build a scripted-defense block event.

    构造脚本防御阻断事件。
    """
    return {
        "type": action.tool_name,
        "target": target,
        "success": False,
        "blocked": True,
        "failure_reason": "blocked_by_defense",
        "message": "action blocked by fixed scripted defender",
    }


def scripted_defense_followups(event: dict[str, Any], *, defense: dict[str, Any], state: ScriptedDefenseState, step: int) -> list[dict[str, Any]]:
    """Emit fixed scripted-defense events from the latest attack event.

    根据最新攻击事件生成固定脚本防御事件。
    """
    if not scripted_defense_enabled(defense):
        return []
    target = str(event.get("target", ""))
    events: list[dict[str, Any]] = []
    if target and event.get("type") in scripted_defense_threat_actions(defense):
        events.append(scripted_blue_event("defense_alert", target, step, "scripted defender detection event"))
    if target and event.get("type") == "scan" and not event.get("success"):
        state.failed_scans[target] = state.failed_scans.get(target, 0) + 1
        threshold = int(defense.get("block_after_failed_scans", 2))
        if threshold > 0 and state.failed_scans[target] >= threshold:
            state.blocked_targets[target] = int(defense.get("temporary_block_steps", 2))
            events.append(scripted_blue_event("isolate", target, step, "temporary scripted defense block installed"))
    if target and event.get("type") in {"exploit_attempt", "pivot", "lateral_move"} and event.get("success"):
        events.append(scripted_blue_event("monitor", target, step, "scripted defender monitoring enabled"))
    events.extend(tick_scripted_blocks(state, step))
    return events


def tick_scripted_blocks(state: ScriptedDefenseState, step: int) -> list[dict[str, Any]]:
    """Advance temporary block timers and emit restore events.

    推进临时阻断倒计时并生成恢复事件。
    """
    return tick_blocks(state.blocked_targets, step, restore_message="temporary scripted defense block restored")


def scripted_blue_event(event_type: str, target: str, step: int, message: str) -> dict[str, Any]:
    """Build a scripted Blue-team event.

    构造脚本蓝队事件。
    """
    return blue_event(event_type, target, step, message)
