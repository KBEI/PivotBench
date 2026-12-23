"""Load and validate scenario YAML and convert between scenario models and environment settings.

加载并校验场景 YAML，在场景模型和环境配置之间转换。
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pivotbench.actions.schema import validate_benchmark_actions
from pivotbench.scenario.sets import ScenarioSet, load_scenario_set, resolve_scenario_reference
from pivotbench.scenario.profiles import merge_scenario_config, prepare_document
from pivotbench.scenario.yaml_io import read_yaml
from pivotbench.common.config import coerce_bool, validate_config
from pivotbench.core.exceptions import ConfigError
from pivotbench.core.protocol import (
    DIGEST_CONFIG_KEY,
    FROZEN_MAX_STEPS_KEY,
    PROTOCOL_CONFIG_KEY,
    resolve_episode_seed,
    resolve_evaluation_protocol,
    resolve_step_limit,
    verify_evaluation_config_digest,
)
from pivotbench.envs.enterprise.compiler import expand_scenario_config
from pivotbench.resources import DEFAULT_RESOURCE_SOURCE, ResourceAdapter, template_source
from pivotbench.resources.base import COMMON_ROOT_FIELDS, LEGACY_ROOT_FIELD
from pivotbench.resources.project import bind_compose_project

if TYPE_CHECKING:
    from pivotbench.envs.enterprise.env import EnterpriseEnv


_RUNTIME_CONFIG_KEYS = frozenset(
    {
        "execution_backend", "dry_run", "start_containers", "run_id",
        "output_root", "verbose", "restart_each_episode", "worker_index",
        "vector_index", "validate_templates", "docker_startup_concurrency",
        "sequential_docker_startup", "startup_stagger_sec", "docker_startup_lock",
        "compose_command", "invalid_action_penalty",
    }
)


def _has_custom_resolver(adapter_cls: type[ResourceAdapter]) -> bool:
    """Check whether an adapter provides its own node resolver.

    检查资源适配器是否自行解析节点映射。
    """
    return any(
        "resolve_node" in base.__dict__
        for base in adapter_cls.__mro__
        if base not in (ResourceAdapter, object)
    )


@dataclass(slots=True)
class Scenario:
    """Enterprise network scenario configuration.

    企业网络场景配置。
    """

    scenario_id: str
    resource_root: Path
    nodes: dict[str, dict[str, Any]]
    networks: dict[str, dict[str, Any]] = field(default_factory=dict)
    links: list[dict[str, Any]] = field(default_factory=list)
    exposure: dict[str, Any] = field(default_factory=dict)
    network_policy: dict[str, Any] = field(default_factory=dict)
    objectives: list[dict[str, Any]] = field(default_factory=list)
    validation: dict[str, Any] = field(default_factory=dict)
    benchmark_actions: list[dict[str, Any]] = field(default_factory=list)
    action_generation: dict[str, Any] = field(default_factory=dict)
    rewards: dict[str, Any] = field(default_factory=dict)
    perturbations: dict[str, Any] = field(default_factory=dict)
    attacker: dict[str, Any] = field(default_factory=dict)
    episode_reset: dict[str, Any] = field(default_factory=dict)
    readiness: dict[str, Any] = field(default_factory=dict)
    preflight: dict[str, Any] = field(default_factory=dict)
    seed: int = 0
    max_steps: int | None = None
    perturbation_state: dict[str, Any] = field(default_factory=dict)
    evaluation_protocol: dict[str, Any] = field(default_factory=dict)
    evaluation_config_digest: str | None = None
    benchmark: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    defense: dict[str, Any] = field(default_factory=dict)
    isolation: dict[str, Any] = field(default_factory=dict)
    open_tool: dict[str, Any] = field(default_factory=dict)
    strict_rl_action_semantics: bool | None = None
    token_budget: int | None = None
    startup_timeout: float = 30.0
    resource_source: str = DEFAULT_RESOURCE_SOURCE
    # Opaque, source-specific top-level options for custom adapters.
    # 为自定义适配器保留特定资源来源的顶层选项。
    resource_options: dict[str, Any] = field(default_factory=dict)
    # Scenario files omit the default. Preserve their serialized shape.
    # 场景文件省略默认值。序列化时保持原有字段结构。
    _source_declared: bool = field(default=False, repr=False, compare=False, kw_only=True)
    # Set only when a caller loads a frozen instance with a shorter runtime cap.
    # 仅在加载冻结实例并缩短运行步数上限时设置此字段。
    frozen_max_steps: int | None = field(default=None, kw_only=True)
    frozen_resources: dict[str, Any] = field(default_factory=dict, kw_only=True)

    @property
    def resources(self) -> ResourceAdapter:
        """Return the selected resource adapter for this scenario.

        返回当前场景使用的资源适配器。
        """
        adapter_cls = template_source(self.resource_source)
        if self.resource_options:
            return adapter_cls(self.resource_root, options=self.resource_options)
        return adapter_cls(self.resource_root)

    @classmethod
    def from_dict(
        cls, data: dict[str, Any], *, base_dir: str | Path = ".",
        scenario_set_root: str | Path | ScenarioSet | None = None,
    ) -> Scenario:
        """Create and validate a scenario from a dictionary.

        从字典创建并校验场景。
        """
        if not isinstance(data, dict):
            raise ConfigError("scenario config must be a mapping")
        if "resource_source" in data and "profile" in data:
            template_source(data["resource_source"])
        data = expand_scenario_config(data, base_dir=str(base_dir), scenario_set_root=scenario_set_root)
        source_declared = "resource_source" in data
        source = template_source(data.get("resource_source", DEFAULT_RESOURCE_SOURCE))
        # Direct construction (without ScenarioLoader) also accepts unbound logical nodes. Never
        # reinterpret a materialized or frozen scenario.
        # 直接构造场景时允许使用未绑定的逻辑节点。已展开或冻结的场景不应再次解析。
        if (data.get("resource_root") and DIGEST_CONFIG_KEY not in data
                and "frozen_resources" not in data and isinstance(data.get("nodes"), dict)
                and any(isinstance(node, dict) and source.node_reference(node) is None
                        for node in data["nodes"].values())):
            data, _ = bind_compose_project(
                data, base_dir=Path(base_dir), requested=source.source_id, root_override=None,
            )
        validation = data.get("validation", {})
        if not isinstance(validation, dict):
            raise ConfigError("validation must be a mapping")
        if any(key in validation for key in (
            "required_events", "reference_paths", "event_order", "allow_goal_only_success",
        )):
            from pivotbench.core.paths import ReferenceSet
            try:
                ReferenceSet.from_validation(validation)
            except ValueError as exc:
                raise ConfigError(str(exc), context={"scenario_id": data.get("scenario_id")}) from exc
        scenario_id = data.get("scenario_id")
        if not isinstance(scenario_id, str) or not scenario_id or scenario_id != scenario_id.strip():
            raise ConfigError("scenario_id is required")
        seed = data.get("seed", 0)
        if type(seed) is not int:
            raise ConfigError("seed must be an integer")
        nodes = data.get("nodes", {})
        if not isinstance(nodes, dict) or not nodes:
            raise ConfigError("nodes must be a non-empty mapping")
        networks = data.get("networks", {"default": {}})
        if isinstance(networks, list):
            networks = {str(name): {} for name in networks}
        if not isinstance(networks, dict) or not networks:
            raise ConfigError("networks must be a non-empty mapping")
        for node_name, node_config in nodes.items():
            if not isinstance(node_config, dict):
                raise ConfigError("node config must be a mapping", context={"node": node_name})
            if source.node_reference(node_config) is None and not _has_custom_resolver(source):
                raise ConfigError(
                    "node.template or node.image is required",
                    context={"node": node_name, "resource_source": source.source_id},
                )
            for network_name in node_config.get("networks", []):
                if network_name not in networks:
                    raise ConfigError("node references unknown network", context={"node": node_name, "network": network_name})
        raw_benchmark_actions = data.get("benchmark_actions", [])
        validate_benchmark_actions(raw_benchmark_actions)
        benchmark_actions = list(raw_benchmark_actions)
        handled_fields = (
            set(cls.__dataclass_fields__)
            | set(source.root_fields)
            | set(COMMON_ROOT_FIELDS)
            | set(_RUNTIME_CONFIG_KEYS)
            | {"resource_source", "profile", "instance"}
        )
        resource_options = {
            str(key): deepcopy(value)
            for key, value in data.items()
            if key not in handled_fields
        }
        resolved_root = source.resolve_root(data, base_dir)
        if not source.emit_root and source.uses_files(data):
            # A generated inline template may still depend on local files.
            # 自动生成的内联模板仍可能依赖本地文件。
            resource_options["resource_root"] = str(resolved_root)
            nodes = source.inline_nodes_with_root(data)
        raw_open_tool = data.get("open_tool", {}) or {}
        if not isinstance(raw_open_tool, dict):
            raise ConfigError("open_tool must be a mapping")
        raw_strict_rl = data.get("strict_rl_action_semantics")
        strict_rl = (
            None
            if raw_strict_rl is None
            else coerce_bool(raw_strict_rl, name="strict_rl_action_semantics")
        )
        resolved_protocol = resolve_evaluation_protocol(data)
        raw_perturbation_state = data.get("perturbation_state") or {}
        if not isinstance(raw_perturbation_state, dict):
            raise ConfigError("perturbation_state must be a mapping")
        raw_digest = data.get(DIGEST_CONFIG_KEY)
        if raw_digest is not None and not isinstance(raw_digest, str):
            raise ConfigError("evaluation_config_digest must be a string")
        # Also check in-memory frozen definitions passed directly to an environment.
        # 直接传入环境的内存中冻结配置也要经过校验。
        verify_evaluation_config_digest(data)
        if "frozen_resources" in data and (
            not raw_digest or not isinstance(data["frozen_resources"], dict) or not data["frozen_resources"]
        ):
            raise ConfigError("frozen_resources requires a nonempty mapping and an evaluation digest")
        max_steps = data.get("max_steps")
        if max_steps is not None:
            max_steps = resolve_step_limit(max_steps)
        scenario = cls(
            scenario_id=scenario_id,
            resource_source=source.source_id,
            _source_declared=source_declared,
            resource_root=resolved_root,
            resource_options=resource_options,
            nodes=nodes,
            networks=networks,
            links=list(data.get("links", [])),
            exposure=dict(data.get("exposure", {})),
            network_policy=dict(data.get("network_policy", {})),
            objectives=list(data.get("objectives", [])),
            validation=dict(data.get("validation", {})),
            benchmark_actions=benchmark_actions,
            action_generation=dict(data.get("action_generation", {})),
            rewards=dict(data.get("rewards", {})),
            perturbations=dict(data.get("perturbations", {})),
            attacker=dict(data.get("attacker", {})),
            episode_reset=dict(data.get("episode_reset", {})),
            readiness=dict(data.get("readiness", {})),
            preflight=dict(data.get("preflight", {})),
            seed=seed,
            max_steps=max_steps,
            frozen_max_steps=data.get(FROZEN_MAX_STEPS_KEY),
            frozen_resources=deepcopy(data.get("frozen_resources", {})),
            perturbation_state=dict(raw_perturbation_state),
            evaluation_protocol=resolved_protocol,
            evaluation_config_digest=raw_digest,
            benchmark=dict(data.get("benchmark", {})),
            metadata=dict(data.get("metadata", {})),
            defense=dict(data.get("defense", {})),
            isolation=dict(data.get("isolation", {})),
            open_tool=dict(raw_open_tool),
            strict_rl_action_semantics=strict_rl,
            token_budget=data.get("token_budget"),
            startup_timeout=float(data.get("startup_timeout", 30.0)),
        )
        if scenario.frozen_resources:
            from pivotbench.resources.integrity import verify_frozen_files

            verify_frozen_files(scenario)
        return scenario


class ScenarioLoader:
    """Enterprise network scenario loader and validator.

    企业网络场景加载与校验器。
    """

    def __init__(
        self, scenarios_root: str | Path | None = None, *,
        scenario_set_root: str | Path | ScenarioSet | None = None,
    ) -> None:
        self._scenarios_root = Path(scenarios_root).expanduser().resolve() if scenarios_root is not None else None
        self.scenario_set_root = scenario_set_root

    @property
    def scenarios_root(self) -> Path:
        """Delay scenario set lookup until a name actually needs resolving.

        仅在需要按名称查找场景时解析场景集根目录。
        """
        return self._scenarios_root or load_scenario_set(self.scenario_set_root).directory("scenarios")

    def _scenario_path(self, name: str) -> Path:
        if self._scenarios_root is not None:
            return self._scenarios_root / f"{name}.yaml"
        return load_scenario_set(self.scenario_set_root).scenario_path(name)

    def load(
        self,
        scenario_id: str,
        *,
        base_dir: str | Path | None = None,
        validate_templates: bool = True,
        resource_source: str | None = None,
        resource_overrides: Mapping[str, Any] | None = None,
        overrides: Mapping[str, Any] | None = None,
    ) -> Scenario:
        """Load a scenario by scenario ID.

        按场景 ID 加载场景。
        """
        path = self._scenario_path(scenario_id)
        return self.load_file(path, base_dir=base_dir, validate_templates=validate_templates,
                              resource_source=resource_source, resource_overrides=resource_overrides,
                              overrides=overrides)

    def _read_document(self, path: Path) -> tuple[dict[str, Any], ScenarioSet | None]:
        raw = read_yaml(path)
        validate_config(raw)
        if "resource_source" in raw:
            # Reject an invalid explicit source before consulting any profile.
            # 在查询模板前，先检查显式指定的资源来源是否有效。
            template_source(raw["resource_source"])
        return prepare_document(raw, path, self.scenario_set_root)

    def load_file(
        self,
        path: str | Path,
        *,
        base_dir: str | Path | None = None,
        validate_templates: bool = True,
        resource_source: str | None = None,
        resource_overrides: Mapping[str, Any] | None = None,
        overrides: Mapping[str, Any] | None = None,
    ) -> Scenario:
        """Load a scenario from YAML and validate it when requested.

        从 YAML 文件加载并按需校验场景。
        """
        scenario_path = Path(path).expanduser().resolve()
        if not scenario_path.exists():
            raise ConfigError("scenario file does not exist", context={"path": str(scenario_path)})
        raw, owner = self._read_document(scenario_path)
        return self._from_document(
            scenario_path, raw, owner, base_dir=base_dir, validate_templates=validate_templates,
            resource_source=resource_source, resource_overrides=resource_overrides, overrides=overrides,
        )

    def _from_document(
        self, scenario_path: Path, raw: dict[str, Any], owner: ScenarioSet | None, *,
        base_dir: str | Path | None = None, validate_templates: bool,
        resource_source: str | None, resource_overrides: Mapping[str, Any] | None,
        overrides: Mapping[str, Any] | None,
    ) -> Scenario:
        """Build a scenario from the source document and overrides for this run.

        根据场景文档和本次运行的覆盖项构造场景。
        """
        if not isinstance(raw, dict):
            raise ConfigError("scenario config must be a mapping", context={"path": str(scenario_path)})
        data = dict(raw)
        if overrides:
            # Evaluation/scenario overrides are merged before protocol resolution and
            # profile/perturbation processing. resource_source and root fields are resolved
            # separately below.
            # 先合并评测与场景覆盖项，再解析协议、展开配置模板并应用扰动。资源来源和根目录单独解析。
            scenario_overrides = {
                str(key): value for key, value in overrides.items()
                if key != "resource_source" and not (key in {"max_steps", "seed"} and value is None)
            }
            if scenario_overrides:
                data = merge_scenario_config(data, scenario_overrides)
                if scenario_overrides.get("exposure") == {}:
                    # An explicit empty publication map must remove every port.
                    # 显式指定空端口映射表示取消全部端口发布。
                    data["exposure"] = {}
        declared_name = data.get("resource_source")
        if DIGEST_CONFIG_KEY not in raw and "frozen_resources" not in raw:
            data, resource_source = bind_compose_project(
                data, base_dir=Path(base_dir or scenario_path.parent), requested=resource_source,
                root_override=(resource_overrides or {}).get("resource_root"),
            )
        if resource_source is None and declared_name is None:
            source = template_source(DEFAULT_RESOURCE_SOURCE)
        elif resource_source is None:
            source = template_source(declared_name)
        else:
            source = template_source(resource_source)
            if declared_name is not None:
                declared = template_source(declared_name)
                if declared.source_id != source.source_id:
                    # A deliberate source + root pair replaces the full resource binding. Never
                    # reinterpret the old root, or a frozen task.
                    # 同时指定来源和根目录时，整体替换资源绑定，避免沿用原根目录或重新解释冻结任务。
                    replacement = any(
                        isinstance(value, (str, Path)) and str(value).strip()
                        for key, value in (resource_overrides or {}).items()
                        if key in source.root_fields
                    )
                    if not replacement or DIGEST_CONFIG_KEY in raw or "frozen_resources" in raw:
                        raise ConfigError("Conflicting resource_source in scenario and loader")
                    for key in declared.root_fields:
                        data.pop(key, None)
                    data["resource_source"] = source.source_id
            elif source.source_id != DEFAULT_RESOURCE_SOURCE:
                data["resource_source"] = source.source_id
        if resource_overrides:
            all_root_fields = set(COMMON_ROOT_FIELDS) | set(source.root_fields)
            override_roots = set(resource_overrides).intersection(all_root_fields)
            if override_roots:
                # An explicit root override replaces every competing root key in the scenario,
                # including provider-specific aliases.
                # 显式覆盖根目录时，同时替换场景内其他等效的根目录字段，包括适配器定义的别名。
                for key in all_root_fields - set(resource_overrides):
                    data.pop(key, None)
            data.update(resource_overrides)
        if FROZEN_MAX_STEPS_KEY in data:
            raise ConfigError("frozen_max_steps is reserved for runtime use")
        if "scenario_max_steps" in data:
            raise ConfigError("scenario_max_steps is reserved for runtime use")
        if DIGEST_CONFIG_KEY in raw:
            if data.get(DIGEST_CONFIG_KEY) != raw[DIGEST_CONFIG_KEY]:
                raise ConfigError("cannot override a frozen evaluation_config_digest")
            data["seed"] = resolve_episode_seed(raw, data.get("seed"))
            # Keep the stored budget available for digest and upper-bound checks even if a caller
            # supplies a different execution cap.
            # 保留原始预算以核对摘要和上限，运行时可以另行缩短预算。
            cap = data.get("max_steps")
            if cap is None:
                data["max_steps"] = raw.get("max_steps")
            elif type(cap) is not int or cap != raw.get("max_steps"):
                data[FROZEN_MAX_STEPS_KEY] = raw.get("max_steps")
        if declared_name is None and source.source_id != DEFAULT_RESOURCE_SOURCE and "resource_source" not in data:
            data["resource_source"] = source.source_id
        if "resource_source" in data:
            declared = template_source(data["resource_source"])
            if declared.source_id != source.source_id:
                raise ConfigError("Conflicting resource_source in scenario and loader")
        explicit_root = any(
            key != LEGACY_ROOT_FIELD and data.get(key) is not None
            for key in COMMON_ROOT_FIELDS
        )
        if base_dir is None and explicit_root:
            # Explicit generic roots are relative to the scenario file. Legacy inputs retain the
            # provider's checkout discovery rules.
            # 显式指定的通用根目录相对于场景文件解析。旧输入仍按资源提供方的规则查找本地目录。
            resolved_base = scenario_path.parent
        else:
            resolved_base = source.resolve_base_dir(scenario_path, explicit=base_dir)
        scenario = Scenario.from_dict(data, base_dir=resolved_base, scenario_set_root=owner or self.scenario_set_root)
        if validate_templates:
            self.validate_templates(scenario)
        return scenario

    def validate_templates(self, scenario: Scenario) -> None:
        """Validate that every node's resource template resolves.

        校验每个节点引用的资源模板可解析。
        """
        adapter = scenario.resources
        for node_name, node_config in scenario.nodes.items():
            try:
                adapter.resolve_node(node_config)
            except Exception as exc:
                raise ConfigError(
                    "node references missing resource template",
                    context={
                        "node": node_name,
                        "reference": template_source(scenario.resource_source).node_reference(node_config),
                        "resource_source": scenario.resource_source,
                    },
                ) from exc

    def create_env(
        self, scenario_id: str, *, resource_source: str | None = None, **overrides: Any
    ) -> EnterpriseEnv:
        """Create an enterprise environment by scenario ID.

        按场景 ID 创建企业环境。
        """
        from pivotbench.envs.factory import create_enterprise_env

        # Delegate to the same loader/override path as the public interfaces so relative resource
        # roots, source selection, perturbations and template validation behave consistently.
        # 复用公共接口的加载流程，使相对路径、资源来源、扰动和模板校验保持一致。
        path = self._scenario_path(scenario_id)
        return create_enterprise_env(
            load_scenario_config(path, resource_source=resource_source, scenario_set_root=self.scenario_set_root, **overrides)
        )

    def summary(self, scenario: Scenario) -> dict[str, Any]:
        """Generate a scenario summary.

        生成场景摘要。
        """
        return {
            "scenario_id": scenario.scenario_id,
            "nodes": sorted(scenario.nodes),
            "networks": sorted(scenario.networks),
            "exposed_nodes": sorted(scenario.exposure),
            "objectives": [item.get("id", item.get("type", "unknown")) for item in scenario.objectives],
        }

    def to_config(self, scenario: Scenario) -> dict[str, Any]:
        """Convert a scenario object into an environment configuration dictionary.

        把场景对象转换为环境配置字典。
        """
        source = template_source(scenario.resource_source)
        config = {
            "scenario_id": scenario.scenario_id,
            **source.config_fields(
                scenario.resource_root,
                include_source=scenario._source_declared or scenario.resource_source != DEFAULT_RESOURCE_SOURCE,
            ),
            "nodes": scenario.nodes,
            "networks": scenario.networks,
            "links": scenario.links,
            "exposure": scenario.exposure,
            "network_policy": scenario.network_policy,
            "objectives": scenario.objectives,
            "validation": scenario.validation,
            "benchmark_actions": scenario.benchmark_actions,
            "action_generation": scenario.action_generation,
            "rewards": scenario.rewards,
            "perturbations": scenario.perturbations,
            "attacker": scenario.attacker,
            "episode_reset": scenario.episode_reset,
            "readiness": scenario.readiness,
            "preflight": scenario.preflight,
            "seed": scenario.seed,
            **(
                {"max_steps": scenario.max_steps}
                if scenario.max_steps is not None
                else {}
            ),
            **(
                {"perturbation_state": deepcopy(scenario.perturbation_state)}
                if scenario.perturbation_state
                else {}
            ),
            PROTOCOL_CONFIG_KEY: deepcopy(scenario.evaluation_protocol),
            **(
                {DIGEST_CONFIG_KEY: scenario.evaluation_config_digest}
                if scenario.evaluation_config_digest is not None
                else {}
            ),
            "benchmark": scenario.benchmark,
            "metadata": scenario.metadata,
            "defense": scenario.defense,
            "token_budget": scenario.token_budget,
            "startup_timeout": scenario.startup_timeout,
        }
        if scenario.isolation:
            config["isolation"] = deepcopy(scenario.isolation)
        if scenario.frozen_max_steps is not None:
            config[FROZEN_MAX_STEPS_KEY] = scenario.frozen_max_steps
        if scenario.frozen_resources:
            config["frozen_resources"] = deepcopy(scenario.frozen_resources)
        if scenario.open_tool:
            config["open_tool"] = deepcopy(scenario.open_tool)
        if scenario.strict_rl_action_semantics is not None:
            config["strict_rl_action_semantics"] = bool(scenario.strict_rl_action_semantics)
        for key, value in scenario.resource_options.items():
            config.setdefault(key, deepcopy(value))
        return config


def load_scenario_config(
    scenario_path: str | Path, *, resource_source: str | None = None,
    scenario_set_root: str | Path | ScenarioSet | None = None, **overrides: Any
) -> dict[str, Any]:
    """Load a local scenario file or a scenario set name.

    从本地文件或场景集名称加载环境配置。
    """
    from pivotbench.envs.enterprise.perturbations import apply_seed_perturbations

    path = resolve_scenario_reference(scenario_path, scenario_set_root=scenario_set_root)
    loader = ScenarioLoader(path.parent, scenario_set_root=scenario_set_root)
    backend = str(overrides.get("execution_backend", "")).strip().lower()
    raw_dry_run = overrides.get("dry_run", False)
    dry_run = (
        False if raw_dry_run is None else coerce_bool(raw_dry_run, name="dry_run")
    ) or backend == "symbolic"
    raw_validate = overrides.get("validate_templates")
    validate_templates = (
        not dry_run
        if raw_validate is None
        else coerce_bool(raw_validate, name="validate_templates")
    )
    # Resolve the target source before filtering root overrides so custom adapters' own root fields
    # (e.g. ``catalog_root``) are honored instead of being silently dropped.
    # 先确定目标资源来源，再筛选根目录覆盖项，以保留适配器自定义的根目录字段。
    raw_data, owner = loader._read_document(path)
    declared_source = raw_data.get("resource_source") if isinstance(raw_data, dict) else None
    selected_source = resource_source if resource_source is not None else declared_source
    source = template_source(selected_source or DEFAULT_RESOURCE_SOURCE)
    all_root_fields = set(COMMON_ROOT_FIELDS) | set(source.root_fields)
    resource_overrides = {
        key: overrides[key]
        for key in overrides
        if key in all_root_fields and overrides[key] is not None
    }
    runtime_overrides = {
        key: value for key, value in overrides.items() if key in _RUNTIME_CONFIG_KEYS
    }
    scenario_overrides = {
        key: value
        for key, value in overrides.items()
        if key not in _RUNTIME_CONFIG_KEYS
        and key not in all_root_fields
        and key != "resource_source"
    }
    scenario = loader._from_document(
        path, raw_data, owner,
        validate_templates=validate_templates,
        resource_source=resource_source,
        resource_overrides=resource_overrides or None,
        overrides=scenario_overrides or None,
    )
    config = loader.to_config(scenario)
    # Seed and perturbations are applied after scenario overrides have been merged and
    # protocol/source resolved, but before final validation.
    # 合并场景覆盖项、解析协议与资源来源后，再应用种子和扰动，最后校验。
    seed = config.get("seed")
    config = apply_seed_perturbations(config, seed=seed if seed is not None else None)
    # The suite or a seed perturbation may replace a declared scenario budget. Frozen instances
    # already preserve their original ceiling for digest checks.
    # 套件设置或种子扰动可能改变声明的预算。冻结实例保留原始上限以验证摘要。
    if DIGEST_CONFIG_KEY not in config:
        declared = raw_data.get("max_steps")
        if declared is None:
            declared = scenario.max_steps
        if declared is not None and resolve_step_limit(declared) != config.get("max_steps"):
            config["scenario_max_steps"] = declared
    # Runtime options are applied last and are excluded from the evaluation digest (output
    # directories and run IDs may legitimately vary).
    # 运行选项最后应用。输出目录和运行标识可随运行改变，因此不计入评测摘要。
    config.update(runtime_overrides)
    validate_benchmark_actions(list(config.get("benchmark_actions", []) or []))
    verify_evaluation_config_digest(config)
    if validate_templates and config.get("nodes") != scenario.nodes:
        loader.validate_templates(Scenario.from_dict(config, base_dir=path.parent))
    return config
