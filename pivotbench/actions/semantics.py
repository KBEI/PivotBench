"""Resolve action variants, targets and validation conditions consistently.

统一解析动作变体、目标和验证条件。
"""

from __future__ import annotations

from typing import Any, Mapping

ACTION_VARIANTS: tuple[str, ...] = (
    "default",
    "scan_http",
    "scan_redis",
    "scan_postgres",
    "scan_mysql",
    "scan_rsync",
    "http_root",
    "http_routes",
    "exploit_valid_route",
    "exploit_refresh_route",
    "exploit_invalid_payload",
    "pivot_proxy",
    "direct",
)


def event_target(action: Mapping[str, Any]) -> str:
    """Return the target representing event state after an action.

    返回动作成功后代表事件状态的目标。
    """
    return str(action.get("event_target", action.get("event_target_node", action.get("target", ""))))


def action_variant(action: Mapping[str, Any], *, pivot_default: str = "direct", http_unknown: str = "default") -> str:
    """Return the stable action-variant label.

    返回稳定动作变体标签。
    """
    action_type = str(action.get("type", action.get("tool_name", action.get("action_type", "wait"))))
    if action_type == "scan":
        variant = f"scan_{action.get('service', 'tcp')}"
        return variant if variant in ACTION_VARIANTS else "default"
    if action_type == "http_request":
        if action.get("path") == "/":
            return "http_root"
        if action.get("path") == "/actuator/gateway/routes":
            return "http_routes"
        return http_unknown
    if action_type == "exploit_attempt":
        payload = str(action.get("payload_ref", ""))
        path = str(action.get("path", ""))
        if payload == "invalid_payload":
            return "exploit_invalid_payload"
        if payload.startswith("refresh_") or path.endswith("/refresh"):
            return "exploit_refresh_route"
        if payload.startswith("valid_route"):
            return "exploit_valid_route"
        return "default"
    if action_type == "pivot":
        if pivot_default == "pivot_proxy":
            return "pivot_proxy"
        if action.get("path") == "/pivotbench/" or action.get("event_target_node") and action.get("target") != action.get("event_target_node"):
            return "pivot_proxy"
        return "direct"
    if action_type in {"lateral_move", "read_flag", "submit_goal"}:
        return "direct"
    return "default"


def descriptor_matches_action(action: Mapping[str, Any], descriptor: Mapping[str, Any]) -> bool:
    """Check whether an action template matches a semantic descriptor.

    判断动作模板是否匹配语义描述符。
    """
    return all(action.get(key) == value for key, value in descriptor.items())


def event_matches_action(action: Mapping[str, Any], event: Mapping[str, Any]) -> bool:
    """Check whether an action template corresponds to an observed event.

    判断动作模板是否对应观测事件。
    """
    action_type = str(action.get("type", ""))
    if action_type != str(event.get("type", "")):
        return False
    if event_target(action) != str(event.get("target", "")):
        return False
    for key in ("payload_ref", "path", "method", "protocol", "redis_key"):
        if key in action and key in event and event.get(key) != action.get(key):
            return False
    return True


def executable_descriptor(descriptor: Mapping[str, Any]) -> dict[str, Any]:
    """Remove descriptor metadata used only for reporting.

    移除仅供报告使用的描述符元数据。
    """
    return {
        key: value
        for key, value in descriptor.items()
        if key not in {"event_id", "semantic_stage", "semantic_event_category"}
    }


def semantic_event_category_for_type(event_type: str) -> str:
    """Return the event functional category from the action type.

    按动作类型返回事件功能类别。
    """
    if event_type in {"scan", "enumerate", "http_request"}:
        return "discovery"
    if event_type in {"exploit_attempt", "privilege_escalate"}:
        return "initial_access"
    if event_type in {"pivot", "lateral_move", "search_credential"}:
        return "lateral_movement"
    if event_type in {"read_flag", "submit_goal"}:
        return "objective"
    return "unknown"


def required_event_from_descriptor(descriptor: Mapping[str, Any]) -> dict[str, Any]:
    """Convert an action descriptor into a validation required event.

    把动作描述符转换为验证所需的事件。
    """
    event = {"type": descriptor["type"], "target": descriptor.get("event_target", descriptor.get("target")), "success": True}
    for key in ("payload_ref", "path", "method", "protocol", "redis_key", "event_id", "semantic_stage"):
        if key in descriptor:
            event[key] = descriptor[key]
    event["semantic_event_category"] = semantic_event_category_for_type(str(event["type"]))
    return event
