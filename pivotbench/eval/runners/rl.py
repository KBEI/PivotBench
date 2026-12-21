"""RL Gymnasium episode runner.

基于 Gymnasium 的强化学习回合执行器。
"""

from __future__ import annotations

from typing import Any, Callable

import numpy as np

from pivotbench.core.base_env import reset_episode
from pivotbench.core.protocol import resolve_rl_seed
from pivotbench.eval.interfaces import RLBenchmark
from pivotbench.eval.progress import BenchmarkProgress
from pivotbench.eval.runners.loop import EpisodeMonitor
from pivotbench.eval.runners.trace import EpisodeTrace, build_episode_trace
from pivotbench.eval.visibility import policy_info


def run_rl_episode(
    benchmark: RLBenchmark,
    policy: Callable[[Any, dict[str, Any]], int] | Any,
    *,
    seed: int | None = None,
    max_steps: int | None = None,
    progress: BenchmarkProgress | None = None,
) -> EpisodeTrace:
    """Run one RL Gymnasium benchmark episode.

    使用 Gymnasium 接口运行一个强化学习评测回合。
    """
    reporter = progress or BenchmarkProgress(enabled=False)
    try:
        seed = resolve_rl_seed(benchmark.core_env.scenario, seed)
        observation, info = reset_episode(benchmark, seed=seed, max_steps=max_steps)
        limit = benchmark.core_env.max_steps
        reporter.episode_ready(discovered_hosts=len(benchmark.core_env.discovered_hosts))
        monitor = EpisodeMonitor(benchmark.core_env, reporter)
        for step_index in range(1, limit + 1):
            action = select_rl_action(policy, observation, info)
            observation, reward, terminated, truncated, info = benchmark.step(action)
            monitor.record(
                step_index, benchmark.env.codec.label_for_action(action), float(reward),
                terminated, truncated,
            )
            if terminated or truncated:
                break
        elapsed = monitor.elapsed_seconds()
    finally:
        try:
            if benchmark.core_env.start_containers:
                reporter.teardown(run_id=benchmark.core_env.run_id)
        finally:
            benchmark.close()
    core_env = benchmark.core_env
    success = bool(info.get("success", terminated))
    return build_episode_trace(
        interface="rl",
        scenario_id=benchmark.scenario_id,
        seed=seed,
        env=core_env,
        total_reward=monitor.total_reward,
        success=success,
        max_steps=limit,
        wall_clock_seconds=elapsed,
        fallback_command_count=core_env.current_step,
    )


def select_rl_action(policy: Callable[[Any, dict[str, Any]], Any] | Any, observation: Any, info: dict[str, Any]) -> Any:
    """Select a structured action from callable, act, or predict interfaces.

    通过可调用对象、act 方法或 predict 方法选取结构化动作。
    """
    info = policy_info(info)
    if isinstance(observation, np.ndarray):
        observation = observation.copy()
    if callable(policy):
        return policy(observation, info)
    if hasattr(policy, "act"):
        return policy.act(observation, info)
    if hasattr(policy, "predict"):
        prediction = policy.predict(observation)
        return prediction[0] if isinstance(prediction, tuple) else prediction
    raise TypeError("RL policy must be callable or expose act()/predict()")
