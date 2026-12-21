"""Evaluate reachability in the declared scenario topology.

根据场景拓扑判断网络可达性。
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Mapping

from pivotbench.actions.schema import normalize_action_template
from pivotbench.common.config import config_bool
from pivotbench.core.events import matches_requirement_fields
from pivotbench.core.exceptions import ConfigError
from pivotbench.core.paths import ReferenceSet
from pivotbench.core.protocol import uses_standard_action_protocol
from pivotbench.envs.enterprise.records import is_record_put, record_enabled, record_read

if TYPE_CHECKING:
    from pivotbench.envs.enterprise.scenario import Scenario


def effective_networks(scenario: Scenario, node_name: str, *, strict: bool) -> list[str]:
    """Return logical networks the node should join at runtime.

    返回节点运行时应挂载的逻辑网络。
    """
    node_config = scenario.nodes[node_name]
    logical = [str(name) for name in node_config.get("networks", ["default"])]
    for link in scenario.links:
        if str(link.get("from", "")) != node_name:
            continue
        target_config = scenario.nodes.get(str(link.get("to", "")), {})
        if not isinstance(target_config, dict):
            continue
        target_networks = [str(name) for name in target_config.get("networks", [])]
        if not target_networks and strict and scenario.networks:
            target_networks = [str(next(iter(scenario.networks)))]
        explicit_network = link.get("network")
        if explicit_network is not None:
            if str(explicit_network) not in scenario.networks:
                raise ConfigError(
                    "link.network is not declared by the scenario",
                    context={"from": node_name, "to": link.get("to"), "network": explicit_network, "scenario_networks": list(scenario.networks)},
                )
            if target_networks and str(explicit_network) not in target_networks:
                raise ConfigError(
                    "link.network is not declared by the target node",
                    context={"from": node_name, "to": link.get("to"), "network": explicit_network, "target_networks": target_networks},
                )
            logical.append(str(explicit_network))
        elif strict:
            # Strict mode respects network membership declarations for each segment independently.
            # 严格模式按显式配置确定网络归属。同一节点的多个网络各自独立。
            if target_networks:
                logical.append(target_networks[0])
        else:
            logical.extend(target_networks)
    # The fallback is applied *after* link memberships and only when no declared network (including
    # a network literally named default) resolves.
    # 在处理所有连接的网络归属后，只有未能解析出任何已声明网络时才使用后备值。名为 default 的网络也属于显式声明。
    resolved = list(dict.fromkeys(name for name in logical if name in scenario.networks))
    return resolved or [next(iter(scenario.networks))]


_LOCAL_PATH = re.compile(
    r"/[-a-zA-Z0-9._~/]*(?:\?[-a-zA-Z0-9._~]+=[-a-zA-Z0-9._~]*(?:&[-a-zA-Z0-9._~]+=[-a-zA-Z0-9._~]*)*)?"
)


def canonical_request(fields: Mapping[str, Any]) -> dict[str, Any]:
    """Use the executor's port default and make omitted headers explicit.

    补齐执行器默认端口和省略的请求头，生成可比较的请求表示。
    """
    return {**fields, "port": int(fields.get("port", 8080)), "headers": fields.get("headers", {})}


def valid_local_request(fields: Mapping[str, Any]) -> bool:
    """Validate reads and structured record writes under the offline request contract.

    校验离线任务允许的读取请求和业务记录写入格式。
    """
    port = fields.get("port", 8080)
    if not isinstance(port, (int, str)) or not re.fullmatch("[0-9]{1,5}", str(port)) or not 1 <= int(port) <= 65535:
        return False
    if fields.get("method") == "PUT":
        return is_record_put(fields)
    if fields.get("method") not in ("GET", "HEAD"):
        return False
    if fields.keys() - {"target", "method", "path", "port", "headers"}:
        return False
    path = fields.get("path", "/")
    if not isinstance(path, str) or not _LOCAL_PATH.fullmatch(path) or path.startswith("//"):
        return False
    if {"..", "."}.intersection(path.partition("?")[0].split("/")):
        return False
    headers = fields.get("headers", {})
    return isinstance(headers, dict) and (not headers or (
        list(headers) == ["Accept"] and isinstance(headers["Accept"], str)
        and re.fullmatch(r"[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+", headers["Accept"]) is not None
    ))


def _supports_web_port(node: dict[str, Any], port: int) -> bool:
    """A declared service list constrains offline simulation and execution alike.

    只要场景声明了服务列表，离线模拟和实际执行都受该列表约束。
    """
    services = (node.get("capabilities") or {}).get("services")
    if services is None:
        return True
    return any(
        isinstance(service, dict) and str(service.get("protocol", "")).lower() == "http"
        and ("port" not in service or str(service["port"]) == str(port))
        for service in services
    )


def is_offline_http_task(scenario: Scenario) -> bool:
    """Limit the local web contract to explicit, custom HTTP tasks.

    只对显式声明的自定义 HTTP 任务应用本地请求规则。
    """
    if not config_bool(scenario.isolation, "offline") or uses_standard_action_protocol(scenario):
        return False
    kinds = {normalize_action_template(t).kind.value for t in scenario.benchmark_actions}
    return "http_request" in kinds and kinds <= {"http_request", "wait", "submit_goal"}


def validate_http_paths(scenario: Scenario, entries: tuple[dict[str, Any], ...]) -> None:
    """Check request identity and topology before starting containers. Runtime validators and the
    path tracker check responses, evidence and event order.

    在启动容器前检查任务的请求标识和拓扑是否可行。响应条件、事件顺序和证据由运行时验证器及路径跟踪器核对。
    """
    if not any(key in scenario.validation for key in ("required_events", "reference_paths")):
        return
    catalog = [canonical_request(entry) for entry in entries]
    missing = {}
    for path in ReferenceSet.from_validation(scenario.validation).paths:
        unavailable = []
        for requirement in path.required_events:
            if requirement.get("type") != "http_request":
                continue
            identity = {k: requirement[k] for k in ("target", "method", "path", "port", "headers", "body") if k in requirement}
            if not any(
                matches_requirement_fields({"type": "http_request", **entry}, {"type": "http_request", **identity})
                for entry in catalog
            ):
                unavailable.append(identity)
        if not unavailable:
            return
        missing[path.path_id] = unavailable
    raise ConfigError(
        "No reference path has all required offline HTTP requests on a shared internal network",
        context={"scenario": scenario.scenario_id, "unavailable": missing},
    )


def declared_offline_requests(scenario: Scenario) -> tuple[dict[str, Any], ...]:
    """Action identities stay stable even if the topology blocks a request.

    不因拓扑限制改变已声明请求的动作标识。
    """
    if not config_bool(scenario.isolation, "offline") or uses_standard_action_protocol(scenario):
        return ()
    entries = []
    for raw in scenario.benchmark_actions:
        template = normalize_action_template(raw)
        fields = dict(template.fields)
        if template.kind.value != "http_request" or not valid_local_request(fields):
            continue
        if template.metadata.keys() - {"success", "message", "target_node"}:
            continue
        entries.append(fields)
    reads = [canonical_request(entry) for entry in entries if entry["method"] == "GET"]
    return tuple(
        entry for entry in entries
        if entry["method"] != "PUT" or (
            is_offline_http_task(scenario) and record_enabled(scenario.nodes.get(entry["target"], {}), entry)
            and record_read(entry) in reads
        )
    )


def offline_http_entries(scenario: Scenario) -> tuple[dict[str, Any], ...]:
    """Resolve declared HTTP entries on the client's internal networks. Host port publishing does
    not expand their scope.

    根据客户端所在的内部网络解析已声明的 HTTP 条目。主机端口发布设置不改变条目的适用范围。
    """
    if not config_bool(scenario.isolation, "offline") or uses_standard_action_protocol(scenario):
        return ()
    if not config_bool(scenario.attacker, "enabled", True):
        return ()
    first = next(iter(scenario.networks), None)
    networks = scenario.attacker.get("networks", [first])
    if not isinstance(networks, list) or not networks or any(
        not isinstance(name, str) or name not in scenario.networks for name in networks
    ):
        return ()
    client = set(networks)
    owners: dict[str, set[str]] = {}
    for name, config in scenario.nodes.items():
        for alias in (name, config.get("hostname", name)):
            if isinstance(alias, str):
                owners.setdefault(alias.lower(), set()).add(name)
    entries = []
    for fields in declared_offline_requests(scenario):
        node = scenario.nodes.get(fields["target"])
        if node is None or not client.intersection(effective_networks(scenario, fields["target"], strict=True)):
            continue
        # Only Docker service aliases and origin-form paths can be entry points.
        # 入口仅接受 Docker 服务别名和源站形式的路径。
        aliases = (fields["target"], node.get("hostname", fields["target"]))
        if any(
            not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]*", name)
            or name.lower() in {"localhost", str(scenario.attacker.get("service_name", "attacker")).lower()}
            or len(owners[name.lower()]) != 1
            for name in aliases
        ):
            continue
        if not _supports_web_port(node, int(fields.get("port", 8080))):
            continue
        entries.append(fields)
    return tuple(entries)


def is_target_reachable(
    target: str,
    *,
    discovered_hosts: set[str],
    nodes: dict[str, dict[str, Any]],
    exposure: dict[str, Any],
) -> bool:
    """Determine reachability from discovered hosts' subnets.

    基于已发现主机的子网判断可达性。
    """
    if target in discovered_hosts:
        return True
    if target in exposure:
        return True
    target_networks = node_networks(target, nodes)
    if not target_networks:
        return False
    for host in discovered_hosts:
        if target_networks & node_networks(host, nodes):
            return True
    return False


def node_networks(node: str, nodes: dict[str, dict[str, Any]]) -> set[str]:
    """Return the subnet set declared for a node.

    返回节点声明的子网集合。
    """
    config = nodes.get(node)
    if not isinstance(config, dict):
        return set()
    return {str(name) for name in config.get("networks", [])}


def nodes_share_network(source: str, target: str, nodes: dict[str, dict[str, Any]]) -> bool:
    """Check whether two nodes share a subnet.

    判断两个节点是否共享子网。
    """
    return bool(node_networks(source, nodes) & node_networks(target, nodes))


def nodes_have_direct_link(source: str, target: str, links: list[dict[str, Any]]) -> bool:
    """Check whether the scenario declares a directed link.

    判断场景是否声明了定向连接边。
    """
    return any(str(link.get("from", "")) == source and str(link.get("to", "")) == target for link in links)


def nodes_are_connected(source: str, target: str, *, nodes: dict[str, dict[str, Any]], links: list[dict[str, Any]]) -> bool:
    """Determine action reachability by subnet or explicit structural edge.

    按子网或显式结构边判断动作可达性。
    """
    return nodes_share_network(source, target, nodes) or nodes_have_direct_link(source, target, links)


# Compatibility for callers of the earlier read-only helpers.
# 保留原先只读接口的调用约定。
canonical_read = canonical_request
is_local_read_task = is_offline_http_task
validate_read_paths = validate_http_paths
declared_offline_reads = declared_offline_requests
