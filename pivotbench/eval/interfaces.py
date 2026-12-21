"""Three interactive interfaces over the same enterprise environment.

AgenticBenchmark uses predefined JSON actions, RLBenchmark implements the
Gymnasium contract and OpenToolBenchmark consumes tool calls. The scenario
loader resolves the resource provider independently of the interface.

同一企业网络环境提供三个交互接口。AgenticBenchmark 接收预定义的 JSON 动作，
RLBenchmark 遵循 Gymnasium 接口规范，OpenToolBenchmark 接收工具调用。
场景加载器独立解析资源来源。
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pivotbench.envs as _envs
from pivotbench.core.exceptions import ConfigError
from pivotbench.core.types import Action, Observation, StepResult

__all__ = ["AgenticBenchmark", "RLBenchmark", "OpenToolBenchmark", "make_gym_env"]


def _interface_overrides(overrides: dict[str, Any], *, default_backend: str) -> dict[str, Any]:
    """Normalize interface execution backends while preserving dry_run compatibility.

    规范化接口执行后端并保留 dry_run 兼容。
    """
    from pivotbench.common.config import coerce_bool

    resolved = dict(overrides)
    explicit_backend = resolved.get("execution_backend")
    dry_run = resolved.get("dry_run")
    if dry_run is not None:
        dry_run = coerce_bool(dry_run, name="dry_run")
    if explicit_backend is None:
        explicit_backend = default_backend if dry_run is None else ("symbolic" if dry_run else "docker")
    backend = str(explicit_backend).strip().lower()
    if backend not in {"symbolic", "docker"}:
        raise ValueError(f"unsupported execution_backend: {backend}")
    if dry_run is not None and dry_run != (backend == "symbolic"):
        raise ValueError("dry_run conflicts with execution_backend")
    start = resolved.get("start_containers")
    if start is not None and coerce_bool(start, name="start_containers") != (backend == "docker"):
        raise ValueError("start_containers conflicts with execution_backend")
    resolved["execution_backend"] = backend
    resolved["dry_run"] = backend == "symbolic"
    resolved["start_containers"] = backend == "docker"
    return resolved


class AgenticBenchmark:
    """Predefined JSON action interface.

    预定义动作接口。
    """

    def __init__(self, scenario_path: str | Path, **overrides: Any) -> None:
        """Create the shared enterprise-network environment.

        创建共享企业网络环境。
        """
        from pivotbench.actions.catalog import ActionCatalog
        from pivotbench.envs.factory import create_enterprise_env
        from pivotbench.envs.enterprise.scenario import load_scenario_config

        self.config = load_scenario_config(
            scenario_path,
            **_interface_overrides(overrides, default_backend="symbolic"),
        )
        self.env = create_enterprise_env(self.config)
        self.resource_source = self.env.scenario.resource_source
        self.action_catalog = ActionCatalog.from_scenario_actions(self.env.scenario.benchmark_actions)

    @property
    def scenario_id(self) -> str:
        """Return the scenario ID.

        返回场景 ID。
        """
        return self.env.scenario.scenario_id

    @property
    def benchmark_actions(self) -> list[dict[str, Any]]:
        """Return the shared benchmark action set.

        返回共享基准动作集合。
        """
        return self.action_catalog.templates()

    @property
    def tool_schema(self) -> list[dict[str, Any]]:
        """Return the LLM tool schema.

        返回大语言模型使用的工具定义。
        """
        return self.action_catalog.tool_schema()

    def reset(self, seed: int | None = None, *, max_steps: int | None = None) -> Observation:
        """Reset the episode.

        重置回合。
        """
        return self.env.reset(seed=seed, max_steps=max_steps)

    def step(self, tool_call: dict[str, Any] | Action) -> StepResult:
        """Execute a JSON tool call or a core Action.

        执行 JSON 格式的工具调用或核心层的 Action 对象。
        """
        try:
            action = tool_call if isinstance(tool_call, Action) else self.action_from_tool_call(tool_call)
        except ConfigError as exc:
            if "action_id" not in tool_call:
                raise
            return self.env.invalid_step(action_label="action_id", reason=str(exc))
        return self.env.step(action)

    def close(self) -> None:
        """Close the underlying environment.

        关闭底层环境。
        """
        self.env.close()

    def action_from_tool_call(self, tool_call: dict[str, Any]) -> Action:
        """Convert an LLM JSON tool call into a core Action.

        将大语言模型的 JSON 工具调用转换为核心层的 Action 对象。
        """
        return self.action_catalog.action_from_tool_call(tool_call)


class RLBenchmark:
    """Gymnasium-compatible interface for RL evaluation.

    兼容 Gymnasium 的强化学习评测接口。
    """

    def __init__(self, scenario_path: str | Path, **overrides: Any) -> None:
        """Create the Gymnasium-compatible environment.

        创建 Gymnasium 兼容环境。
        """
        from pivotbench.envs.enterprise.gym import AttackGymEnv
        from pivotbench.envs.enterprise.scenario import load_scenario_config

        self.config = load_scenario_config(
            scenario_path,
            **_interface_overrides(overrides, default_backend="symbolic"),
        )
        self.env = AttackGymEnv(self.config)
        self.resource_source = self.env.core_env.scenario.resource_source

    @property
    def core_env(self) -> _envs.EnterpriseEnv:
        """Return underlying EnterpriseEnv without env.env chaining.

        返回底层 EnterpriseEnv，避免 env.env 链式访问。
        """
        return self.env.core_env

    @property
    def scenario_id(self) -> str:
        """Return the scenario ID.

        返回场景 ID。
        """
        return self.core_env.scenario.scenario_id

    def reset(self, seed: int | None = None, *, max_steps: int | None = None) -> tuple[Any, dict[str, Any]]:
        """Reset the Gymnasium environment.

        重置 Gymnasium 环境。
        """
        return self.env.reset(seed=seed, options={"max_steps": max_steps})

    def step(self, action: Any) -> tuple[Any, float, bool, bool, dict[str, Any]]:
        """Execute a structured RL action.

        执行结构化 RL 动作。
        """
        return self.env.step(action)

    def close(self) -> None:
        """Close the underlying environment.

        关闭底层环境。
        """
        self.env.close()


class OpenToolBenchmark:
    """OpenTool evaluation interface for shell, Python, file and submission actions.

    OpenTool 评测接口，支持命令行、Python、文件操作和提交。
    """

    def __init__(self, scenario_path: str | Path, **overrides: Any) -> None:
        """Create the shared environment and the OpenTool runtime.

        创建共享环境和 OpenTool 运行时。
        """
        from pivotbench.actions.catalog import ActionCatalog
        from pivotbench.envs.factory import create_enterprise_env
        from pivotbench.envs.enterprise.scenario import load_scenario_config
        from pivotbench.runtime.engine import OpenToolRuntime

        operator_overrides = dict(overrides)
        explicit_allow_host = operator_overrides.pop("allow_host_execution", None)
        operator_open_tool = operator_overrides.get("open_tool")
        if (
            explicit_allow_host is None
            and isinstance(operator_open_tool, dict)
            and "allow_host_execution" in operator_open_tool
        ):
            explicit_allow_host = operator_open_tool["allow_host_execution"]
        self.config = load_scenario_config(
            scenario_path,
            **_interface_overrides(operator_overrides, default_backend="docker"),
        )
        self.env = create_enterprise_env(self.config)
        self.resource_source = self.env.scenario.resource_source
        self.action_catalog = ActionCatalog.from_scenario_actions(self.env.scenario.benchmark_actions)
        # Scenario YAML describes the task. Host execution remains disabled unless the caller
        # explicitly authorizes it through the API.
        # 场景 YAML 只描述任务。主机执行默认关闭，只有调用方通过接口明确授权后才会启用。
        runtime_config = dict(self.config.get("open_tool", {}) or {})
        runtime_config.pop("allow_host_execution", None)
        if explicit_allow_host is not None:
            runtime_config["allow_host_execution"] = explicit_allow_host
        self.config["open_tool"] = dict(runtime_config)
        self.runtime = OpenToolRuntime(self.env, runtime_config)

    @property
    def scenario_id(self) -> str:
        """Return the scenario ID.

        返回场景 ID。
        """
        return self.env.scenario.scenario_id

    @property
    def tool_schema(self) -> list[dict[str, Any]]:
        """Return the OpenTool JSON schema visible to the agent.

        返回智能体可见的 OpenTool 工具定义。
        """
        return self.runtime.tool_schema()

    @property
    def benchmark_actions(self) -> list[dict[str, Any]]:
        """Return the predefined actions available through env_action in simulation.

        返回模拟后端可通过 env_action 使用的预定义动作。
        """
        return self.action_catalog.templates()

    @property
    def tool_stats(self) -> dict[str, Any]:
        """Return cumulative OpenTool execution statistics.

        返回 OpenTool 的累计执行统计。
        """
        return self.runtime.stats()

    def reset(self, seed: int | None = None, *, max_steps: int | None = None) -> Observation:
        """Reset the underlying environment and runtime.

        重置底层环境和运行时。
        """
        observation = self.env.reset(seed=seed, max_steps=max_steps)
        self.runtime.reset()
        return observation

    def step(self, tool_call: dict[str, Any]) -> StepResult:
        """Execute one OpenTool call.

        执行一次 OpenTool 调用。
        """
        if str(tool_call.get("type", tool_call.get("tool_name", ""))) == "env_action":
            if not self.env.dry_run:
                return self.env.invalid_step(action_label="env_action", reason="env_action is only available for symbolic dry-run open-tool")
            try:
                action = self.action_catalog.action_from_id(tool_call.get("action_id"))
            except ConfigError as exc:
                return self.env.invalid_step(action_label="env_action", reason=f"invalid env_action action_id: {exc}")
            return self.env.step(action)
        return self.env.open_tool_step(self.runtime, tool_call)

    def close(self) -> None:
        """Close the underlying environment.

        关闭底层环境。
        """
        self.env.close()


def make_gym_env(scenario_path: str | Path, **overrides: Any) -> _envs.AttackGymEnv:
    """Create a Gymnasium-compatible environment for external RL code.

    为外部 RL 代码创建 Gymnasium 兼容环境。
    """
    from pivotbench.envs.enterprise.gym import AttackGymEnv
    from pivotbench.envs.enterprise.scenario import load_scenario_config

    return AttackGymEnv(
        load_scenario_config(
            scenario_path,
            **_interface_overrides(overrides, default_backend="symbolic"),
        )
    )
