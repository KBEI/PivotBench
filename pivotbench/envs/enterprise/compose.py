"""Combine node templates into the scenario's Compose configuration.

将各节点的资源模板组合为场景的 Compose 配置。
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
import hashlib
from pathlib import Path
import re
from typing import Any
from uuid import uuid4

from pivotbench.common.config import coerce_bool
from pivotbench.core.exceptions import ConfigError, EnvError
from pivotbench.envs.enterprise.reachability import effective_networks
from pivotbench.envs.enterprise.scenario import Scenario
from pivotbench.resources.integrity import choose_offline_image, verify_frozen_files

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

CACHE_INIT_SCRIPT = """#!/bin/sh
# 启动 Redis 并写入 benchmark 标记 | Start Redis and seed the benchmark marker
set -e
flag_key="${PIVOTBENCH_FLAG_KEY:-pivotbench:flag}"
flag_value="${PIVOTBENCH_FLAG:-flag{missing}}"
redis-server --save '' --appendonly no --daemonize yes
until redis-cli -p 6379 ping 2>/dev/null | grep -q PONG; do sleep 0.2; done
redis-cli -p 6379 SET "$flag_key" "$flag_value"
exec tail -f /dev/null
"""

_WINDOWS_DRIVE_PATH = re.compile(r"^[A-Za-z]:[\\/]")

# Offline templates describe ordinary containers. Copying a field must never activate host devices,
# daemon sockets or lifecycle hooks.
# 离线模板只描述普通容器。复制模板字段时不能引入主机设备、守护进程套接字或额外的生命周期操作。
_OFFLINE_SERVICE_FIELDS = frozenset({
    "image", "build", "pull_policy", "platform", "command", "entrypoint",
    "container_name", "hostname", "domainname", "environment", "env_file",
    "working_dir", "user", "healthcheck", "init", "read_only", "tty",
    "stdin_open", "restart", "stop_signal", "stop_grace_period", "labels",
    "ports", "expose", "networks", "volumes", "tmpfs", "shm_size", "cap_drop",
    "cpus", "cpu_count", "cpu_percent", "cpu_shares", "cpu_quota", "cpu_period",
    "cpuset", "mem_limit", "mem_reservation", "mem_swappiness", "memswap_limit",
    "pids_limit", "ulimits", "privileged",
})


def _is_windows_host_path(source: str) -> bool:
    return bool(_WINDOWS_DRIVE_PATH.match(source)) or source.startswith("\\\\")


def _is_host_volume_source(source: str) -> bool:
    return source.startswith((".", "/", "~")) or _is_windows_host_path(source)


def _split_short_volume(text: str) -> tuple[str, str, str]:
    """Split SOURCE:TARGET without treating a Windows drive colon as a separator.

    拆分卷映射的来源和目标，保留 Windows 盘符后的冒号。
    """
    start = 2 if _WINDOWS_DRIVE_PATH.match(text) else 0
    separator = text.find(":", start)
    if separator < 0:
        return text, "", ""
    return text[:separator], ":", text[separator + 1 :]


def _absolute_host_source(source: str, template_dir: Path) -> str:
    """Leave platform-absolute host paths intact and rebase relative sources.

    保留当前平台的绝对路径，仅为相对路径补上基准目录。
    """
    if _is_windows_host_path(source):
        return source
    path = Path(source).expanduser()
    if not path.is_absolute():
        path = template_dir / path
    return str(path.resolve())


class ComposeBuilder:
    """Synthesize an enterprise-network docker compose file.

    合成企业网络 docker Compose 文件。
    """

    def __init__(self, scenario: Scenario, output_root: str | Path = "runs/scenarios") -> None:
        """Initialize the synthesizer.

        初始化合成器。
        """
        if yaml is None:
            raise EnvError("PyYAML is required to synthesize compose files")
        self.scenario = scenario
        self.output_root = Path(output_root).expanduser().resolve()
        self.scanner = scenario.resources
        self.resource_adapter = self.scanner
        self.isolation = self._resolve_isolation_policy()
        self._service_ingress: dict[tuple[str, str], str] = {}
        self._network_names: dict[str, str] = {}
        self._container_identity = ""
        self.port_assignments: dict[str, dict[str, list[str]]] = {}
        self.node_services: dict[str, str] = {}
        self.node_service_map: dict[str, list[str]] = {}
        self._redis_cache_services: set[str] = set()
        self._synthesized: dict[str, Path] = {}
        self._host_port_cursor = 18000

    def _resolve_isolation_policy(self) -> dict[str, Any]:
        """Resolve the isolation policy for the selected resource source. Vulhub retains its
        original network semantics. Other sources default to strict isolation.

        确定当前资源来源适用的隔离策略。Vulhub 保留原有网络语义，其他来源默认采用严格隔离。
        """
        declared = dict(self.scenario.isolation or {})

        def flag(key: str, default: bool) -> bool:
            if key not in declared or declared[key] is None:
                return default
            return coerce_bool(declared[key], name=f"isolation.{key}")

        offline = flag("offline", False)
        strict = flag("strict", offline or self.scenario.resource_source != "vulhub")
        if "bind_host" in declared:
            raw_bind_host = declared.get("bind_host")
            if raw_bind_host in (None, "", False):
                bind_host = None
            elif isinstance(raw_bind_host, str):
                bind_host = raw_bind_host.strip() or None
            else:
                raise ConfigError(
                    "isolation.bind_host must be a string or null",
                    context={"value": raw_bind_host, "type": type(raw_bind_host).__name__},
                )
        else:
            bind_host = "127.0.0.1" if strict else None
        if "internal_networks" in declared:
            raw_internal = declared.get("internal_networks")
            internal_networks = (
                None
                if raw_internal is None
                else coerce_bool(raw_internal, name="isolation.internal_networks")
            )
        else:
            internal_networks = True if strict else None
        allow_host_mounts = flag("allow_host_mounts", not strict)
        allow_privileged = flag("allow_privileged", not strict)
        if offline:
            if not strict:
                raise ConfigError(
                    "isolation.offline requires strict isolation",
                    context={"strict": strict, "offline": offline},
                )
            if allow_privileged:
                raise ConfigError(
                    "isolation.offline cannot be combined with allow_privileged",
                    context={"allow_privileged": allow_privileged},
                )
            if allow_host_mounts:
                raise ConfigError("isolation.offline cannot be combined with allow_host_mounts")
            if internal_networks is False:
                raise ConfigError(
                    "isolation.offline requires internal networks",
                    context={"internal_networks": internal_networks},
                )
            internal_networks = True
        return {
            "strict": strict,
            "offline": offline,
            "allow_host_mounts": allow_host_mounts,
            "allow_privileged": allow_privileged,
            "bind_host": bind_host,
            "internal_networks": internal_networks,
        }

    def reserve_offline_run(self, requested: str) -> str:
        """Atomically claim a fresh Docker project directory for this environment.

        为当前环境原子地创建独立的 Docker 项目目录，避免并发运行时重用已有目录。
        """
        try:
            self._project_dir(requested).mkdir(parents=True, exist_ok=False)
            return requested
        except FileExistsError:
            # An existing directory may belong to a different live process.
            # 已存在的目录可能仍由另一个进程使用。
            run_id = f"{requested}_{uuid4().hex[:12]}"
            self._project_dir(run_id).mkdir(parents=True, exist_ok=False)
            return run_id

    @staticmethod
    def _prepare_offline_image(
        service: dict[str, Any], service_name: str, *, override: Any = None, single: bool = True,
    ) -> None:
        """Run only an explicit locally cached image. Never execute a build recipe.

        仅使用明确指定且已在本地缓存的镜像，不执行构建脚本。
        """
        unsupported = set(service).difference(_OFFLINE_SERVICE_FIELDS)
        if unsupported:
            raise ConfigError(
                "unsupported service options under offline isolation",
                context={"service": service_name, "fields": sorted(map(str, unsupported))},
            )
        image = choose_offline_image(service, service_name, override=override, single=single)
        if coerce_bool(service.pop("privileged", False), name="privileged"):
            raise ConfigError("offline isolation forbids privileged services")
        service.pop("build", None)
        service["image"] = image
        service["pull_policy"] = "never"

    def _enforce_service_isolation(
        self,
        service: dict[str, Any],
        *,
        node_name: str,
        service_name: str,
    ) -> None:
        """Reject host-capability escalation requested by an untrusted template.

        拒绝模板中超出容器隔离约束的主机权限请求。
        """
        if self.isolation.get("allow_privileged"):
            return
        violations: list[str] = []
        if service.get("privileged") is True:
            violations.append("privileged")
        for key in ("cap_add", "devices", "security_opt"):
            if service.get(key):
                violations.append(key)
        for key in ("pid", "ipc", "uts", "userns_mode", "cgroup", "cgroup_parent"):
            value = service.get(key)
            if value is None:
                continue
            if not isinstance(value, str) or value.strip().lower() not in {"", "private", "default"}:
                violations.append(key)
        build = service.get("build")
        if isinstance(build, Mapping):
            if str(build.get("network", "")).strip().lower() == "host":
                violations.append("build.network")
            if build.get("privileged"):
                violations.append("build.privileged")
            if build.get("security_opt"):
                violations.append("build.security_opt")
        if violations:
            raise ConfigError(
                "resource requests privileged host capabilities under strict isolation",
                context={
                    "node": node_name,
                    "service": service_name,
                    "violations": violations,
                    "hint": "use named volumes / non-privileged services, or opt in explicitly with isolation.allow_privileged: true in an authorized lab",
                },
            )

    def synthesize(self, *, run_id: str = "default") -> Path:
        """Generate the synthesized compose path; reuse cache for the same run_id to avoid port
        drift.

        生成合成后的 Compose 文件路径，相同 run_id 复用缓存避免端口漂移。
        """
        project_dir = self._project_dir(run_id)
        project_dir.mkdir(parents=True, exist_ok=True)
        output = project_dir / "docker-compose.generated.yml"
        if run_id in self._synthesized and not self.isolation["offline"] and not self.scenario.frozen_resources:
            compose = yaml.safe_load(output.read_text(encoding="utf-8")) or {}
            self._attach_cache_init_script(project_dir, compose)
            output.write_text(yaml.safe_dump(compose, allow_unicode=True, sort_keys=False, width=4096), encoding="utf-8")
            return output
        compose = self.build_compose(run_id=run_id)
        self._attach_cache_init_script(project_dir, compose)
        output.write_text(yaml.safe_dump(compose, allow_unicode=True, sort_keys=False, width=4096), encoding="utf-8")
        self._synthesized[run_id] = output
        return output

    def build_compose(self, *, run_id: str = "default") -> dict[str, Any]:
        """Build the synthesized compose dictionary.

        构建合成 Compose 字典。
        """
        if self.isolation.get("offline") and any(
            bool(value) for value in self.scenario.exposure.values()
        ):
            raise ConfigError(
                "offline isolation forbids host exposure because port publishing requires a non-internal ingress network",
                context={
                    "exposed_nodes": sorted(
                        node for node, value in self.scenario.exposure.items() if value
                    ),
                    "hint": "remove scenario exposure and use the attacker container, or explicitly set isolation.offline: false",
                },
            )
        self.port_assignments = {}
        self.node_services: dict[str, str] = {}
        self.node_service_map: dict[str, list[str]] = {}
        self._redis_cache_services = set()
        self._network_names = {}
        self._service_ingress = {}
        self._container_identity = hashlib.sha256(
            str(self._project_dir(run_id)).encode("utf-8")
        ).hexdigest()[:8]
        services: dict[str, Any] = {}
        volumes: dict[str, Any] = {}
        templates = {
            node_name: self.scanner.resolve_node(node_config)
            for node_name, node_config in self.scenario.nodes.items()
        }
        verify_frozen_files(self.scenario, templates)
        networks: dict[str, Any] = {}
        used_network_names: set[str] = set()
        for name, cfg in self.scenario.networks.items():
            actual_name = self._unique_name(self._network_name(name, run_id), used_network_names)
            self._network_names[name] = actual_name
            networks[actual_name] = self._network_definition(name, cfg)
        used_service_names: set[str] = set()
        attacker_config = self.scenario.attacker or {}
        if self.isolation["offline"] and not isinstance(attacker_config.get("enabled", True), bool):
            raise ConfigError("offline attacker.enabled must be a boolean")
        if attacker_config.get("enabled", True) is not False:
            used_service_names.add(str(attacker_config.get("service_name", "attacker")))
        # Group only selections from the same file. Generated names of dependencies may not be
        # known until later nodes have been visited.
        # 只合并来自同一文件的条目。部分依赖项的最终名称要等后续节点处理完才能确定。
        selections: dict[Path | str, list[tuple[Mapping[str, Any], dict[str, str], str]]] = {}
        for node_name, node_config in self.scenario.nodes.items():
            template = templates[node_name]
            template_dir = template.work_dir.resolve()
            template_compose = template.load_compose()
            template_volumes = template_compose.get("volumes", {}) or {}
            template_services = template_compose.get("services")
            if not isinstance(template_services, Mapping) or not template_services:
                raise EnvError(
                    "resource template requires a non-empty services mapping",
                    context={"node": node_name, "template": template.template_id},
                )
            original_to_generated: dict[str, str] = {}
            node_service_names: list[str] = []
            for service_name, service_config in template_services.items():
                new_name = self._unique_name(
                    self._service_name(node_name, service_name), used_service_names
                )
                service = deepcopy(service_config) if isinstance(service_config, dict) else {}
                service.pop("depends_on", None)
                # Topology, naming and network attachment are owned by the scenario. Never let a
                # template escape the project networks or attach containers to unrelated projects.
                # 拓扑、命名和网络归属由场景决定。模板不能将容器连接到其他项目的网络。
                for isolation_key in ("network_mode", "links", "external_links", "volumes_from"):
                    service.pop(isolation_key, None)
                self._enforce_service_isolation(service, node_name=node_name, service_name=service_name)
                if self.isolation["offline"]:
                    self._prepare_offline_image(
                        service, str(service_name), override=node_config.get("offline_image"),
                        single=len(template_services) == 1,
                    )
                service["container_name"] = (
                    f"{self.scenario.scenario_id}_{run_id}_{self._container_identity}_{new_name}"
                )
                hostname = str(node_config.get("hostname", node_name))
                service["hostname"] = hostname
                environment = self._merge_environment(service.get("environment", {}), node_config.get("environment", {}))
                environment.update(
                    self._offline_gateway_root_route_env(
                        node_name,
                        node_config,
                        environment,
                        template=template,
                        templates=templates,
                    )
                )
                service["environment"] = environment
                self._rewrite_build(service, template_dir)
                self._rewrite_env_file(service, template_dir)
                ports = self._exposed_ports(node_name, service_name, service.get("ports", []))
                if ports:
                    service["ports"] = ports
                else:
                    service.pop("ports", None)
                service_networks = self._service_networks(node_name, hostname, node_config, networks, run_id)
                if ports:
                    ingress_name = self._ensure_service_ingress(
                        node_name,
                        str(service_name),
                        run_id,
                        networks,
                        used_network_names,
                    )
                    if ingress_name is not None:
                        aliases = list(dict.fromkeys([node_name, hostname]))
                        service_networks[ingress_name] = {"aliases": aliases}
                service["networks"] = service_networks
                service["volumes"] = self._rewrite_volumes(
                    node_name,
                    service_name,
                    service.get("volumes", []),
                    volumes,
                    template_dir,
                    template_volumes,
                    # Keep shared named volumes shared inside a node, never across distinct nodes
                    # that reuse the same template.
                    # 同一节点内保留命名卷的共享关系。不同节点即使复用模板，也各自维护独立的卷。
                    unique_name=(node_service_names[0] if self.isolation["offline"] and node_service_names else new_name),
                )
                if not service["volumes"]:
                    service.pop("volumes", None)
                # The legacy cache initializer mounts a host file and replaces the service
                # entrypoint. Keep offline images self-contained.
                # 旧版缓存初始化会挂载主机文件并替换服务入口。离线镜像应能独立运行。
                if not self.isolation["offline"] and self._maybe_seed_cache_flag(
                    service,
                    node_name,
                    node_config,
                    template=template,
                    service_name=str(service_name),
                ):
                    self._redis_cache_services.add(new_name)
                services[new_name] = service
                original_to_generated[str(service_name)] = new_name
                node_service_names.append(new_name)
            if not node_service_names:
                raise EnvError(
                    "resource template produced no services",
                    context={"node": node_name, "template": template.template_id},
                )
            primary_requested = node_config.get("primary_service")
            primary = original_to_generated.get(str(primary_requested)) if primary_requested is not None else None
            if primary_requested is not None and primary is None and str(primary_requested) in node_service_names:
                primary = str(primary_requested)
            if primary_requested is not None and primary is None:
                raise ConfigError(
                    "primary_service does not match any generated service",
                    context={
                        "node": node_name,
                        "primary_service": primary_requested,
                        "available_services": node_service_names,
                    },
                )
            self.node_service_map[node_name] = node_service_names
            self.node_services[node_name] = primary or node_service_names[0]
            if self.isolation["offline"]:
                selections.setdefault(template.compose_file or node_name, []).append(
                    (template_services, original_to_generated, self.node_services[node_name])
                )
        for group in selections.values():
            names = {original: generated for _, mapping, _ in group for original, generated in mapping.items()}
            # Reusing the same template for replicas does not make them a single project. Keep
            # their dependency namespaces independent.
            # 复用同一模板的多个副本仍属于不同项目，需要各自独立的依赖命名空间。
            unique = len(names) == sum(len(mapping) for _, mapping, _ in group)
            for original, local, primary in group:
                self._bind_node_services(services, original, local, primary, names if unique else local)
        self._inject_attacker_service(services, networks, run_id)
        if self.isolation["offline"]:
            self._check_offline_aliases(services)
        return {"services": services, "networks": networks, "volumes": volumes}

    @staticmethod
    def _bind_node_services(
        services: dict[str, Any], template: Mapping[str, Any], local: dict[str, str], primary: str,
        names: dict[str, str],
    ) -> None:
        """Restore selected service names and startup order without adding any network.

        恢复选定的服务名和启动顺序，保持网络配置不变。
        """
        for original, generated in local.items():
            service = services[generated]
            if len(names) > 1:
                if generated != primary:
                    service["hostname"] = original
                for connection in service["networks"].values():
                    aliases = connection["aliases"] if generated == primary else []
                    connection["aliases"] = list(dict.fromkeys([*aliases, original]))
            dependencies = template[original].get("depends_on")
            if not dependencies:
                continue
            if not isinstance(dependencies, (dict, list)) or any(
                not isinstance(key, str) or key not in names or key == original for key in dependencies
            ):
                raise ConfigError(
                    "offline depends_on must reference selected sibling services",
                    context={"service": original, "selected": list(names)},
                )
            if isinstance(dependencies, dict):
                service["depends_on"] = {names[key]: deepcopy(value) for key, value in dependencies.items()}
            else:
                service["depends_on"] = [names[key] for key in dependencies]

    @staticmethod
    def _check_offline_aliases(services: Mapping[str, Any]) -> None:
        # Docker DNS names are case-insensitive. An ambiguous alias would let two different
        # containers provide evidence for the same task.
        # Docker DNS 名称不区分大小写。别名冲突会导致同一名称对应多个容器，无法区分证据来源。
        published: dict[str, list[tuple[str, str]]] = {}
        for name, service in services.items():
            networks = service["networks"]
            for network in networks:
                aliases = networks[network].get("aliases", []) if isinstance(networks, Mapping) else []
                published.setdefault(network, []).extend((alias.lower(), name) for alias in (name, *aliases))
        # A service on two networks sees both sets of names. An alias is safe to reuse only if no
        # service sees both instances.
        # 同时接入两个网络的服务能看到两边的名称。只有没有服务能同时看到这两个名称时，才可以重用别名。
        for visible in {tuple(service["networks"]) for service in services.values()}:
            owners: dict[str, str] = {}
            for network in visible:
                for alias, name in published[network]:
                    owner = owners.setdefault(alias, name)
                    if owner != name:
                        raise ConfigError(
                            "ambiguous offline service alias",
                            context={"alias": alias, "services": [owner, name], "networks": list(visible)},
                        )

    def _ensure_service_ingress(
        self,
        node_name: str,
        service_name: str,
        run_id: str,
        networks: dict[str, Any],
        used_network_names: set[str],
    ) -> str | None:
        """Give each published service a separate ingress network. Services on different segments
        must remain isolated even when they belong to the same node.

        为每个需要对外提供服务的容器分配独立的入口网络，避免不同服务因复用入口而互通。
        """
        if not self.isolation.get("strict"):
            return None
        if self.isolation.get("offline"):
            raise ConfigError(
                "offline isolation cannot create a host-exposed ingress network",
                context={"node": node_name, "service": service_name},
            )
        key = (node_name, service_name)
        existing = self._service_ingress.get(key)
        if existing is not None:
            return existing
        candidate = self._network_name(
            f"_pivotbench_ingress_{node_name}_{service_name}", run_id
        )
        ingress_name = self._unique_name(candidate, used_network_names)
        networks[ingress_name] = {
            "driver": "bridge",
            "internal": False,
            "driver_opts": {"com.docker.network.bridge.enable_icc": "false"},
        }
        self._service_ingress[key] = ingress_name
        return ingress_name

    def _offline_gateway_root_route_env(
        self,
        node_name: str,
        node_config: dict[str, Any],
        environment: dict[str, Any],
        *,
        template: Any | None = None,
        templates: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Inject an offline-reachable route for the gateway root path.

        为网关根路径注入离线可达路由。
        """
        role = str(node_config.get("role") or environment.get("PIVOTBENCH_ROLE", ""))
        capabilities = self._node_capabilities(node_config, template)
        # A role label on a custom offline image is descriptive. Gateway behavior requires an
        # explicit capability.
        # 自定义离线镜像的角色标签只作描述。是否支持特定网关功能取决于显式声明的能力。
        is_gateway = bool(capabilities.get("gateway_root_route")) or (
            not self.isolation["offline"] and "gateway" in role.lower()
        )
        if not is_gateway or "SPRING_CLOUD_GATEWAY_ROUTES_0_URI" in environment:
            return {}
        target = self._offline_root_route_target(node_name, templates=templates)
        if not target:
            return {}
        target_config = self.scenario.nodes.get(target, {})
        if not isinstance(target_config, dict):
            return {}
        host = str(target_config.get("hostname") or target)
        port = self._first_exposed_container_port(target) or 8080
        return {
            "SPRING_CLOUD_GATEWAY_ROUTES_0_ID": "index",
            "SPRING_CLOUD_GATEWAY_ROUTES_0_URI": f"http://{host}:{port}",
            "SPRING_CLOUD_GATEWAY_ROUTES_0_PREDICATES_0": "Path=/",
            "SPRING_CLOUD_GATEWAY_ROUTES_0_ORDER": "0",
        }

    def _offline_root_route_target(
        self,
        node_name: str,
        *,
        templates: dict[str, Any] | None = None,
    ) -> str | None:
        """Choose a local target for the gateway root path, preferring decoys.

        选择网关根路径的本地目标，优先诱饵。
        """
        linked_targets = [str(link.get("to")) for link in self.scenario.links if str(link.get("from")) == node_name]
        for target in linked_targets:
            target_config = self.scenario.nodes.get(target, {})
            target_template = (templates or {}).get(target)
            if isinstance(target_config, dict) and self._is_decoy_node(target_config, target_template):
                return target
        return linked_targets[0] if linked_targets else None

    def _is_decoy_node(self, node_config: dict[str, Any], template: Any | None = None) -> bool:
        """Determine whether a node is a decoy for offline root routing.

        判断节点是否是用于离线根路径的诱饵。
        """
        role = str(node_config.get("role", "")).lower()
        environment = node_config.get("environment", {})
        env_role = str(environment.get("PIVOTBENCH_ROLE", "")).lower() if isinstance(environment, dict) else ""
        capabilities = self._node_capabilities(node_config, template)
        return "decoy" in role or "decoy" in env_role or bool(capabilities.get("decoy"))

    def _node_capabilities(
        self,
        node_config: dict[str, Any],
        template: Any | None = None,
        *,
        service_name: str | None = None,
    ) -> dict[str, bool]:
        """Read template capabilities through a common interface. Each resource adapter interprets
        its own naming and directory conventions.

        通过统一的能力声明读取不同资源模板的特性。资源适配器负责解释模板的命名和目录约定。
        """
        caps: dict[str, bool] = {}
        raw = None
        if template is not None:
            lookup = getattr(template, "capabilities_for_service", None)
            raw = lookup(service_name) if callable(lookup) else getattr(template, "capabilities", None)
        if isinstance(raw, dict):
            for key in ("gateway_root_route", "cache", "decoy"):
                caps[key] = bool(raw.get(key))
        for field_name in ("capabilities", "capability_overrides"):
            overrides = node_config.get(field_name)
            if isinstance(overrides, dict):
                for key in ("gateway_root_route", "cache", "decoy"):
                    if key in overrides:
                        caps[key] = bool(overrides[key])
        return caps

    def _first_exposed_container_port(self, node_name: str) -> int | None:
        """Return the first scenario-declared container port for a node.

        返回节点第一个场景声明的容器端口。
        """
        exposure = self.scenario.exposure.get(node_name, {})
        if not isinstance(exposure, dict):
            return None
        service_exposure = exposure.get("*")
        if service_exposure is None:
            service_exposure = next(iter(exposure.values()), [])
        for item in service_exposure or []:
            if isinstance(item, dict) and item.get("container_port") is not None:
                return int(item["container_port"])
            text = str(item)
            return int(text.rsplit(":", 1)[-1])
        return None

    def _service_networks(
        self,
        node_name: str,
        hostname: str,
        node_config: dict[str, Any],
        networks: dict[str, Any],
        run_id: str,
    ) -> list[str] | dict[str, Any]:
        """Attach declared subnet networks and register aliases.

        按声明子网挂载运行时网络并注册别名。
        """
        resolved = []
        for name in effective_networks(self.scenario, node_name, strict=self.isolation["strict"]):
            actual_name = self._network_names.get(str(name))
            if actual_name is not None and actual_name in networks and actual_name not in resolved:
                resolved.append(actual_name)
        if not resolved:
            resolved = [next(iter(networks))]
        # Service names are rewritten to node__template_service; aliases keep logical
        # action/readiness names resolvable.
        # 服务名会被重写为 node__template_service；
        # 显式别名保证 action target / 就绪检查使用的逻辑节点名可解析。
        aliases = list(dict.fromkeys([node_name, hostname]))
        return {network: {"aliases": aliases} for network in resolved}

    def _network_definition(self, network_name: str, config: Any) -> dict[str, Any]:
        """Copy isolation-relevant network options while keeping project naming.

        复制与隔离有关的网络配置，同时保留项目的命名规则。
        """
        if config is None:
            config = {}
        if not isinstance(config, dict):
            raise ConfigError(
                "network configuration must be a mapping",
                context={"network": network_name, "type": type(config).__name__},
            )
        allowed = {
            "attachable", "driver", "driver_opts", "enable_ipv6", "internal",
            "ipam", "labels",
        }
        definition = {
            key: deepcopy(value)
            for key, value in config.items()
            if key in allowed and value is not None
        }
        definition.setdefault("driver", "bridge")
        driver = str(definition.get("driver", "bridge")).strip().lower()
        if (
            self.isolation.get("strict")
            and not self.isolation.get("allow_privileged")
            and driver != "bridge"
        ):
            raise ConfigError(
                "network driver is not allowed under strict isolation",
                context={
                    "network": network_name,
                    "driver": definition.get("driver"),
                    "hint": "use driver: bridge or opt in explicitly with isolation.allow_privileged: true",
                },
            )
        if "internal" not in definition and self.isolation.get("internal_networks") is not None:
            definition["internal"] = bool(self.isolation["internal_networks"])
        if self.isolation.get("offline"):
            if config.get("external"):
                raise ConfigError("offline isolation forbids external networks")
            if not coerce_bool(definition.get("internal", True), name=f"networks.{network_name}.internal"):
                raise ConfigError(
                    "offline isolation requires every scenario network to be internal",
                    context={"network": network_name},
                )
            if definition.get("driver_opts") or definition.get("attachable"):
                raise ConfigError("offline networks cannot use driver options or attachable mode")
            ipam = definition.get("ipam") or {}
            if not isinstance(ipam, dict) or ipam.get("driver", "default") != "default" or ipam.get("options"):
                raise ConfigError("offline networks require the default IPAM driver")
            definition["internal"] = True
        return definition

    def _inject_attacker_service(self, services: dict[str, Any], networks: dict[str, Any], run_id: str) -> None:
        """Inject the Kali attacker container.

        注入 Kali 攻击者容器。
        """
        attacker = self.scenario.attacker or {}
        if attacker.get("enabled", True) is False:
            return
        network_names = attacker.get("networks", [next(iter(self.scenario.networks))])
        if self.isolation["offline"] and (
            not isinstance(network_names, list) or not network_names
            or any(str(name) not in self._network_names for name in network_names)
        ):
            raise ConfigError("offline attacker.networks must list declared scenario networks")
        service_name = str(attacker.get("service_name", "attacker"))
        runtime_networks = []
        for name in network_names:
            actual_name = self._network_names.get(str(name))
            if actual_name is not None and actual_name in networks and actual_name not in runtime_networks:
                runtime_networks.append(actual_name)
        if not runtime_networks:
            runtime_networks = [next(iter(networks))]
        services[service_name] = {
            "image": str(attacker.get("image", "kalilinux/kali-rolling")),
            "container_name": (
                f"{self.scenario.scenario_id}_{run_id}_{self._container_identity}_{service_name}"
            ),
            "hostname": service_name,
            "networks": runtime_networks,
            "tty": True,
            "stdin_open": True,
            "working_dir": str(attacker.get("workdir", "/workspace")),
            "command": str(attacker.get("command", "sleep infinity")),
            "environment": dict(attacker.get("environment", {})),
        }
        if self.isolation["offline"]:
            self._prepare_offline_image(services[service_name], service_name)
        self.node_services[service_name] = service_name
        self.node_service_map[service_name] = [service_name]

    def _maybe_seed_cache_flag(
        self,
        service: dict[str, Any],
        node_name: str,
        node_config: dict[str, Any],
        *,
        template: Any | None = None,
        service_name: str | None = None,
    ) -> bool:
        """Declare benchmark marker environment variables for Redis cache nodes.

        为 Redis 缓存节点声明评测标记环境变量。
        """
        environment = self._merge_environment(service.get("environment", {}), node_config.get("environment", {}))
        capabilities = self._node_capabilities(node_config, template, service_name=service_name)
        # Only Redis-compatible templates receive the Redis initializer. Other cache nodes retain
        # their image entry point.
        # 仅对已声明兼容 Redis 的模板应用相应的初始化配置。通用缓存节点保留镜像自身的入口。
        if not capabilities.get("cache"):
            service["environment"] = environment
            return False
        flag_key = str(environment.get("PIVOTBENCH_FLAG_KEY", "pivotbench:flag"))
        flag_value = f"flag{{pivotbench_{self.scenario.scenario_id}_{self.scenario.seed}}}"
        environment["PIVOTBENCH_FLAG"] = flag_value
        environment["PIVOTBENCH_FLAG_KEY"] = flag_key
        service["environment"] = environment
        return True

    def _attach_cache_init_script(self, project_dir: Path, compose: dict[str, Any]) -> None:
        """Mount a cache init script to avoid compose mis-parsing complex commands.

        挂载缓存初始化脚本，避免 Compose 误解析复杂 command。
        """
        services = compose.get("services", {})
        cache_services = [
            service
            for name, service in services.items()
            if isinstance(service, dict) and name in self._redis_cache_services
        ]
        if not cache_services:
            return
        init_script = project_dir / "cache-init.sh"
        init_script.write_text(CACHE_INIT_SCRIPT, encoding="utf-8", newline="\n")
        init_script.chmod(0o755)
        # Use a relative path to avoid single-file mount failures with Docker Desktop on WSL.
        # 使用相对路径，避免 Docker Desktop 在 WSL 下按绝对路径挂载单个文件时失败。
        mount = "./cache-init.sh:/pivotbench/cache-init.sh:ro"
        for service in cache_services:
            service["entrypoint"] = ["/bin/sh", "/pivotbench/cache-init.sh"]
            service.pop("command", None)
            volumes = list(service.get("volumes", []))
            if mount not in volumes:
                volumes.append(mount)
            if volumes:
                service["volumes"] = volumes

    def _service_name(self, node_name: str, service_name: str) -> str:
        """Generate a conflict-free service name.

        生成无冲突服务名。
        """
        return f"{node_name}__{service_name}".replace("-", "_")

    def _project_dir(self, run_id: str) -> Path:
        root = self.output_root.expanduser().resolve()
        scenario_dir = (root / str(self.scenario.scenario_id)).resolve()
        if scenario_dir == root or root not in scenario_dir.parents:
            raise ConfigError(
                "scenario output directory escapes output_root",
                context={"output_root": str(root), "scenario_id": self.scenario.scenario_id},
            )
        project_dir = (scenario_dir / str(run_id)).resolve()
        if project_dir == scenario_dir or scenario_dir not in project_dir.parents:
            raise ConfigError(
                "run output directory escapes the scenario output directory",
                context={
                    "output_root": str(root),
                    "scenario_id": self.scenario.scenario_id,
                    "run_id": run_id,
                },
            )
        return project_dir

    @staticmethod
    def _unique_name(candidate: str, used: set[str]) -> str:
        """Keep historical names when unique and deterministically suffix collisions.

        名称唯一时保留原名，冲突时按固定规则追加后缀。
        """
        if candidate not in used:
            used.add(candidate)
            return candidate
        index = 2
        while f"{candidate}_{index}" in used:
            index += 1
        name = f"{candidate}_{index}"
        used.add(name)
        return name

    def _network_name(self, network_name: str, run_id: str) -> str:
        """Generate a runtime subnet name.

        生成运行时子网名。
        """
        return f"{self.scenario.scenario_id}_{run_id}_{network_name}".replace("-", "_")

    def _merge_environment(self, base: Any, override: dict[str, Any]) -> dict[str, Any]:
        """Merge environment variables.

        合并环境变量。
        """
        result: dict[str, Any] = {}
        if isinstance(base, dict):
            result.update(base)
        elif isinstance(base, list):
            for item in base:
                text = str(item)
                key, separator, value = text.partition("=")
                if key:
                    # Preserve Compose pass-through semantics for bare names.
                    # 只有变量名时，沿用 Compose 从外部环境传入变量值的规则。
                    result[key] = value if separator else None
        result.update(override)
        return result

    def _exposed_ports(self, node_name: str, service_name: str, original_ports: Any) -> list[str]:
        """Keep only scenario-declared ports, supporting auto host-port allocation.

        仅保留场景声明暴露的端口，支持自动分配宿主机端口。
        """
        exposed = self.scenario.exposure.get(node_name, {})
        if not isinstance(exposed, dict):
            return []
        service_exposure = exposed.get(service_name, exposed.get("*", []))
        if not service_exposure:
            return []
        rewritten: list[str] = []
        for item in service_exposure:
            mapping = self._resolve_port_mapping(item)
            normalized = self._normalize_port_mapping(mapping)
            self.port_assignments.setdefault(node_name, {}).setdefault(service_name, []).append(normalized)
            rewritten.append(mapping)
        return rewritten

    def _normalize_port_mapping(self, mapping: str) -> str:
        """Return the historical ``host:container`` record without bind-host prefix.

        返回不含绑定地址前缀的 host:container 端口映射。
        """
        separator = mapping.rfind(":")
        if separator < 0:
            return mapping
        container_port = mapping[separator + 1 :]
        if not container_port:
            return mapping
        host_part = mapping[:separator]
        host_port = host_part.rsplit(":", 1)[-1]
        return f"{host_port}:{container_port}"

    def _with_bind_host(self, host_port: Any, container_port: Any) -> str:
        host_text = str(host_port)
        container_text = str(container_port)
        bind_host = self.isolation.get("bind_host")
        if bind_host and ":" not in host_text:
            return f"{bind_host}:{host_text}:{container_text}"
        return f"{host_text}:{container_text}"

    def _resolve_port_mapping(self, item: Any) -> str:
        """Resolve a port mapping, supporting host_port=auto.

        解析端口映射，支持 host_port=auto。
        """
        if isinstance(item, dict):
            host_port = item.get("host_port", "auto")
            container_port = item.get("container_port")
            if container_port is None:
                raise ConfigError("exposure mapping requires container_port", context={"item": item})
            if host_port in (None, "auto", 0, "0"):
                host_port = self._allocate_host_port()
            return self._with_bind_host(host_port, container_port)
        text = str(item)
        if ":" not in text:
            return self._with_bind_host(self._allocate_host_port(), text)
        parts = text.split(":")
        if len(parts) == 2:
            return self._with_bind_host(parts[0], parts[1])
        return text

    def _allocate_host_port(self) -> int:
        """Obtain a free host port from a stable low-port range.

        从稳定低位区间获取空闲宿主机端口。
        """
        import errno
        import socket

        while self._host_port_cursor <= 60999:
            port = self._host_port_cursor
            self._host_port_cursor += 1
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                    sock.bind(("", port))
                    return port
            except OSError as exc:
                if exc.errno == errno.EADDRINUSE:
                    continue
                # Restricted sandboxes may forbid bind; still return a stable port for auditable
                # compose.
                # 沙箱可能禁止绑定端口。此时仍返回稳定的端口号，便于核对生成的 Compose 配置。
                return port
        raise EnvError("no free host port available", context={"port_range": "18000-60999"})

    def _rewrite_build(self, service: dict[str, Any], template_dir: Path) -> None:
        """Rewrite the build context to an absolute resource path.

        将构建上下文改写为资源目录的绝对路径。
        """
        build = service.get("build")
        if build is None:
            return
        if isinstance(build, str):
            resolved_context = (template_dir / build).resolve()
            self._check_host_file_access(resolved_context, kind="build context")
            service["build"] = {"context": str(resolved_context)}
        elif isinstance(build, dict):
            context = build.get("context", ".")
            build = dict(build)
            resolved_context = (template_dir / context).resolve()
            self._check_host_file_access(resolved_context, kind="build context")
            build["context"] = str(resolved_context)
            service["build"] = build

    def _resource_path_allowed(self, path: Path) -> bool:
        root = self.scenario.resource_root
        if not root.is_dir():
            root = root.parent
        try:
            path.resolve().relative_to(root.resolve())
            return True
        except ValueError:
            return False

    def _check_host_file_access(self, path: Path, *, kind: str) -> None:
        """Block host filesystem access outside the resource root in strict mode.

        严格模式下，主机文件访问范围限于资源根目录。
        """
        if self.isolation["offline"] and "$" in str(path):
            raise ConfigError(f"offline isolation requires a literal {kind} path")
        if self.isolation.get("allow_host_mounts") or not self.isolation.get("strict"):
            return
        if not self._resource_path_allowed(path):
            raise ConfigError(
                f"{kind} escapes the resource root under strict isolation",
                context={
                    "kind": kind,
                    "path": str(path),
                    "resource_root": str(self.scenario.resource_root),
                    "hint": "keep build/env inputs inside resource_root or opt in with isolation.allow_host_mounts: true",
                },
            )

    def _check_host_volume(self, source: str, *, node_name: str, service_name: str) -> None:
        if not self.isolation.get("allow_host_mounts"):
            raise ConfigError(
                "host bind mounts are disabled under strict isolation",
                context={
                    "node": node_name,
                    "service": service_name,
                    "source": source,
                    "hint": "use named volumes, or opt in explicitly with isolation.allow_host_mounts: true in an authorized lab",
                },
            )

    def _rewrite_env_file(self, service: dict[str, Any], template_dir: Path) -> None:
        """Rewrite env_file entries to absolute paths.

        重写 env_file 为绝对路径。
        """
        env_file = service.get("env_file")
        if env_file is None:
            return
        if isinstance(env_file, str):
            resolved = (template_dir / env_file).expanduser().resolve()
            self._check_host_file_access(resolved, kind="env_file")
            service["env_file"] = str(resolved)
        elif isinstance(env_file, dict):
            entry = deepcopy(env_file)
            raw_path = entry.get("path")
            if isinstance(raw_path, str):
                resolved = (template_dir / raw_path).expanduser().resolve()
                self._check_host_file_access(resolved, kind="env_file")
                entry["path"] = str(resolved)
            service["env_file"] = entry
        elif isinstance(env_file, list):
            rewritten: list[Any] = []
            for item in env_file:
                if isinstance(item, dict):
                    entry = deepcopy(item)
                    raw_path = entry.get("path")
                    if isinstance(raw_path, str):
                        resolved = (template_dir / raw_path).expanduser().resolve()
                        self._check_host_file_access(resolved, kind="env_file")
                        entry["path"] = str(resolved)
                    rewritten.append(entry)
                else:
                    resolved = (template_dir / str(item)).expanduser().resolve()
                    self._check_host_file_access(resolved, kind="env_file")
                    rewritten.append(str(resolved))
            service["env_file"] = rewritten

    def _rewrite_volumes(
        self,
        node_name: str,
        service_name: str,
        original_volumes: Any,
        volumes: dict[str, Any],
        template_dir: Path,
        template_named_volumes: dict[str, Any],
        unique_name: str | None = None,
    ) -> list[Any]:
        """Rewrite named volumes and relative bind mounts.

        重写命名卷和相对绑定挂载。
        """
        volume_prefix = unique_name or f"{node_name}__{service_name}".replace("-", "_")
        rewritten: list[Any] = []
        for item in original_volumes or []:
            if isinstance(item, dict):
                entry = deepcopy(item)
                source = entry.get("source")
                if self.isolation["offline"]:
                    if entry.get("type") not in {"volume", "tmpfs"} or "bind" in entry:
                        raise ConfigError("offline isolation permits only project volumes and tmpfs")
                    if source is not None and (
                        not isinstance(source, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", source)
                    ):
                        raise ConfigError("offline volume source must be a literal volume name")
                if isinstance(source, str):
                    volume_type = str(entry.get("type", "")).strip().lower()
                    if volume_type == "bind" or (
                        volume_type not in {"volume", "tmpfs"} and _is_host_volume_source(source)
                    ):
                        self._check_host_volume(source, node_name=node_name, service_name=service_name)
                        entry["source"] = _absolute_host_source(source, template_dir)
                    elif volume_type != "tmpfs":
                        new_source = f"{volume_prefix}__{source}"
                        volumes[new_source] = {}
                        entry["source"] = new_source
                rewritten.append(entry)
                continue
            text = str(item)
            source, sep, target = _split_short_volume(text)
            if self.isolation["offline"] and (
                "$" in text or (sep and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", source))
            ):
                raise ConfigError("offline isolation forbids host bind mounts and interpolated volume names")
            if not sep:
                rewritten.append(text)
                continue
            if _is_host_volume_source(source):
                self._check_host_volume(source, node_name=node_name, service_name=service_name)
                absolute = _absolute_host_source(source, template_dir)
                rewritten.append(f"{absolute}:{target}")
                continue
            new_source = f"{volume_prefix}__{source}"
            volumes[new_source] = {}
            rewritten.append(f"{new_source}:{target}")
        return rewritten
