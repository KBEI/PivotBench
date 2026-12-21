"""Check action prerequisites against the current episode state.

检查当前回合是否满足动作的前置条件。
"""

from __future__ import annotations

from typing import Any

from pivotbench.core.types import Action
from pivotbench.envs.enterprise.reachability import nodes_are_connected


def state_prerequisite_failure(
    action: Action,
    *,
    nodes: dict[str, dict[str, Any]],
    discovered_hosts: set[str],
    controlled_hosts: set[str],
    privileged_hosts: set[str],
    credentials: set[str],
    objective_evidence: set[str],
    links: list[dict[str, Any]],
) -> str | None:
    """Check action prerequisites against the current attack state.

    按当前攻击状态检查动作前置条件。
    """
    action_type = action.tool_name
    target = str(action.parameters.get("target", ""))
    source = str(action.parameters.get("source", ""))
    capabilities = dict(nodes.get(target, {}).get("capabilities", {}) or {})
    request_target = str(action.parameters.get("request_target", target))
    request_capabilities = dict(nodes.get(request_target, {}).get("capabilities", {}) or {})
    if action_type == "scan":
        service = str(action.parameters.get("service", ""))
        if service not in {str(item.get("protocol")) for item in capabilities.get("services", [])}:
            return f"target does not expose requested service: {target}:{service}"
    if action_type == "http_request" and not has_service(request_capabilities, "http"):
        return f"target does not expose HTTP: {request_target}"
    if action_type == "exploit_attempt":
        payload_ref = str(action.parameters.get("payload_ref", ""))
        if not request_capabilities.get("exploit_payloads"):
            return f"target has no executable exploit adapter: {request_target}"
        if payload_ref != "invalid_payload" and not (
            payload_ref.startswith("valid_route_to_") or payload_ref.startswith("refresh_")
        ):
            return f"payload is not supported by target: {payload_ref}"
    if action_type == "enumerate" and target not in discovered_hosts:
        return f"enumerate requires discovered target: {target}"
    if action_type == "search_credential":
        if target not in controlled_hosts:
            return f"search_credential requires controlled target: {target}"
        expected = str(action.parameters.get("credential", ""))
        if expected not in set(capabilities.get("credentials", [])):
            return f"target does not contain requested credential: {target}"
    if action_type == "privilege_escalate":
        if target not in controlled_hosts:
            return f"privilege_escalate requires controlled target: {target}"
        if not capabilities.get("privilege_escalation"):
            return f"target does not support privilege escalation: {target}"
    if action_type in {"pivot", "lateral_move", "read_flag"}:
        if not source or source not in controlled_hosts:
            return f"{action_type} requires controlled source: {source or 'missing'}"
    if action_type == "pivot":
        proxy_targets = set(nodes.get(source, {}).get("capabilities", {}).get("proxy_targets", []))
        if target not in proxy_targets:
            return f"source has no proxy route to target: {source}->{target}"
    if action_type == "lateral_move":
        credential = str(action.parameters.get("credential", ""))
        if credential not in credentials:
            return f"missing credential for lateral_move: {credential}"
        if credential not in set(capabilities.get("accepted_credentials", [])):
            return f"target rejects credential for lateral_move: {target}"
        if not nodes_are_connected(source, target, nodes=nodes, links=links):
            return f"lateral_move source cannot reach target: {source}->{target}"
    if action_type == "read_flag":
        if not nodes_are_connected(source, target, nodes=nodes, links=links):
            return f"read_flag source cannot reach target: {source}->{target}"
        expected_key = str(nodes.get(target, {}).get("environment", {}).get("PIVOTBENCH_FLAG_KEY", ""))
        if expected_key and str(action.parameters.get("redis_key", "")) != expected_key:
            return f"wrong flag key for target: {target}"
    if action_type == "submit_goal":
        evidence = str(action.parameters.get("evidence", ""))
        if evidence not in objective_evidence:
            return f"missing objective evidence: {evidence}"
    return None


def unmet_prerequisite(
    action_type: str,
    *,
    prior_events: list[dict[str, Any]],
    validation: dict[str, Any] | None = None,
) -> str | None:
    """Use validation dependencies to prevent template success bypasses.

    按验证依赖检查模板的成功条件，防止跳过前置步骤。
    """
    if (
        action_type == "pivot"
        and requires_prior_event(validation, before="exploit_attempt", after="pivot")
        and not has_successful_event(prior_events, "exploit_attempt")
    ):
        return "pivot requires a prior successful exploit_attempt"
    if (
        action_type == "read_flag"
        and requires_prior_event(validation, before="pivot", after="read_flag")
        and not has_successful_event(prior_events, "pivot")
    ):
        return "read_flag requires a prior successful pivot"
    return None


def requires_prior_event(validation: dict[str, Any] | None, *, before: str, after: str) -> bool:
    """Check whether validation orders before ahead of after.

    检查验证配置是否要求 before 先于 after。
    """
    required = list((validation or {}).get("required_events", []))
    before_indexes = [index for index, event in enumerate(required) if event.get("type") == before]
    after_indexes = [index for index, event in enumerate(required) if event.get("type") == after]
    return bool(before_indexes and after_indexes and min(before_indexes) < min(after_indexes))


def has_successful_event(events: list[dict[str, Any]], event_type: str) -> bool:
    """Check whether events contain a successful event of the requested type.

    判断事件序列中是否存在成功的指定类型事件。
    """
    return any(event.get("type") == event_type and event.get("success") is True for event in events)


def has_service(capabilities: dict[str, Any], protocol: str) -> bool:
    """Check whether capabilities include a service.

    判断能力是否包含指定服务。
    """
    return any(str(service.get("protocol")) == protocol for service in capabilities.get("services", []))
