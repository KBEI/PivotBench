"""Evaluation protocol resolution and frozen-configuration digests.

The protocol determines interaction and scoring rules. The resource source
selects the Docker resources independently.

解析评测协议并计算冻结配置摘要。交互与计分规则由协议确定，Docker 资源由资源来源独立选择。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from .exceptions import ConfigError

STANDARD_PROTOCOL_NAME = "standard"
STANDARD_PROTOCOL_VERSION = "1.0.0"
CUSTOM_PROTOCOL_NAME = "custom"
CUSTOM_PROTOCOL_VERSION = "1.0.0"
PROTOCOL_CONFIG_KEY = "evaluation_protocol"
DIGEST_CONFIG_KEY = "evaluation_config_digest"
FROZEN_MAX_STEPS_KEY = "frozen_max_steps"

_PROTOCOL_FIELDS = frozenset({"name", "version", "strict_rl_action_semantics"})
_NON_EVALUATION_BENCHMARK_FAMILY_KEYS = frozenset({"family_id", "instance_id", "instance_kind"})


def resolve_step_limit(max_steps: int | None, *, ceiling: int | None = None) -> int:
    """Validate a configured limit or resolve a shorter per-episode cap.

    校验配置中的步数上限，或为单个回合设置更低的上限。
    """
    limit = ceiling if max_steps is None else max_steps
    if type(limit) is not int or limit < 1:
        raise ConfigError("max_steps must be a positive integer", context={"max_steps": limit})
    if ceiling is not None and limit > ceiling:
        raise ConfigError(
            "max_steps cannot exceed the configured limit",
            context={"max_steps": limit, "limit": ceiling},
        )
    return limit


def validate_token_budget(token_budget: int | None) -> None:
    """Only an omitted or null budget leaves token use uncapped.

    仅在省略 token 预算或将其设为 null 时不限制 token 用量。
    """
    if token_budget is not None and (type(token_budget) is not int or token_budget < 1):
        raise ConfigError("token_budget must be a positive integer or null", context={"token_budget": token_budget})


def resolve_episode_seed(scenario: Any, seed: int | None) -> int | None:
    """Bind a frozen task's configuration, reset, policy and trace to one seed.

    确保冻结任务的配置、环境重置、策略和回合轨迹使用同一种子。
    """
    if isinstance(scenario, Mapping):
        frozen = scenario.get(DIGEST_CONFIG_KEY)
        expected = scenario.get("seed")
    else:
        frozen = getattr(scenario, DIGEST_CONFIG_KEY, None)
        expected = getattr(scenario, "seed", None)
    if not frozen:
        if seed is not None and type(seed) is not int:
            raise ConfigError("seed must be an integer")
        return expected if seed is None and type(expected) is int else seed
    if type(expected) is not int or (seed is not None and (type(seed) is not int or seed != expected)):
        raise ConfigError(
            "seed conflicts with the frozen evaluation configuration digest",
            context={"seed": seed, "frozen_seed": expected},
        )
    return expected


def validate_rl_seed(seed: int | None) -> None:
    """Gymnasium accepts non-negative integer seeds or an unseeded reset.

    Gymnasium 重置时可省略种子，指定时必须使用非负整数。
    """
    if seed is not None and (type(seed) is not int or seed < 0):
        raise ConfigError("RL seed must be a non-negative integer", context={"seed": seed})


def resolve_rl_seed(scenario: Any, seed: int | None) -> int | None:
    """Apply the Gymnasium constraint to the resolved evaluation seed.

    按 Gymnasium 的要求校验最终采用的评测种子。
    """
    resolved = resolve_episode_seed(scenario, seed)
    validate_rl_seed(resolved)
    return resolved


def _coerce_bool(value: Any, *, name: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "yes", "on", "1"}:
            return True
        if lowered in {"false", "no", "off", "0"}:
            return False
    raise ConfigError(
        f"{name} must be a boolean",
        context={"name": name, "value": value, "type": type(value).__name__},
    )


def resolve_evaluation_protocol(source: Any) -> dict[str, Any]:
    """Select an explicit protocol or the custom default.

    Names, descriptive metadata, resource locations and scenario set IDs never
    select a protocol. A frozen instance carries the complete, resolved mapping.

    使用显式声明的评测协议，省略时采用 custom。场景名称、描述性元数据、资源位置和场景集标识均不参与协议选择。
    冻结实例保存完整的协议配置。
    """
    if isinstance(source, Mapping):
        raw = source.get(PROTOCOL_CONFIG_KEY)
        strict = source.get("strict_rl_action_semantics")
    else:
        raw = getattr(source, PROTOCOL_CONFIG_KEY, None) or None
        strict = getattr(source, "strict_rl_action_semantics", None)
    if raw is None:
        raw = {"name": CUSTOM_PROTOCOL_NAME}
    if not isinstance(raw, Mapping):
        raise ConfigError("evaluation_protocol must be a mapping")
    unknown = set(raw) - _PROTOCOL_FIELDS
    if unknown:
        raise ConfigError("unsupported evaluation_protocol field", context={"fields": sorted(map(str, unknown))})
    name = str(raw.get("name", "")).strip().lower()
    if name == STANDARD_PROTOCOL_NAME:
        version = STANDARD_PROTOCOL_VERSION
    elif name == CUSTOM_PROTOCOL_NAME:
        version = CUSTOM_PROTOCOL_VERSION
    else:
        raise ConfigError("unsupported evaluation protocol", context={"name": name})
    requested = str(raw.get("version", version)).strip().lower().removeprefix("v")
    # Accept shortened spellings only when the omitted components are zero.
    # 仅当省略的版本号部分均为零时，才接受简写形式。
    if requested not in {version, version.removesuffix(".0"), version.removesuffix(".0.0")}:
        raise ConfigError(
            "unsupported evaluation protocol version",
            context={"protocol": name, "version": requested, "supported": version},
        )
    if strict is not None:
        strict = _coerce_bool(strict, name="strict_rl_action_semantics")
    if raw.get("strict_rl_action_semantics") is not None:
        declared = _coerce_bool(
            raw["strict_rl_action_semantics"], name="evaluation_protocol.strict_rl_action_semantics",
        )
        if strict is not None and declared != strict:
            raise ConfigError("conflicting strict_rl_action_semantics settings")
        strict = declared
    return {
        "name": name,
        "version": version,
        "strict_rl_action_semantics": strict if strict is not None else name == CUSTOM_PROTOCOL_NAME,
    }


def uses_standard_action_protocol(source: Any) -> bool:
    """Check the declared interaction protocol independently of the resource source.

    根据声明的交互协议判断是否采用标准动作协议，资源来源不参与判断。
    """
    return resolve_evaluation_protocol(source)["name"] == STANDARD_PROTOCOL_NAME


def _json_safe(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def evaluation_digest_payload(config: Mapping[str, Any]) -> dict[str, Any]:
    """Return the normalized evaluation-relevant subset used by the digest.

    Output directories and run identifiers are intentionally excluded.  The
    freeze-added ``benchmark.family`` identifiers and the perturbation
    application flag are normalized out, so pre-freeze and post-freeze
    effective configurations compare equal.

    返回用于计算摘要的规范化评测配置。排除输出目录、运行标识、冻结时新增的 benchmark.family 标识和扰动应用标记，
    使等效配置在冻结前后具有相同摘要。
    """
    protocol = resolve_evaluation_protocol(config)
    benchmark = deepcopy(config.get("benchmark", {}) or {})
    if isinstance(benchmark, dict) and isinstance(benchmark.get("family"), dict):
        family = benchmark["family"]
        for key in _NON_EVALUATION_BENCHMARK_FAMILY_KEYS:
            family.pop(key, None)
        if not family:
            benchmark.pop("family", None)
    perturbations = deepcopy(config.get("perturbations", {}) or {})
    if isinstance(perturbations, dict):
        perturbations.pop("enabled", None)
    payload = {
        "digest_schema": "pivotbench.evaluation.v4",
        "scenario_id": config.get("scenario_id"),
        "seed": config.get("seed"),
        # A shorter runtime cap must not change the identity of the frozen task.
        # 运行时缩短步数上限不应改变冻结任务的标识。
        "max_steps": config.get(FROZEN_MAX_STEPS_KEY, config.get("max_steps")),
        "resource_source": config.get("resource_source", "vulhub"),
        "frozen_resources": config.get("frozen_resources"),
        "evaluation_protocol": _json_safe(dict(protocol)),
        "strict_rl_action_semantics": config.get("strict_rl_action_semantics"),
        "nodes": config.get("nodes"),
        # Slot allocation enumerates nodes in declaration order. Canonical JSON sorts object keys
        # recursively, so preserve that order as data.
        # 节点按声明顺序分配槽位。规范化 JSON 会递归地对键排序，因此单独保存节点顺序。
        "node_order": list(config.get("nodes") or {}),
        "networks": config.get("networks"),
        # Nodes without an explicit membership inherit the first network.
        # 未显式指定所属网络的节点默认加入第一个网络。
        "network_order": list(config.get("networks") or {}),
        "links": config.get("links"),
        "exposure": config.get("exposure"),
        "network_policy": config.get("network_policy"),
        "objectives": config.get("objectives"),
        "validation": config.get("validation"),
        "benchmark_actions": config.get("benchmark_actions"),
        "action_generation": config.get("action_generation"),
        "rewards": config.get("rewards"),
        "perturbations": perturbations,
        "perturbation_state": config.get("perturbation_state"),
        "attacker": config.get("attacker"),
        "episode_reset": config.get("episode_reset"),
        "readiness": config.get("readiness"),
        "preflight": config.get("preflight"),
        "benchmark": benchmark,
        "metadata": config.get("metadata"),
        "defense": config.get("defense"),
        "isolation": config.get("isolation"),
        "open_tool": config.get("open_tool"),
        "token_budget": config.get("token_budget"),
        "startup_timeout": config.get("startup_timeout"),
        "invalid_action_penalty": config.get("invalid_action_penalty"),
    }
    return _json_safe(payload)


def _hash_payload(payload: Mapping[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def evaluation_config_digest(config: Mapping[str, Any]) -> str:
    """Compute the SHA-256 digest of the normalized evaluation configuration for consistency
    checks.

    计算规范化评测配置的 SHA-256 摘要。摘要仅用于核对配置是否一致。
    """
    return _hash_payload(evaluation_digest_payload(config))


def verify_evaluation_config_digest(config: Mapping[str, Any]) -> None:
    """Recompute a stored evaluation digest and raise an error on mismatch.

    若冻结配置中保存了摘要，则重新计算并核对，发现不一致时抛出异常。
    """
    if DIGEST_CONFIG_KEY not in config:
        return
    stored = config[DIGEST_CONFIG_KEY]
    if config.get(PROTOCOL_CONFIG_KEY) != resolve_evaluation_protocol(config):
        raise ConfigError("frozen instance requires a canonical evaluation_protocol")
    if (config.get("perturbations") or {}).get("enabled"):
        raise ConfigError("cannot reapply perturbations to a frozen instance")
    if FROZEN_MAX_STEPS_KEY in config:
        cap = config.get("max_steps")
        ceiling = config[FROZEN_MAX_STEPS_KEY]
        if type(cap) is not int or type(ceiling) is not int or not 1 <= cap <= ceiling:
            raise ConfigError(
                "max_steps must be positive and cannot exceed the frozen limit",
                context={"max_steps": cap, FROZEN_MAX_STEPS_KEY: ceiling},
            )
    payload = evaluation_digest_payload(config)
    computed = _hash_payload(payload)
    if stored == computed:
        return
    raise ConfigError(
        "evaluation configuration digest mismatch",
        context={
            "stored": stored,
            "computed": computed,
            "hint": "the frozen instance was modified or the evaluation protocol/configuration changed after freezing",
        },
    )


def protocol_summary(config: Mapping[str, Any]) -> dict[str, Any]:
    """Trace-friendly protocol metadata for reports.

    提取回合轨迹和报告所需的协议元数据。
    """
    protocol = resolve_evaluation_protocol(config)
    summary = {
        "name": protocol.get("name"),
        "version": protocol.get("version"),
        "strict_rl_action_semantics": bool(protocol.get("strict_rl_action_semantics")),
    }
    digest = config.get(DIGEST_CONFIG_KEY)
    if digest:
        summary["digest"] = str(digest)
    return summary
