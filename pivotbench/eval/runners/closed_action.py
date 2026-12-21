"""Episode runner for predefined actions expressed as JSON tool calls.

通过 JSON 工具调用执行预定义动作的回合执行器。
"""

from __future__ import annotations

from pivotbench.core.base_env import reset_episode
from pivotbench.core.protocol import resolve_episode_seed
from pivotbench.eval.interfaces import AgenticBenchmark
from pivotbench.eval.policy import BenchmarkPolicy
from pivotbench.eval.progress import BenchmarkProgress
from pivotbench.eval.runners.loop import run_policy_loop
from pivotbench.eval.runners.trace import (
    EpisodeTrace,
    build_episode_trace,
)


def run_agentic_episode(
    benchmark: AgenticBenchmark,
    policy: BenchmarkPolicy,
    *,
    seed: int | None = None,
    max_steps: int | None = None,
    progress: BenchmarkProgress | None = None,
) -> EpisodeTrace:
    """Run one episode with predefined actions through the Agentic interface.

    使用 Agentic 接口运行一个预定义动作回合。
    """
    reporter = progress or BenchmarkProgress(enabled=False)
    try:
        seed = resolve_episode_seed(benchmark.env.scenario, seed)
        observation = reset_episode(benchmark, seed=seed, max_steps=max_steps)
        limit = benchmark.env.max_steps
        reporter.episode_ready(discovered_hosts=len(benchmark.env.discovered_hosts))
    except BaseException:
        try:
            if policy is not None:
                policy.close()
        finally:
            benchmark.close()
        raise
    run = run_policy_loop(
        benchmark,
        policy,
        observation=observation,
        context={
            "scenario_id": benchmark.scenario_id,
            "seed": seed,
            "max_steps": limit,
            "benchmark_actions": benchmark.benchmark_actions,
            "interface": "closed_action",
        },
        progress=reporter,
    )
    return build_episode_trace(
        interface="closed_action",
        scenario_id=benchmark.scenario_id,
        seed=seed,
        env=benchmark.env,
        total_reward=run.total_reward,
        success=run.success,
        token_cost=run.token_cost,
        max_steps=limit,
        wall_clock_seconds=run.elapsed_seconds,
        fallback_command_count=benchmark.env.current_step,
    )
