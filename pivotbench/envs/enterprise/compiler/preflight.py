"""Resolve the scenario's preflight check sequence.

解析场景启动前的检查序列。
"""

from __future__ import annotations

from typing import Any

from pivotbench.actions.semantics import descriptor_matches_action
from pivotbench.envs.enterprise.compiler.credentials import credential_specs as build_credential_specs


def resolve_preflight_chain(config: dict[str, Any]) -> list[int]:
    """Resolve the canonical preflight chain from semantic descriptors.

    根据语义描述符解析标准预检流程。
    """
    generation = config.get("action_generation", {})
    entry = str(generation.get("entry", ""))
    core = str(generation.get("core", ""))
    cache = str(generation.get("cache", ""))
    attack_path = [str(item) for item in generation.get("path", [])] or [entry, core, cache]
    valid_payload_ref = str(generation.get("valid_payload_ref", "valid_route_to_app"))
    refresh_payload_ref = str(generation.get("refresh_payload_ref", f"refresh_{entry}_routes"))
    credential_specs = build_credential_specs(generation.get("credential", ""), attack_path=attack_path)
    explicit_credentials = isinstance(generation.get("credential"), list)
    if explicit_credentials:
        descriptors = [
            {"type": "exploit_attempt", "source": entry, "target": attack_path[1] if len(attack_path) > 1 else core, "payload_ref": valid_payload_ref},
        ]
        first_credential_source = str(credential_specs[0]["source"]) if credential_specs else ""
        for source, target in zip(attack_path, attack_path[1:-1]):
            if source == entry or target != first_credential_source:
                descriptors.append({"type": "pivot", "source": source, "target": target})
            for spec in credential_specs:
                if str(spec["source"]) == source and str(spec["target"]) == target:
                    descriptors.append({"type": "search_credential", "target": source, "credential": str(spec["secret"])})
                    descriptors.append({"type": "lateral_move", "source": source, "target": target, "credential": str(spec["secret"])})
        descriptors.append({"type": "read_flag", "source": attack_path[-2] if len(attack_path) > 1 else core, "target": cache})
    else:
        descriptors = [
            {"type": "scan", "target": entry},
            {"type": "enumerate", "target": entry},
            {"type": "http_request", "target": entry, "path": "/"},
            {"type": "exploit_attempt", "source": entry, "target": attack_path[1] if len(attack_path) > 1 else core, "payload_ref": valid_payload_ref},
            {"type": "exploit_attempt", "target": entry, "payload_ref": refresh_payload_ref},
            {"type": "http_request", "target": entry, "path": "/actuator/gateway/routes"},
            {"type": "search_credential", "target": entry},
            {"type": "privilege_escalate", "target": entry},
        ]
        for source, target in zip(attack_path, attack_path[1:-1]):
            descriptors.append({"type": "pivot", "source": source, "target": target})
            descriptors.append({"type": "lateral_move", "source": source, "target": target})
        descriptors.append({"type": "read_flag", "source": attack_path[-2] if len(attack_path) > 1 else core, "target": cache})
    actions = config.get("benchmark_actions", [])
    chain: list[int] = []
    for descriptor in descriptors:
        index = next((index for index, action in enumerate(actions) if descriptor_matches_action(action, descriptor)), None)
        if index is not None:
            chain.append(index)
    return chain

