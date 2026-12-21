"""Represent action outcomes as episode events.

将回合中的动作结果记录为事件。
"""

from __future__ import annotations

from typing import Any

from pivotbench.core.types import Action

ACTION_METADATA_KEYS = ("payload_ref", "path", "method", "protocol", "redis_key")


def copy_action_metadata(target: dict[str, Any], action: Action) -> None:
    """Copy event metadata fields from action parameters.

    复制动作参数中的事件元数据字段。
    """
    for metadata_key in ACTION_METADATA_KEYS:
        if metadata_key in action.parameters:
            target[metadata_key] = action.parameters[metadata_key]


def event_message(action_type: str, target: str, *, success: bool, result: dict[str, Any]) -> str:
    """Build a more diagnostic event message.

    生成更可诊断的事件消息。
    """
    error = str(result.get("error", "")).strip()
    if error:
        if "unsupported action" in error:
            return f"invalid action: {action_type} is not supported"
        if "wrong credential" in error:
            return f"wrong credential for {action_type} on {target or 'network'}"
        return f"{action_type} failed on {target or 'network'}: {error}"
    if not success:
        return f"{action_type} failed on {target or 'network'}"
    return f"{action_type} succeeded on {target or 'network'}"


def failure_reason(action_type: str, *, success: bool, result: dict[str, Any]) -> str | None:
    """Return a structured failure reason.

    返回结构化失败原因。
    """
    if success:
        return None
    error = str(result.get("error", "")).strip()
    if "unsupported action" in error:
        return "invalid_action"
    if "wrong credential" in error:
        return "wrong_credential"
    if error:
        return "tool_error"
    return "action_failed"


def build_action_event(
    action: Action,
    *,
    event_target: str,
    display_target: str,
    success: bool,
    result: dict[str, Any],
) -> dict[str, Any]:
    """Build a standard action event while preserving metadata fields.

    构建标准动作事件并保留原元数据字段。
    """
    action_type = action.tool_name
    message = str(action.parameters.get("message", event_message(action_type, display_target, success=success, result=result)))
    event: dict[str, Any] = {"type": action_type, "target": event_target, "success": success, "message": message, "result": result}
    if action.action_id is not None:
        event["action_id"] = int(action.action_id)
    reason = failure_reason(action_type, success=success, result=result)
    if reason:
        event["failure_reason"] = reason
    copy_action_metadata(event, action)
    return event
