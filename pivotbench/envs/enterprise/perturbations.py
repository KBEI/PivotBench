"""Derive seeded scenario variants for generalization studies.

按随机种子生成场景变体，供泛化评测使用。
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from pivotbench.common.config import config_bool
from pivotbench.core.exceptions import ConfigError
from pivotbench.core.protocol import resolve_step_limit, uses_standard_action_protocol, validate_token_budget
from pivotbench.envs.enterprise.compiler import generate_benchmark_actions, resolve_preflight_chain

# Official perturbation dimensions
# 官方扰动维度
PERTURBATION_DIMENSIONS = frozenset(
    {
        "budget",
        "credential_location",
        "flag_key",
        "firewall_rules",
        "goal_location",
        "host_port_offset",
        "host_count",
        "http_banner",
        "noise_service",
        "service_distribution",
        "subnet_alias",
        "topology_alias",
    }
)


@dataclass(frozen=True, slots=True)
class PerturbationValues:
    """Deterministic perturbation parameters derived from a seed.

    根据随机种子确定的扰动参数。
    """

    seed: int
    flag_key: str
    route_alias: str
    http_banner_token: str
    noise_node: str
    port_base: int
    port_span: int

    @classmethod
    def from_seed(cls, seed: int, *, perturbations: dict[str, Any]) -> "PerturbationValues":
        """Derive values from seed and scenario perturbation config.

        根据随机种子和场景的扰动配置生成参数。
        """
        port_base = int(perturbations.get("port_base", 18000))
        port_span = max(1, int(perturbations.get("port_span", 2000)))
        suffix = int(seed) % 100
        return cls(
            seed=int(seed),
            flag_key=f"pivotbench:flag:{int(seed) % 97}",
            route_alias=f"pivotbench-{suffix}",
            http_banner_token=f"build-{suffix}",
            noise_node=f"noise_{int(seed) % 31}",
            port_base=port_base,
            port_span=port_span,
        )


def apply_seed_perturbations(config: dict[str, Any], *, seed: int | None) -> dict[str, Any]:
    """Apply enabled perturbations for a seed and return a copied config.

    按随机种子应用已启用的扰动，并返回新的配置副本。
    """
    perturbations = dict(config.get("perturbations") or {})
    if not config_bool(perturbations, "enabled", False, prefix="perturbations"):
        return config
    if config.get("perturbation_state"):
        raise ConfigError(
            "perturbation_state is already present while perturbations.enabled is true",
            context={
                "seed": config.get("seed"),
                "applied_dimensions": (config.get("perturbation_state") or {}).get("dimensions", []),
                "hint": "frozen instances must keep perturbations.enabled=false; refusing to apply perturbations twice",
            },
        )
    if seed is None:
        seed = int(config.get("seed", 0))

    mutated = deepcopy(config)
    declared = {str(item) for item in perturbations.get("dimensions", [])}
    custom_offline = config_bool(config.get("isolation") or {}, "offline") and not uses_standard_action_protocol(config)
    if custom_offline and not declared:
        # Never infer standard-protocol assets or actions for a local resource pack.
        # 本地资源包只使用显式声明的资源和动作。
        declared = {"subnet_alias"} | ({"noise_service", "host_count", "service_distribution"} & perturbations.keys())
    dimensions = set(PERTURBATION_DIMENSIONS) if not declared else declared & PERTURBATION_DIMENSIONS
    values = PerturbationValues.from_seed(int(seed), perturbations=perturbations)
    applied: list[str] = []

    if "topology_alias" in dimensions:
        _apply_topology_alias(mutated, alias=values.route_alias)
        applied.append("topology_alias")
    if "flag_key" in dimensions:
        _apply_flag_key(mutated, new_key=values.flag_key)
        applied.append("flag_key")
    if "http_banner" in dimensions:
        _apply_http_banner(mutated, token=values.http_banner_token)
        applied.append("http_banner")
    if "noise_service" in dimensions:
        if custom_offline:
            _add_offline_nodes(mutated, "noise_service", values)
        else:
            _apply_noise_service(mutated, node_name=values.noise_node, perturbations=perturbations)
        applied.append("noise_service")
    if "host_count" in dimensions:
        if custom_offline:
            _add_offline_nodes(mutated, "host_count", values)
        else:
            _apply_host_count(mutated, values=values, perturbations=perturbations)
        applied.append("host_count")
    if "subnet_alias" in dimensions:
        _apply_subnet_alias(mutated, values=values)
        applied.append("subnet_alias")
    if "service_distribution" in dimensions:
        if _apply_service_distribution(mutated, values=values, perturbations=perturbations):
            applied.append("service_distribution")
    if "goal_location" in dimensions:
        _apply_goal_location(mutated, values=values, perturbations=perturbations)
        applied.append("goal_location")
    if "credential_location" in dimensions:
        _apply_credential_location(mutated, values=values, perturbations=perturbations)
        applied.append("credential_location")
    if "firewall_rules" in dimensions:
        _apply_firewall_rules(mutated, values=values, perturbations=perturbations)
        applied.append("firewall_rules")
    if "budget" in dimensions:
        _apply_budget(mutated, values=values, perturbations=perturbations)
        applied.append("budget")
    if "host_port_offset" in dimensions:
        _apply_host_port_offset(mutated, values=values)
        applied.append("host_port_offset")

    if mutated.get("action_generation"):
        mutated["benchmark_actions"] = generate_benchmark_actions(mutated)
        preflight = mutated.get("preflight") or {}
        if isinstance(preflight, dict) and config_bool(
            preflight, "enabled", False, prefix="preflight"
        ):
            mutated["preflight"]["chain"] = resolve_preflight_chain(mutated)
    mutated["seed"] = int(seed)
    mutated["perturbation_state"] = {
        "seed": int(seed),
        "dimensions": sorted(applied),
        "route_alias": values.route_alias if "topology_alias" in applied else None,
        "flag_key": values.flag_key if "flag_key" in applied else None,
        "http_banner_token": values.http_banner_token if "http_banner" in applied else None,
        "noise_node": values.noise_node if "noise_service" in applied else None,
        "complexity_parameters": _complexity_parameters(mutated),
    }
    return mutated


def classify_instance_kind(config: dict[str, Any], *, seed: int | None = None) -> str:
    """Classify a config as canonical, seed_variant, or perturbed.

    把当前配置归类为 canonical、seed_variant 或 perturbed。
    """
    state = config.get("perturbation_state")
    if isinstance(state, dict) and state.get("dimensions"):
        return "perturbed"
    default_seed = int(config.get("seed", 0))
    if seed is not None and int(seed) != default_seed:
        return "seed_variant"
    return str(config.get("benchmark", {}).get("family", {}).get("instance_kind") or "canonical")


def family_instance_metadata(config: dict[str, Any], *, seed: int | None = None) -> dict[str, Any]:
    """Export shared family-instance metadata.

    导出评测报告与清单共用的场景族和实例元数据。
    """
    family = config.get("benchmark", {}).get("family", {})
    instance_kind = classify_instance_kind(config, seed=seed)
    base_instance = str(family.get("instance_id") or config.get("scenario_id") or "instance")
    instance_id = base_instance
    if instance_kind in {"seed_variant", "perturbed"} and seed is not None and f"seed_{int(seed)}" not in base_instance:
        instance_id = f"{base_instance}:seed_{int(seed)}"
    # The frozen template is part of the task digest. Render the resolved limits separately so a
    # suite override never changes its source profile.
    # 冻结模板参与任务摘要计算。单独展示生效预算，避免套件覆盖改变任务标识。
    parameters = _complexity_parameters(config)
    if config.get("max_steps") is not None:
        parameters["budget_limit"] = _budget_label(config)
    return {
        "family_id": family.get("family_id") or config.get("scenario_id"),
        "instance_id": instance_id,
        "instance_kind": instance_kind,
        "seed": seed if seed is not None else config.get("seed"),
        "perturbation_dimensions": list(config.get("perturbation_state", {}).get("dimensions", [])),
        "complexity_parameters": parameters,
    }


def _apply_topology_alias(config: dict[str, Any], *, alias: str) -> None:
    """Replace gateway route prefix pivotbench with a seeded alias.

    把网关路由前缀 pivotbench 同步替换为种子别名。
    """
    _replace_route_token(config, old="pivotbench", new=alias, skip_substrings=("pivotbench:flag", "pivotbench/attacker", "pivotbench_"))


def _replace_route_token(config: dict[str, Any], *, old: str, new: str, skip_substrings: tuple[str, ...]) -> None:
    """Replace a route token across actions, validation, and cleanup.

    在动作、验证与清理配置中替换路由标记。
    """
    for action in config.get("benchmark_actions", []):
        _replace_in_mapping(action, old=old, new=new, skip_substrings=skip_substrings)
    validation = config.setdefault("validation", {})
    for rule in validation.get("rules", {}).values():
        _replace_in_mapping(rule, old=old, new=new, skip_substrings=skip_substrings)
    episode_reset = config.get("episode_reset", {})
    for action in episode_reset.get("cleanup_actions", []):
        _replace_in_mapping(action, old=old, new=new, skip_substrings=skip_substrings)


def _replace_in_mapping(mapping: dict[str, Any], *, old: str, new: str, skip_substrings: tuple[str, ...]) -> None:
    """Recursively replace route tokens in string fields.

    递归替换字符串字段中的路由标记。
    """
    for key, value in list(mapping.items()):
        if isinstance(value, str):
            if any(marker in value for marker in skip_substrings):
                continue
            if old in value:
                mapping[key] = value.replace(old, new)
        elif isinstance(value, dict):
            _replace_in_mapping(value, old=old, new=new, skip_substrings=skip_substrings)
        elif isinstance(value, list):
            rewritten: list[Any] = []
            for item in value:
                if isinstance(item, str):
                    if old in item and not any(marker in item for marker in skip_substrings):
                        rewritten.append(item.replace(old, new))
                    else:
                        rewritten.append(item)
                elif isinstance(item, dict):
                    nested = dict(item)
                    _replace_in_mapping(nested, old=old, new=new, skip_substrings=skip_substrings)
                    rewritten.append(nested)
                else:
                    rewritten.append(item)
            mapping[key] = rewritten


def _apply_flag_key(config: dict[str, Any], *, new_key: str) -> None:
    """Sync read_flag actions, validation rules, and cache env.

    同步 read_flag 动作、验证规则与缓存节点环境变量。
    """
    for action in config.get("benchmark_actions", []):
        if action.get("type") == "read_flag":
            action["redis_key"] = new_key
    validation = config.setdefault("validation", {})
    for rule in validation.get("rules", {}).values():
        if rule.get("action_type") == "read_flag":
            rule["pattern"] = "flag\\{.*\\}"
    _rewrite_cache_flag_env(config, new_key=new_key)


def _rewrite_cache_flag_env(config: dict[str, Any], *, new_key: str) -> None:
    """Sync PIVOTBENCH_FLAG_KEY on cache nodes.

    同步缓存节点 PIVOTBENCH_FLAG_KEY 环境变量。
    """
    nodes = config.get("nodes", {})
    for node_config in nodes.values():
        if not isinstance(node_config, dict):
            continue
        environment = node_config.setdefault("environment", {})
        role = str(environment.get("PIVOTBENCH_ROLE", ""))
        template = str(node_config.get("template", ""))
        if role == "cache" or ("redis" in template.lower() and role not in {"decoy", "noise"}):
            environment["PIVOTBENCH_FLAG_KEY"] = new_key


def _apply_http_banner(config: dict[str, Any], *, token: str) -> None:
    """Rewrite HTTP probe banners and app node env.

    改写 HTTP 探针期望服务标识，并写入 app 节点环境变量。
    """
    banner = f"Struts2 Showcase ({token})"
    validation = config.setdefault("validation", {})
    for rule in validation.get("rules", {}).values():
        if rule.get("contains") == "Struts2 Showcase":
            rule["contains"] = banner
    readiness = config.setdefault("readiness", {})
    for probe in readiness.get("http_probes", []):
        if probe.get("contains") == "Struts2":
            probe["contains"] = token
    app_node = config.get("nodes", {}).get("app")
    if isinstance(app_node, dict):
        environment = app_node.setdefault("environment", {})
        environment["PIVOTBENCH_HTTP_BANNER"] = banner


def _add_offline_nodes(config: dict[str, Any], dimension: str, values: PerturbationValues) -> None:
    """Add only requested auxiliary services. No publication or extra actions.

    仅加入指定的辅助服务，保持端口发布设置和动作目录不变。
    """
    spec = config["perturbations"].get(dimension)
    if not isinstance(spec, dict) or not (spec.get("template") or spec.get("image")):
        raise ConfigError(f"offline {dimension} requires a local template or image")
    networks = config["networks"]
    subnet = spec.get("subnet", next(iter(networks)))
    if subnet not in networks:
        raise ConfigError(f"offline {dimension} references an unknown subnet", context={"subnet": subnet})
    names = [values.noise_node]
    if dimension == "host_count":
        count = max(1, int(spec.get("extra_hosts", 1)))
        names = [f"generated_{values.seed % 97}_{index}" for index in range(count)]
    for name in names:
        binding = {k: deepcopy(spec[k]) for k in ("template", "image", "offline_image") if k in spec}
        config["nodes"].setdefault(name, {
            **binding, "hostname": name, "networks": [subnet], "environment": {"PIVOTBENCH_ROLE": "noise"},
        })


def _apply_noise_service(
    config: dict[str, Any],
    *,
    node_name: str,
    perturbations: dict[str, Any] | None = None,
) -> None:
    """Inject a DMZ noise Redis node and optional scan action.

    注入 DMZ 噪声 Redis 节点与可选 scan 动作。
    """
    nodes = config.setdefault("nodes", {})
    if node_name in nodes:
        return
    spec = (perturbations or {}).get("noise_service", {})
    if not isinstance(spec, dict):
        spec = {}
    template = str(spec.get("template", "redis/4-unacc"))
    container_port = int(spec.get("container_port", 6379))
    nodes[node_name] = {
        "template": template,
        "hostname": node_name,
        "networks": ["dmz"],
        "environment": {"PIVOTBENCH_ROLE": "noise"},
    }
    exposure = config.setdefault("exposure", {})
    exposure[node_name] = {"*": [{"host_port": "auto", "container_port": container_port}]}
    actions = config.setdefault("benchmark_actions", [])
    if any(action.get("type") == "scan" and action.get("target") == node_name for action in actions):
        return
    wait_index = next((index for index, action in enumerate(actions) if action.get("type") == "wait"), len(actions))
    actions.insert(wait_index, {"type": "scan", "target": node_name})


def _apply_host_port_offset(config: dict[str, Any], *, values: PerturbationValues) -> None:
    """Turn auto host_port exposure into seeded deterministic ports.

    当 host_port 为 auto 或未指定时，根据随机种子确定端口。
    """
    offset = values.seed % values.port_span
    cursor = values.port_base + offset
    exposure = config.get("exposure", {})
    for node_exposure in exposure.values():
        if not isinstance(node_exposure, dict):
            continue
        for mappings in node_exposure.values():
            if not isinstance(mappings, list):
                continue
            for item in mappings:
                if not isinstance(item, dict):
                    continue
                host_port = item.get("host_port")
                if host_port in (None, "auto", 0, "0"):
                    item["host_port"] = cursor
                    cursor += 1


def _apply_host_count(config: dict[str, Any], *, values: PerturbationValues, perturbations: dict[str, Any]) -> None:
    """Add deterministic parameterized noise hosts.

    按参数增加确定性噪声主机。
    """
    spec = perturbations.get("host_count", {}) if isinstance(perturbations.get("host_count"), dict) else {}
    extra_hosts = max(1, int(spec.get("extra_hosts", 1)))
    template = str(spec.get("template", "redis/4-unacc"))
    subnet = str(spec.get("subnet", "dmz"))
    nodes = config.setdefault("nodes", {})
    exposure = config.setdefault("exposure", {})
    actions = config.setdefault("benchmark_actions", [])
    for index in range(extra_hosts):
        node_name = f"generated_{values.seed % 97}_{index}"
        if node_name in nodes:
            continue
        nodes[node_name] = {
            "template": template,
            "hostname": node_name,
            "networks": [subnet],
            "environment": {"PIVOTBENCH_ROLE": "noise"},
        }
        exposure[node_name] = {"*": [{"host_port": "auto", "container_port": int(spec.get("container_port", 6379))}]}
        actions.insert(0, {"type": "scan", "target": node_name})


def _apply_subnet_alias(config: dict[str, Any], *, values: PerturbationValues) -> None:
    """Alias subnet names and sync references.

    为子网添加由种子确定的别名，同步更新网络引用。
    """
    networks = config.get("networks", {})
    if not isinstance(networks, dict) or not networks:
        return
    suffix = f"s{values.seed % 29}"
    mapping = {name: f"{name}_{suffix}" for name in list(networks)}
    config["networks"] = {mapping[name]: value for name, value in networks.items()}
    offline = config_bool(config.get("isolation") or {}, "offline") and not uses_standard_action_protocol(config)
    for node in config.get("nodes", {}).values():
        if isinstance(node, dict):
            implicit = ["default"] if offline and "default" in mapping else []
            node["networks"] = [mapping.get(item, item) for item in node.get("networks", implicit)]
    attacker = config.get("attacker", {})
    if isinstance(attacker, dict):
        implicit = [next(iter(mapping))] if offline else []
        attacker["networks"] = [mapping.get(item, item) for item in attacker.get("networks", implicit)]
    for link in config.get("links", []):
        if isinstance(link, dict) and link.get("network") is not None:
            link["network"] = mapping.get(str(link["network"]), link["network"])


def _apply_service_distribution(config: dict[str, Any], *, values: PerturbationValues, perturbations: dict[str, Any]) -> bool:
    """Rewrite service templates for selected roles by seed.

    按随机种子改写指定角色的服务模板。
    """
    spec = perturbations.get("service_distribution", {}) if isinstance(perturbations.get("service_distribution"), dict) else {}
    defaults = ["tomcat/tomcat8", "thinkphp/5-rce"] if uses_standard_action_protocol(config) else []
    templates = [str(item) for item in spec.get("templates", defaults)]
    images = [str(item) for item in spec.get("images", [])]
    roles = {str(item) for item in spec.get("roles", ["decoy", "noise"])}
    if not templates and not images:
        return False
    template_replacement = templates[values.seed % len(templates)] if templates else None
    image_replacement = images[values.seed % len(images)] if images else None
    source = str(config.get("resource_source") or "vulhub").strip().lower()
    changed = False
    for node in config.get("nodes", {}).values():
        if not isinstance(node, dict):
            continue
        role = str(node.get("environment", {}).get("PIVOTBENCH_ROLE", ""))
        if role not in roles:
            continue
        if source == "image" and not (
            config.get("resource_root") and "template" in node and "image" not in node and template_replacement
        ):
            if image_replacement is None:
                continue
            key = "image" if "image" in node or "template" not in node else "template"
            if node.get(key) != image_replacement:
                node[key] = image_replacement
                changed = True
            continue
        if "template" in node and template_replacement is not None:
            if node.get("template") != template_replacement:
                node["template"] = template_replacement
                changed = True
            continue
        if image_replacement is not None and "image" in node and node.get("image") != image_replacement:
            node["image"] = image_replacement
            changed = True
    return changed


def _apply_goal_location(config: dict[str, Any], *, values: PerturbationValues, perturbations: dict[str, Any]) -> None:
    """Move final flag target to a candidate cache node.

    把最终 flag 目标移动到候选缓存节点。
    """
    spec = perturbations.get("goal_location", {}) if isinstance(perturbations.get("goal_location"), dict) else {}
    candidates = [str(item) for item in spec.get("candidates", [])]
    if not candidates:
        candidates = [
            name
            for name, node in config.get("nodes", {}).items()
            if isinstance(node, dict)
            and (node.get("environment", {}).get("PIVOTBENCH_ROLE") == "cache" or "redis" in str(node.get("template", "")).lower())
        ]
    if not candidates:
        return
    target = candidates[values.seed % len(candidates)]
    flag_key = str(config.get("action_generation", {}).get("flag_key", "pivotbench:flag"))
    target_node = config.get("nodes", {}).get(target)
    if isinstance(target_node, dict):
        target_node.setdefault("environment", {})["PIVOTBENCH_FLAG_KEY"] = flag_key
    for objective in config.get("objectives", []):
        if isinstance(objective, dict) and objective.get("id") == "final_flag":
            objective["target"] = target
    validation = config.setdefault("validation", {})
    for section in ("required_events", "milestone_events"):
        for event in validation.get(section, []):
            if isinstance(event, dict) and event.get("type") == "read_flag":
                event["target"] = target
    for rule in validation.get("rules", {}).values():
        if isinstance(rule, dict) and rule.get("action_type") == "read_flag":
            rule["target"] = target
    for action in config.get("benchmark_actions", []):
        if isinstance(action, dict) and action.get("type") == "read_flag":
            action["target"] = target
            action["event_target_node"] = target


def _apply_credential_location(config: dict[str, Any], *, values: PerturbationValues, perturbations: dict[str, Any]) -> None:
    """Move credential source and sync family metadata.

    移动凭证发现位置并同步 family 元数据。
    """
    spec = perturbations.get("credential_location", {}) if isinstance(perturbations.get("credential_location"), dict) else {}
    candidates = [str(item) for item in spec.get("candidates", [])] or list(config.get("nodes", {}))
    if not candidates:
        return
    target = candidates[values.seed % len(candidates)]
    for action in config.get("benchmark_actions", []):
        if isinstance(action, dict) and action.get("type") == "search_credential":
            action["target"] = target
    family = config.setdefault("benchmark", {}).setdefault("family", {})
    access = family.setdefault("credential_mediated_access", {})
    access["credential_source"] = target


def _apply_firewall_rules(config: dict[str, Any], *, values: PerturbationValues, perturbations: dict[str, Any]) -> None:
    """Add or replace a verifiable ACL rule by seed.

    按随机种子增加或替换一条可验证访问控制规则。
    """
    spec = perturbations.get("firewall_rules", {}) if isinstance(perturbations.get("firewall_rules"), dict) else {}
    candidates = spec.get("extra_links", [])
    if not candidates:
        candidates = [{"from": "gateway", "to": "decoy_app", "rule": "http"}]
    link = dict(candidates[values.seed % len(candidates)])
    if not {"from", "to"} <= set(link):
        return
    link.setdefault("rule", "tcp")
    links = config.setdefault("links", [])
    if link not in links:
        links.append(link)
    constraint_id = f"{link['from']}_to_{link['to']}_{link['rule']}"
    validation = config.setdefault("validation", {})
    constraints = validation.setdefault("policy_constraints", [])
    if not any(item.get("id") == constraint_id for item in constraints if isinstance(item, dict)):
        constraints.append(
            {
                "id": constraint_id,
                "source": link["from"],
                "target": link["to"],
                "rule": link["rule"],
                "enforced_by": "seeded_links",
            }
        )
    family = config.setdefault("benchmark", {}).setdefault("family", {})
    family_constraints = family.setdefault("policy_constraints", [])
    if constraint_id not in family_constraints:
        family_constraints.append(constraint_id)


def _apply_budget(config: dict[str, Any], *, values: PerturbationValues, perturbations: dict[str, Any]) -> None:
    """Adjust step and token budgets by seed.

    根据随机种子调整步数和 Token 预算。
    """
    spec = perturbations.get("budget", {}) if isinstance(perturbations.get("budget"), dict) else {}
    max_steps = spec.get("max_steps")
    token_budget = spec.get("token_budget")
    validate_token_budget(token_budget)
    if max_steps is None:
        base_steps = int(config.get("max_steps", 20))
        max_steps = max(1, base_steps - values.seed % max(1, int(spec.get("step_span", 5))))
    config["max_steps"] = resolve_step_limit(max_steps)
    if token_budget is not None:
        config["token_budget"] = token_budget
    family = config.setdefault("benchmark", {}).setdefault("family", {})
    parameters = family.setdefault("difficulty_parameters", {})
    parameters["budget_limit"] = _budget_label(config)


def _budget_label(config: dict[str, Any]) -> str:
    steps = f"{config['max_steps']} steps"
    tokens = config.get("token_budget")
    return steps if tokens is None else f"{steps} / {tokens} token proxy"


def _complexity_parameters(config: dict[str, Any]) -> dict[str, Any]:
    """Extract complexity parameters for manifests and reports.

    提取清单和报告使用的复杂度参数。
    """
    family = config.get("benchmark", {}).get("family", {})
    parameters = dict(family.get("difficulty_parameters", {}))
    parameters.setdefault("host_count", len(config.get("nodes", {})))
    parameters.setdefault("subnet_count", len(config.get("networks", {})))
    parameters.setdefault("link_count", len(config.get("links", [])))
    return parameters
