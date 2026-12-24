"""Benchmark suite definitions: scenario lists, seeds, step limits, suite metadata, and scoring
profiles.

评测套件定义场景清单、种子、步数上限、套件元数据和评分配置。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from functools import partial
from pathlib import Path
from typing import Any

from pivotbench.score.attack import score_weights
from pivotbench.score.metrics import enabled_profile_keys
from pivotbench.core.credits import (
    DEFAULT_ALLOW_GOAL_ONLY_SUCCESS, DEFAULT_EVENT_ORDER, scoring_overrides, validate_scoring_policy,
)
from pivotbench.core.exceptions import ConfigError
from pivotbench.core.portable import snapshot_dataclass
from pivotbench.core.protocol import resolve_step_limit, validate_rl_seed
from pivotbench.scenario import ResourceCatalog, ResourceSource, load_catalog, load_compose_catalog
from pivotbench.scenario.resources import catalog_path
from pivotbench.scenario.yaml_io import read_yaml
from pivotbench.scenario.sets import ScenarioSet, scenario_set_for_file, load_scenario_set
from pivotbench.suite.locations import bind_scenarios, scenario_set_identity, resolve_binding

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

def _normalize_difficulty(value: Any) -> str | None:
    """Validate and normalize the difficulty field.

    校验并规范化 difficulty 字段。
    """
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigError("difficulty must be a non-empty label")
    return value.strip()


def _label(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ConfigError(f"suite {field_name} must be a non-empty string without surrounding whitespace")
    return value


def _seeds(values: Any) -> tuple[int, ...]:
    if not isinstance(values, (list, tuple)) or not values or any(type(seed) is not int for seed in values):
        raise ConfigError("seeds must be a non-empty list of integers")
    if len(set(values)) != len(values):
        raise ConfigError("Duplicate seeds would produce duplicate episodes")
    return tuple(values)


def _scenario_path(value: Any) -> Path:
    if not isinstance(value, (str, Path)) or not str(value).strip():
        raise ConfigError("suite scenario.path is required")
    return Path(value)


_SCORING_KEYS = {"event_order", "allow_goal_only_success"}


def _suite_policy(data: Mapping[str, Any]) -> dict[str, Any]:
    """Check each YAML layer before merging it. Explicit null is not an omitted key.

    逐层校验套件声明，显式 null 不能当作省略处理。
    """
    if _SCORING_KEYS.intersection(data):
        raise ConfigError("Place event_order and allow_goal_only_success under suite validation")
    raw = data.get("validation", {})
    if not isinstance(raw, Mapping):
        raise ConfigError("suite validation must be a mapping")
    extra = set(raw) - _SCORING_KEYS
    if extra:
        raise ConfigError("Unknown suite validation fields", context={"fields": sorted(map(str, extra))})
    try:
        validate_scoring_policy(raw.get("event_order", DEFAULT_EVENT_ORDER),
                                raw.get("allow_goal_only_success", DEFAULT_ALLOW_GOAL_ONLY_SUCCESS))
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    return dict(raw)


@dataclass(frozen=True, slots=True)
class BenchmarkScenario:
    """Reference to a single benchmark scenario or instance.

    对单个评测场景或实例的引用。
    """

    path: Path
    scenario_id: str | None = None
    family_id: str | None = None
    instance_id: str | None = None
    instance_kind: str | None = None
    max_steps: int | None = None
    seeds: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", _scenario_path(self.path))
        for field_name in ("scenario_id", "family_id", "instance_id", "instance_kind"):
            value = getattr(self, field_name)
            if value is not None:
                _label(value, field_name)
        if self.max_steps is not None:
            resolve_step_limit(self.max_steps)
        # The empty tuple is the constructor's sentinel for inheriting suite seeds.
        # 构造函数用空元组表示沿用套件指定的种子。
        if self.seeds != ():
            object.__setattr__(self, "seeds", _seeds(self.seeds))

    @classmethod
    def from_raw(cls, raw: str | dict[str, Any], *, base_dir: Path) -> "BenchmarkScenario":
        """Parse a scenario reference from a YAML entry.

        从 YAML 条目解析场景引用。
        """
        if isinstance(raw, str):
            raw = {"path": raw}
        if not isinstance(raw, dict):
            raise ConfigError("suite scenario entries must be strings or mappings")
        if "validation" in raw or _SCORING_KEYS.intersection(raw):
            raise ConfigError("Put validation on the suite or the task, not on a scenarios entry")
        return cls(
            path=(base_dir / _scenario_path(raw.get("path"))).resolve(),
            scenario_id=raw.get("scenario_id"), family_id=raw.get("family_id"),
            instance_id=raw.get("instance_id"), instance_kind=raw.get("instance_kind"),
            max_steps=raw.get("max_steps"), seeds=raw.get("seeds", ()),
        )


@snapshot_dataclass()
class BenchmarkSuite:
    """Benchmark suite configuration.

    评测套件配置。
    """

    suite_id: str
    scenarios: tuple[BenchmarkScenario, ...]
    seeds: tuple[int, ...] = (0,)
    max_steps: int = 20
    scoring_profile: dict[str, Any] = field(default_factory=dict)
    attack_score_weights: dict[str, float] = field(default_factory=dict)
    difficulty: str | None = None
    interface: str | None = None
    suite_version: str = "1.0.0"
    package_version: str | None = None
    origin: Path | None = field(default=None, kw_only=True, repr=False, compare=False)
    standard_suite_origin: Path | None = field(default=None, kw_only=True, repr=False, compare=False)
    scenario_set_identity: dict[str, str] | None = field(default=None, kw_only=True)
    event_order: str | None = field(default=None, kw_only=True)
    allow_goal_only_success: bool | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        """Validate suites consistently after direct construction, parsing or field replacement.

        统一校验直接构造、文件解析和字段替换得到的评测套件。
        """
        # Constructors, parsed files and dataclasses.replace must agree before any evidence is
        # consumed or an instance manifest can be published.
        # 直接构造、解析文件和调用 dataclasses.replace 均须通过同一套校验，再读取证据或写入实例清单。
        if not isinstance(self.suite_id, str) or not self.suite_id.strip():
            raise ConfigError("suite_id is required")
        object.__setattr__(self, "suite_id", self.suite_id.strip())
        if (not isinstance(self.scenarios, (list, tuple)) or not self.scenarios
                or not all(isinstance(item, BenchmarkScenario) for item in self.scenarios)):
            raise ConfigError("scenarios must be a non-empty sequence of BenchmarkScenario entries")
        object.__setattr__(self, "scenarios", tuple(self.scenarios))
        object.__setattr__(self, "seeds", _seeds(self.seeds))
        resolve_step_limit(self.max_steps)
        _label(self.suite_version, "suite_version")
        if self.package_version is not None:
            _label(self.package_version, "package_version")
        if self.scenario_set_identity is not None:
            object.__setattr__(self, "scenario_set_identity", scenario_set_identity(self.scenario_set_identity))
        object.__setattr__(self, "difficulty", _normalize_difficulty(self.difficulty))
        if self.interface not in (None, "closed_action", "open_tool", "replay", "rl"):
            raise ConfigError("Unknown suite interface", context={"interface": self.interface})
        if self.interface == "rl":
            for seed in self.seeds:
                validate_rl_seed(seed)
            for scenario in self.scenarios:
                for seed in scenario.seeds:
                    validate_rl_seed(seed)
        try:
            policy = self.validation
            enabled_profile_keys(self.scoring_profile)
            weights = score_weights(self.attack_score_weights) if self.attack_score_weights != {} else {}
        except ValueError as exc:
            raise ConfigError(str(exc)) from exc
        object.__setattr__(self, "event_order", policy.get("event_order"))
        object.__setattr__(self, "scoring_profile", dict(self.scoring_profile))
        object.__setattr__(self, "attack_score_weights", weights)
        if self.interface not in (None, "replay") and policy:
            raise ConfigError("Suite validation overrides require a standalone replay suite")

    def __reduce__(self):
        # Named arguments keep subclass fields aligned. Old constructors reject explicit
        # policy options instead of silently dropping them.
        # 按名称重建，避免子类字段错位。旧构造函数会拒绝无法识别的显式计分项。
        options = {item.name: getattr(self, item.name) for item in fields(self)
                   if item.init and item.name not in _SCORING_KEYS}
        return partial(type(self), **options, **self.validation), ()

    def __setstate__(self, state):
        # 1.0.0 stored a positional list, ending in resource_catalogs for CatalogSuite.
        # 旧版按位置保存字段，CatalogSuite 的最后一项是 resource_catalogs。
        names = [item.name for item in fields(self)]
        if len(state) == len(names) - len(_SCORING_KEYS):
            names = [name for name in names if name not in _SCORING_KEYS]
        self.__init__(**dict(zip(names, state, strict=True)))

    @property
    def validation(self) -> dict[str, str | bool]:
        """Explicit settings to check against snapshots, without filling in defaults.

        仅返回显式指定的计分项，核对冻结实例时未指定项沿用快照。
        """
        return scoring_overrides(self.event_order, self.allow_goal_only_success)

    @property
    def scoring_policy(self) -> dict[str, str | bool]:
        """The experiment's complete policy for every ordinary task in this suite.

        本次实验对套件中所有普通任务生效的完整计分规则。
        """
        return {
            "event_order": DEFAULT_EVENT_ORDER,
            "allow_goal_only_success": DEFAULT_ALLOW_GOAL_ONLY_SUCCESS,
            **self.validation,
        }

    def with_scoring_policy(
        self, *, event_order: str | None = None, allow_goal_only_success: bool | None = None,
    ) -> BenchmarkSuite:
        """Apply a partial offline policy to a new suite. None keeps the lower layer.

        按字段覆盖离线套件的计分规则。None 继承下一层的设置。
        """
        try:
            changes = scoring_overrides(event_order, allow_goal_only_success)
        except ValueError as exc:
            raise ConfigError(str(exc)) from exc
        return replace(self, **changes) if changes else self

    @classmethod
    def from_dict(
        cls, data: dict[str, Any], *, base_dir: str | Path = ".",
        scenario_set_root: str | Path | ScenarioSet | None = None,
    ) -> "BenchmarkSuite":
        """Create a suite configuration from a dictionary.

        从字典创建套件配置。
        """
        if not isinstance(data, dict):
            raise ConfigError("benchmark suite must be a mapping")
        if "suite" in data:
            return _referenced_suite(data, scenario_set_root)
        # A frozen replay records provenance without re-opening the original scenario set.
        # 冻结后的回放套件保留来源信息，无需重新打开原始场景集。
        identity = scenario_set_identity(data["scenario_set_identity"]) if "scenario_set_identity" in data else None
        if "scenario_set" in data:
            if identity is not None:
                raise ConfigError("suite cannot specify both scenario_set and scenario_set_identity")
            selected = resolve_binding(data["scenario_set"], scenario_set_root)
            data = bind_scenarios(data, selected)
            identity = selected.identity
        raw_scenarios = data.get("scenarios", [])
        if not isinstance(raw_scenarios, list) or not raw_scenarios:
            raise ConfigError("scenarios must be a non-empty list")
        root = Path(base_dir).expanduser().resolve()
        scenarios = tuple(BenchmarkScenario.from_raw(item, base_dir=root) for item in raw_scenarios)
        interface = data.get("interface")
        options = {}
        suite_type = cls
        if "resource_catalogs" in data:
            if interface not in (None, "replay"):
                raise ConfigError("resource_catalogs describe standalone replay inputs")
            interface = "replay"
            suite_type = CatalogSuite
            options["resource_catalogs"] = _load_catalogs(data["resource_catalogs"], root)
        elif cls is CatalogSuite:
            raise ConfigError("CatalogSuite requires resource_catalogs")
        return suite_type(
            **options,
            **_suite_policy(data),
            suite_id=data.get("suite_id"),
            scenario_set_identity=identity,
            scenarios=scenarios,
            seeds=data.get("seeds", (0,)),
            max_steps=data.get("max_steps", 20),
            scoring_profile=data.get("scoring_profile", {}),
            attack_score_weights=data.get("attack_score_weights", {}),
            difficulty=data.get("difficulty"),
            interface=interface,
            suite_version=data.get("suite_version", "1.0.0"),
            package_version=data.get("package_version"),
        )

    def iter_runs(self) -> list[tuple[BenchmarkScenario, int, int]]:
        """Expand scenarios, seeds, and step limits.

        将场景、种子和步数上限展开为逐回合的运行计划。
        """
        runs: list[tuple[BenchmarkScenario, int, int]] = []
        for scenario in self.scenarios:
            seeds = scenario.seeds or self.seeds
            max_steps = self.max_steps if scenario.max_steps is None else scenario.max_steps
            for seed in seeds:
                runs.append((scenario, seed, max_steps))
        return runs

    def iter_families(self) -> dict[str, list[BenchmarkScenario]]:
        """Group scenarios by family.

        按任务族对场景分组。
        """
        families: dict[str, list[BenchmarkScenario]] = {}
        for scenario in self.scenarios:
            family_key = scenario.family_id or scenario.scenario_id or scenario.path.stem
            families.setdefault(family_key, []).append(scenario)
        return families

    def iter_family_runs(self) -> list[tuple[str, BenchmarkScenario, int, int]]:
        """Expand family, scenario, seed, and step limits.

        按任务族展开各场景、种子和步数上限。
        """
        runs: list[tuple[str, BenchmarkScenario, int, int]] = []
        for family_id, scenarios in self.iter_families().items():
            for scenario in scenarios:
                seeds = scenario.seeds or self.seeds
                max_steps = self.max_steps if scenario.max_steps is None else scenario.max_steps
                for seed in seeds:
                    runs.append((family_id, scenario, seed, max_steps))
        return runs

    def metadata_dict(self) -> dict[str, Any]:
        """Export suite metadata as a dictionary.

        导出套件元数据字典。
        """
        payload: dict[str, Any] = {}
        if self.scenario_set_identity is not None:
            payload["scenario_set_identity"] = dict(self.scenario_set_identity)
        if self.difficulty is not None:
            payload["difficulty"] = self.difficulty
        if self.interface is not None:
            payload["interface"] = self.interface
        return payload

    def with_metadata_overrides(
        self,
        *,
        difficulty: str | None = None,
    ) -> "BenchmarkSuite":
        """Apply CLI metadata overrides and return a new instance.

        应用命令行指定的元数据覆盖项，返回新的套件实例。
        """
        updates: dict[str, Any] = {}
        if difficulty is not None:
            updates["difficulty"] = _normalize_difficulty(difficulty)
        return replace(self, **updates) if updates else self


@snapshot_dataclass(kw_only=True)
class CatalogSuite(BenchmarkSuite):
    """A standalone suite with named, read-only snapshots of external catalogs.

    使用具名外部资源目录只读快照的独立评测套件。
    """

    resource_catalogs: Mapping[str, ResourceSource]

    # A frozen slotted dataclass would otherwise generate its own positional reader.
    # 显式沿用基类的兼容读取逻辑，阻止数据类自动生成按位置读取的实现。
    __setstate__ = BenchmarkSuite.__setstate__

    def __post_init__(self) -> None:
        BenchmarkSuite.__post_init__(self)
        if self.interface not in (None, "replay"):
            raise ConfigError("resource_catalogs describe standalone replay inputs")
        if not isinstance(self.resource_catalogs, Mapping) or not self.resource_catalogs:
            raise ConfigError("resource_catalogs must be a non-empty mapping")
        for alias, source in self.resource_catalogs.items():
            if not isinstance(alias, str) or not alias.strip() or alias != alias.strip():
                raise ConfigError("Invalid resource catalog alias")
            if not callable(getattr(source, "lookup", None)) or not hasattr(source, "source_id"):
                raise ConfigError(f"Invalid resource source for {alias!r}")
        object.__setattr__(self, "interface", "replay")


def _load_catalogs(raw: Any, root: Path) -> dict[str, ResourceCatalog]:
    if not isinstance(raw, dict) or not raw:
        raise ConfigError("resource_catalogs must be a non-empty mapping of aliases to local catalog files")
    result = {}
    for alias, ref in raw.items():
        if not isinstance(alias, str) or not alias.strip() or alias != alias.strip():
            raise ConfigError("Invalid resource catalog alias")
        try:
            if isinstance(ref, dict):
                if ref.keys() != {"compose_file", "source_id"}:
                    raise ValueError("Expected exactly compose_file and source_id")
                path = catalog_path(ref["compose_file"], base_dir=root)
                result[alias] = load_compose_catalog(path, source_id=ref["source_id"])
            else:
                result[alias] = load_catalog(catalog_path(ref, base_dir=root))
        except (OSError, ValueError, yaml.YAMLError) as exc:
            raise ConfigError(f"Cannot read catalog {alias!r}: {exc}") from exc
    return result


def catalog_inputs(suite: BenchmarkSuite) -> set[Path]:
    """Protect input suites and catalogs from report and snapshot writes.

    收集输入套件和资源目录的路径，防止写入报告或快照时覆盖原文件。
    """
    paths: set[Path] = set()
    for origin in (suite.origin, suite.standard_suite_origin):
        if origin is not None:
            paths.add(origin.resolve())
    if isinstance(suite, CatalogSuite):
        paths.update(c.origin.resolve() for c in suite.resource_catalogs.values()
                     if isinstance(c, ResourceCatalog) and c.origin is not None)
    return paths


def _referenced_suite(
    data: dict[str, Any], scenario_set_root: str | Path | ScenarioSet | None,
) -> BenchmarkSuite:
    """Select one standard suite and apply explicit run-level overrides.

    选择一个标准套件，并应用本次运行显式指定的覆盖项。
    """
    extra = set(data) - {"scenario_set", "suite", "suite_id", "max_steps", "seeds", "validation"}
    if extra:
        raise ConfigError("unsupported suite reference overrides", context={"fields": sorted(map(str, extra))})
    scenario_set = resolve_binding(data.get("scenario_set"), scenario_set_root)
    path = scenario_set.suite_path(data["suite"])
    base = _load_suite_file(path, base_dir=None, scenario_set_root=scenario_set, allow_reference=False)
    if base.scenario_set_identity != scenario_set.identity:
        raise ConfigError("referenced suite is owned by a different scenario set")
    suite_id = data.get("suite_id", base.suite_id)
    if not isinstance(suite_id, str) or not suite_id.strip():
        raise ConfigError("suite_id is required")
    steps = resolve_step_limit(data["max_steps"]) if "max_steps" in data else base.max_steps
    seeds = _seeds(data["seeds"]) if "seeds" in data else base.seeds
    # Entry-local values normally win. An explicit run override must reach every run, including
    # suites with per-scenario caps or seed lists.
    # 通常优先使用场景条目中的设置。本次运行显式指定的覆盖项则对所有条目生效，包括单独设置了步数上限或种子的条目。
    scenarios = tuple(
        replace(item, max_steps=steps if "max_steps" in data else item.max_steps,
                seeds=() if "seeds" in data else item.seeds)
        for item in base.scenarios
    )
    return replace(base, suite_id=suite_id.strip(), scenarios=scenarios, max_steps=steps, seeds=seeds,
                   standard_suite_origin=base.origin, **_suite_policy(data))


def load_suite_file(
    path: str | Path, *, base_dir: str | Path | None = None,
    scenario_set_root: str | Path | ScenarioSet | None = None,
    event_order: str | None = None, allow_goal_only_success: bool | None = None,
) -> BenchmarkSuite:
    """Load a local file without requiring a registry for standalone suites.

    从本地文件加载套件，独立套件无需查询注册表。
    """
    suite = _load_suite_file(path, base_dir=base_dir, scenario_set_root=scenario_set_root, allow_reference=True)
    return suite.with_scoring_policy(event_order=event_order, allow_goal_only_success=allow_goal_only_success)


def _load_suite_file(
    path: str | Path, *, base_dir: str | Path | None,
    scenario_set_root: str | Path | ScenarioSet | None, allow_reference: bool,
) -> BenchmarkSuite:
    if yaml is None:
        raise ConfigError("PyYAML is required to load benchmark suites")
    suite_path = Path(path).expanduser().resolve()
    data = read_yaml(suite_path) or {}
    if not allow_reference and isinstance(data, dict) and "suite" in data:
        raise ConfigError("nested suite references are not allowed")
    owner = scenario_set_for_file(suite_path, "suites")
    base = base_dir if base_dir is not None else (owner.suite_base(suite_path) if owner else suite_path.parent)
    suite = BenchmarkSuite.from_dict(data, base_dir=base, scenario_set_root=owner or scenario_set_root)
    if owner is not None:
        if suite.scenario_set_identity is not None and suite.scenario_set_identity != owner.identity:
            raise ConfigError("suite scenario set identity does not match its owner")
        scene_dir = owner.directory("scenarios")
        for entry in suite.scenarios:
            if not entry.path.is_relative_to(scene_dir):
                raise ConfigError("suite scenario is outside the declared scenario set", context={"path": str(entry.path)})
        suite = replace(suite, scenario_set_identity=owner.identity)
    return replace(suite, origin=suite_path)


def load_suite(
    reference: str | Path, *, scenario_set_root: str | Path | ScenarioSet | None = None,
    event_order: str | None = None, allow_goal_only_success: bool | None = None,
) -> BenchmarkSuite:
    """An existing standalone file takes precedence over scenario set names.

    加载套件时，优先打开已有的独立文件，再按名称从场景集中查找。
    """
    path = Path(str(reference).strip()).expanduser()
    if not path.is_file():
        path = load_scenario_set(scenario_set_root).suite_path(str(reference))
    return load_suite_file(path, scenario_set_root=scenario_set_root, event_order=event_order,
                           allow_goal_only_success=allow_goal_only_success)
