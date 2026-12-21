"""Update episode state after successful actions.

根据成功的动作更新回合状态。
"""

from __future__ import annotations

from typing import Any

from pivotbench.core.types import Action


def apply_state_transition(
    action: Action,
    *,
    event_target: str,
    nodes: dict[str, dict[str, Any]],
    objectives: list[dict[str, Any]],
    discovered_hosts: set[str],
    controlled_hosts: set[str],
    privileged_hosts: set[str],
    credentials: set[str],
    known_services: dict[str, set[str]],
    objective_evidence: set[str],
) -> None:
    """Apply a successful action to the attack state.

    把成功动作应用到攻击状态。
    """
    action_type = action.tool_name
    target = str(action.parameters.get("target", ""))
    if target:
        discovered_hosts.add(target)
    if event_target:
        discovered_hosts.add(event_target)
    if action_type in {"scan", "enumerate"} and target:
        services = {
            str(service.get("protocol"))
            for service in nodes.get(target, {}).get("capabilities", {}).get("services", [])
        }
        known_services.setdefault(target, set()).update(services)
    if action_type == "exploit_attempt" and event_target:
        controlled_hosts.add(event_target)
    if action_type == "search_credential":
        credential = str(action.parameters.get("credential", ""))
        if credential:
            credentials.add(credential)
    if action_type == "privilege_escalate":
        privileged_hosts.add(target)
    if action_type in {"pivot", "lateral_move"}:
        controlled_hosts.add(target)
    if action_type in {"scan", "exploit_attempt", "pivot", "lateral_move", "read_flag"}:
        achieved_targets = {event_target} if action_type == "exploit_attempt" else {target}
        for objective in objectives:
            if str(objective.get("target", "")) in achieved_targets:
                objective_evidence.add(str(objective.get("id", "objective")))
