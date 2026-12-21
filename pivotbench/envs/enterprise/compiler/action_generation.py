"""Generate the action catalog from the scenario configuration.

根据场景配置生成动作目录。
"""

from __future__ import annotations

from typing import Any

from pivotbench.actions.ontology import SUPPORTED_ACTION_TYPES
from pivotbench.actions.semantics import ACTION_VARIANTS, action_variant
from pivotbench.envs.enterprise.compiler.credentials import credential_specs as build_credential_specs
from pivotbench.envs.enterprise.compiler.defaults import SERVICE_DEFAULTS
from pivotbench.envs.enterprise.compiler.utils import deep_update, freeze_value


def generate_benchmark_actions(config: dict[str, Any]) -> list[dict[str, Any]]:
    """Generate a complete stable action catalog from node capabilities.

    从节点能力生成完整且稳定的动作目录。
    """
    nodes = config.get("nodes", {})
    exposure = config.get("exposure", {})
    generation = config.get("action_generation", {})
    entry = str(generation.get("entry", ""))
    core = str(generation.get("core", ""))
    cache = str(generation.get("cache", ""))
    attack_path = [str(item) for item in generation.get("path", [])] or [entry, core, cache]
    credential_specs = build_credential_specs(generation.get("credential", ""), attack_path=attack_path)
    credential = credential_specs[0]["secret"] if credential_specs else ""
    credential_edges = {
        (str(spec["source"]), str(spec["target"]))
        for spec in credential_specs
        if isinstance(generation.get("credential"), list)
    }
    route_prefix = str(generation.get("route_prefix", "pivotbench"))
    valid_payload_ref = str(generation.get("valid_payload_ref", "valid_route_to_app"))
    refresh_payload_ref = str(generation.get("refresh_payload_ref", f"refresh_{entry}_routes"))
    role_assets = dict(config.get("benchmark", {}).get("family", {}).get("role_assets", {}))

    for node_name, node in nodes.items():
        inferred = _infer_node_capabilities(node_name, node, exposure.get(node_name), role_assets.get(node_name))
        overrides = dict(node.get("capability_overrides", {}) or {})
        deep_update(inferred, overrides)
        node["capabilities"] = inferred

    actions: list[dict[str, Any]] = []
    for node_name, node in nodes.items():
        capabilities = node["capabilities"]
        for service in capabilities.get("services", []):
            protocol = str(service["protocol"])
            port = int(service["port"])
            actions.append({"type": "scan", "target": node_name, "service": protocol, "port": port})
        actions.append({"type": "enumerate", "target": node_name})
        http_service = _service(capabilities, "http")
        if http_service:
            actions.append({"type": "http_request", "target": node_name, "method": "GET", "path": "/", "port": http_service["port"]})
            if capabilities.get("gateway_routes"):
                actions.append(
                    {
                        "type": "http_request",
                        "target": node_name,
                        "method": "GET",
                        "path": "/actuator/gateway/routes",
                        "port": http_service["port"],
                    }
                )

    for link in config.get("links", []):
        source = str(link.get("from"))
        target = str(link.get("to"))
        if str(link.get("rule")) != "http":
            continue
        if (source, target) in credential_edges:
            continue
        if not _service(nodes.get(target, {}).get("capabilities", {}), "http"):
            continue
        if source in nodes:
            proxy_targets = list(nodes[source]["capabilities"].get("proxy_targets", []))
            proxy_targets.append(target)
            nodes[source]["capabilities"]["proxy_targets"] = list(dict.fromkeys(proxy_targets))
        if source == entry:
            payload_ref = valid_payload_ref if target == attack_path[1] else f"valid_route_to_{target}"
            actions.append(
                _route_action(
                    entry,
                    target,
                    route_prefix=route_prefix,
                    payload_ref=payload_ref,
                    success=True,
                )
            )
        actions.append(
            {
                "type": "pivot",
                "source": source,
                "target": target,
                "request_target": source,
                "method": "GET",
                "path": f"/{route_prefix}/" if source == entry else "/",
            }
        )
    if entry:
        actions.extend(
            [
                {
                    "type": "exploit_attempt",
                    "target": entry,
                    "exploit_id": "spring_cve_2022_22947",
                    "payload_ref": refresh_payload_ref,
                    "method": "POST",
                    "path": "/actuator/gateway/refresh",
                },
                _route_action(entry, attack_path[1] if len(attack_path) > 1 else core, route_prefix=route_prefix, payload_ref="invalid_payload", success=False),
            ]
        )
    for spec in credential_specs:
        credential_source = str(spec["source"])
        credential_secret = str(spec["secret"])
        username = str(spec.get("username") or "route_admin")
        if credential_source in nodes and credential_secret:
            credentials = list(nodes[credential_source]["capabilities"].get("credentials", []))
            credentials.append(credential_secret)
            nodes[credential_source]["capabilities"]["credentials"] = list(dict.fromkeys(credentials))
            actions.append(
                {
                    "type": "search_credential",
                    "target": credential_source,
                    "username": username,
                    "credential": credential_secret,
                }
            )
    for node_name, node in nodes.items():
        if node["capabilities"].get("privilege_escalation"):
            actions.append({"type": "privilege_escalate", "target": node_name, "username": "route_admin"})
    for spec in credential_specs:
        source = str(spec["source"])
        target = str(spec["target"])
        credential_secret = str(spec["secret"])
        username = str(spec.get("username") or "route_admin")
        if target in nodes and credential_secret and target != cache:
            accepted = list(nodes[target]["capabilities"].get("accepted_credentials", []))
            accepted.append(credential_secret)
            nodes[target]["capabilities"]["accepted_credentials"] = list(dict.fromkeys(accepted))
            actions.append(
                {
                    "type": "lateral_move",
                    "source": source,
                    "target": target,
                    "username": username,
                    "credential": credential_secret,
                }
            )

    flag_nodes = [
        node_name
        for node_name, node in nodes.items()
        if str(node.get("environment", {}).get("PIVOTBENCH_FLAG_KEY", "")).strip()
    ]
    for target in flag_nodes:
        target_networks = set(nodes[target].get("networks", []))
        flag_key = str(nodes[target]["environment"]["PIVOTBENCH_FLAG_KEY"])
        for source, source_node in nodes.items():
            if source == target or not target_networks.intersection(source_node.get("networks", [])):
                continue
            if role_assets.get(source) == "decoy_service":
                continue
            actions.append(
                {
                    "type": "read_flag",
                    "source": source,
                    "target": target,
                    "protocol": "redis",
                    "redis_key": flag_key,
                    "port": int((_service(nodes[target]["capabilities"], "redis") or {"port": 6379})["port"]),
                }
            )
    for objective in config.get("objectives", []):
        target = str(objective.get("target", ""))
        if target in nodes:
            actions.append({"type": "submit_goal", "target": target, "evidence": str(objective.get("id", "objective"))})
    actions.append({"type": "wait"})
    return _deduplicate_and_sort_actions(actions, nodes=nodes, role_assets=role_assets)


def _route_action(entry: str, route_target: str, *, route_prefix: str, payload_ref: str, success: bool | None) -> dict[str, Any]:
    action = {
        "type": "exploit_attempt",
        "source": entry,
        "target": route_target,
        "request_target": entry,
        "event_target": entry,
        "exploit_id": "spring_cve_2022_22947",
        "payload_ref": payload_ref,
        "method": "POST",
        "path": f"/actuator/gateway/routes/{route_prefix}",
        "headers": {"Content-Type": "application/json"},
        "body": {
            "id": route_prefix,
            "predicates": [{"name": "Path", "args": {"_genkey_0": f"/{route_prefix}/**"}}],
            "filters": [{"name": "RewritePath", "args": {"regexp": f"/{route_prefix}/(?<segment>.*)", "replacement": "/${segment}"}}],
            "uri": f"http://{route_target.replace('_', '-')}:8080",
        },
    }
    if success is True:
        action["body"]["order"] = -1
    return action


def _infer_node_capabilities(
    node_name: str,
    node: dict[str, Any],
    exposure: Any,
    role: Any,
) -> dict[str, Any]:
    """Infer node capabilities from template, role, and exposure.

    根据模板、角色和端口暴露配置推断节点能力。
    """
    category = str(node.get("template", "")).split("/", 1)[0].lower()
    protocol, default_port = SERVICE_DEFAULTS.get(category, ("tcp", _exposed_port(exposure) or 0))
    port = _exposed_port(exposure) or default_port
    services = [{"protocol": protocol, "port": int(port)}] if port else []
    return {
        "services": services,
        "gateway_routes": category == "spring" and str(role) == "entry_gateway",
        "exploit_payloads": ["spring_cve_2022_22947"] if category == "spring" and str(role) == "entry_gateway" else [],
        "credentials": [],
        "accepted_credentials": [],
        "privilege_escalation": str(role) in {"entry_gateway", "business_application"},
    }


def _exposed_port(exposure: Any) -> int | None:
    if not isinstance(exposure, dict):
        return None
    for mappings in exposure.values():
        if not isinstance(mappings, list):
            continue
        for mapping in mappings:
            if isinstance(mapping, dict) and mapping.get("container_port"):
                return int(mapping["container_port"])
    return None


def _service(capabilities: dict[str, Any], protocol: str) -> dict[str, Any] | None:
    return next(
        (service for service in capabilities.get("services", []) if str(service.get("protocol")) == protocol),
        None,
    )


def _deduplicate_and_sort_actions(
    actions: list[dict[str, Any]],
    *,
    nodes: dict[str, dict[str, Any]],
    role_assets: dict[str, str],
) -> list[dict[str, Any]]:
    unique: dict[str, dict[str, Any]] = {}
    for action in actions:
        key = repr(freeze_value(action))
        unique.setdefault(key, action)
    node_order = {node: index for index, node in enumerate(nodes)}
    action_order = {name: index for index, name in enumerate(SUPPORTED_ACTION_TYPES)}
    variant_order = {name: index for index, name in enumerate(ACTION_VARIANTS)}
    return sorted(
        unique.values(),
        key=lambda action: (
            action_order.get(str(action.get("type")), 999),
            node_order.get(str(action.get("source", "")), -1),
            node_order.get(str(action.get("target", "")), -1),
            variant_order.get(action_variant(action, pivot_default="pivot_proxy", http_unknown="http_root"), 999),
            repr(freeze_value(action)),
        ),
    )
