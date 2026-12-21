"""OpenTool episode runner.

OpenTool 回合执行器。
"""

from __future__ import annotations

from pivotbench.core.base_env import reset_episode
from pivotbench.core.protocol import resolve_episode_seed
from pivotbench.eval.interfaces import OpenToolBenchmark
from pivotbench.eval.policy import BenchmarkPolicy
from pivotbench.eval.progress import BenchmarkProgress
from pivotbench.eval.runners.loop import run_policy_loop
from pivotbench.eval.runners.trace import (
    EpisodeTrace,
    build_episode_trace,
)


def _visible_entrypoints(benchmark: OpenToolBenchmark) -> list[dict[str, object]]:
    """Export currently visible exposed entrypoints.

    导出当前可见的暴露入口点。
    """
    discovered = set(benchmark.env.discovered_hosts)
    entrypoints: list[dict[str, object]] = []
    exposures = benchmark.env.scenario.exposure
    if getattr(benchmark.env, "_offline_http_task", False):
        # Host publication is empty by design. Report only already visible, declared local
        # services. Never disclose paths, rules or private nodes.
        # 此处不向主机发布端口。只报告已声明且可见的本地服务，避免披露路径、规则或非公开节点。
        exposures = {}
        for entry in benchmark.env._offline_entries or ():
            if entry["target"] in discovered:
                visible = exposures.setdefault(entry["target"], {"http": []})
                visible["http"].append({"container_port": entry.get("port", 8080)})
    for node_name, exposure in exposures.items():
        if node_name not in discovered:
            continue
        node = benchmark.env.scenario.nodes.get(node_name, {})
        hostname = str(node.get("hostname", node_name)) if isinstance(node, dict) else node_name
        ports = _exposed_container_ports(exposure)
        entrypoints.append(
            {
                "host": hostname,
                "node_id": node_name,
                "aliases": list(dict.fromkeys([node_name, hostname])),
                "ports": ports,
            }
        )
    return entrypoints


def _exposed_container_ports(exposure: object) -> list[int]:
    """Extract container ports from exposure config.

    从 exposure 配置提取容器端口。
    """
    ports: set[int] = set()
    if isinstance(exposure, dict):
        if "port" in exposure:
            try:
                ports.add(int(exposure["port"]))
            except (TypeError, ValueError):
                pass
        for mappings in exposure.values():
            if not isinstance(mappings, list):
                continue
            for item in mappings:
                if isinstance(item, dict) and "container_port" in item:
                    try:
                        ports.add(int(item["container_port"]))
                    except (TypeError, ValueError):
                        continue
    return sorted(ports)


def run_open_tool_episode(
    benchmark: OpenToolBenchmark,
    policy: BenchmarkPolicy,
    *,
    seed: int | None = None,
    max_steps: int | None = None,
    progress: BenchmarkProgress | None = None,
) -> EpisodeTrace:
    """Run one evaluation episode through the OpenTool interface.

    使用 OpenTool 接口运行一个评测回合。
    """
    reporter = progress or BenchmarkProgress(enabled=False)
    try:
        seed = resolve_episode_seed(benchmark.env.scenario, seed)
        observation = reset_episode(benchmark, seed=seed, max_steps=max_steps)
        limit = benchmark.env.max_steps
        reporter.episode_ready(discovered_hosts=len(benchmark.env.discovered_hosts))
        allow_env_action = bool(benchmark.env.dry_run)
        context = {
            "scenario_id": benchmark.scenario_id,
            "seed": seed,
            "max_steps": limit,
            "interface": "open_tool",
            "allow_env_action": allow_env_action,
            "open_tool_schema": benchmark.tool_schema,
            "visible_entrypoints": _visible_entrypoints(benchmark),
        }
        if allow_env_action:
            context["benchmark_actions"] = benchmark.benchmark_actions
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
        context=context,
        progress=reporter,
    )
    tool_stats = benchmark.tool_stats
    return build_episode_trace(
        interface="open_tool",
        scenario_id=benchmark.scenario_id,
        seed=seed,
        env=benchmark.env,
        total_reward=run.total_reward,
        success=run.success,
        max_steps=limit,
        token_cost=run.token_cost,
        wall_clock_seconds=run.elapsed_seconds,
        fallback_command_count=int(tool_stats.get("command_count", benchmark.env.current_step)),
        tool_error_count=int(tool_stats.get("tool_errors", 0)),
        tool_stats=tool_stats,
    )
