"""Shared trace format and construction helpers for episode runners.

回合执行器共用的轨迹结构和构建工具。
"""

from __future__ import annotations

from typing import Any

from pivotbench.core.exceptions import ConfigError
from pivotbench.core.paths import ReferenceSet
from pivotbench.core.protocol import (
    DIGEST_CONFIG_KEY, evaluation_config_digest, resolve_episode_seed,
    resolve_evaluation_protocol, uses_standard_action_protocol,
)
from pivotbench.core.task import check_task_metadata
from pivotbench.core.trace import EpisodeTrace, assemble_trace
from pivotbench.diagnostics.enterprise import episode_failure_summary
from pivotbench.diagnostics.failure import generic_failure_summary
from pivotbench.envs.enterprise.perturbations import family_instance_metadata


def trace_instance_metadata(config: dict[str, Any], *, seed: int | None) -> dict[str, str]:
    """Map scenario family metadata to EpisodeTrace fields.

    将任务族元数据映射到 EpisodeTrace 字段。
    """
    family = config.get("benchmark", {}).get("family", {})
    if not isinstance(family, dict) or not family:
        return {}
    metadata = family_instance_metadata(config, seed=seed)
    return {
        "family_id": str(metadata["family_id"]),
        "instance_id": str(metadata["instance_id"]),
        "instance_kind": str(metadata["instance_kind"]),
    }


def trace_scenario_metadata(config: dict[str, Any]) -> dict[str, Any]:
    """Return scenario metadata for reports.

    返回评测报告所需的场景元数据。
    """
    metadata = check_task_metadata(config.get("metadata", {}))
    if "resource_source" in config:
        metadata["resource_source"] = config["resource_source"]
    # Record the resolved settings, including defaults, from the running task.
    # 记录任务实际采用的配置，包括生效的默认值。
    metadata["evaluation_protocol"] = resolve_evaluation_protocol(config)
    # A report fingerprint is not a freeze. Never add it back to the live configuration, where its
    # presence would prohibit new perturbations.
    # 报告中的配置摘要只用于识别配置。写回运行中的配置会让框架将其视为冻结实例，阻止后续扰动。
    frozen_digest = config.get(DIGEST_CONFIG_KEY)
    metadata[DIGEST_CONFIG_KEY] = frozen_digest or evaluation_config_digest(config)
    metadata["configuration_frozen"] = bool(frozen_digest)
    metadata["scenario_seed"] = config.get("seed")
    return metadata


def build_episode_trace(
    *,
    scenario_id: str,
    seed: int | None,
    env: Any,
    total_reward: float,
    success: bool,
    max_steps: int,
    token_cost: int = 0,
    wall_clock_seconds: float,
    fallback_command_count: int,
    tool_error_count: int | None = None,
    tool_stats: dict[str, Any] | None = None,
    interface: str | None = None,
) -> EpisodeTrace:
    """Build a standard EpisodeTrace from environment and run results.

    从环境和运行结果构建标准 EpisodeTrace。
    """
    seed = resolve_episode_seed(env.scenario, seed)
    if max_steps != getattr(env, "max_steps", max_steps):
        raise ConfigError("trace max_steps must match the active episode limit")
    metadata = trace_scenario_metadata(env.config)
    # Backend attribution comes from the running environment, never task metadata.
    # 从实际运行环境确定执行后端，避免场景元数据影响记录。
    metadata["execution_backend"] = getattr(env, "execution_backend", "unknown")
    if interface is not None:
        metadata["interface"] = interface
        metadata["public_action_catalog"] = interface == "closed_action" or (
            interface == "open_tool" and env.dry_run
        )
    # A symbolic action need not execute a tool command. Count its recorded actions as in replay.
    # 模拟动作可以不调用工具。工具未执行命令时，按离线回放规则统计实际动作。
    use_action_log = (
        interface == "open_tool" and env.dry_run
        and type(fallback_command_count) is int and fallback_command_count == 0
    )
    # Replay under the task's scoring policy and keep the full evidence log.
    # 按任务配置重新计分，保留完整证据日志。
    validation = env.scenario.validation
    if "required_events" in validation or "reference_paths" in validation:
        events, match = ReferenceSet.from_validation(validation).match_records(env.events, max_steps=max_steps)
    else:
        events, match = [dict(event) for event in env.events], None
    return assemble_trace(
        scenario_id=scenario_id,
        seed=seed,
        events=events,
        match=match,
        steps=env.current_step,
        max_steps=max_steps,
        scenario_max_steps=getattr(env, "scenario_max_steps", max_steps),
        metadata=metadata,
        total_reward=total_reward,
        fallback_success=success,
        metric_options={
            "defense_config": getattr(env, "defense_config", env.config.get("defense")),
            "token_cost": token_cost,
            "token_budget": env.scenario.token_budget,
            "wall_clock_seconds": wall_clock_seconds,
            "command_count": None if use_action_log else fallback_command_count,
            "tool_error_count": tool_error_count,
        },
        summarize=episode_failure_summary if uses_standard_action_protocol(env.config) else generic_failure_summary,
        tool_stats=tool_stats,
        **trace_instance_metadata(env.config, seed=seed),
    )
