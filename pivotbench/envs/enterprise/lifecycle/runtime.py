"""Construct and manage runtime components for the enterprise environment.

创建和管理企业网络环境的运行时组件。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pivotbench.common.config import config_bool
from pivotbench.core.protocol import uses_standard_action_protocol
from pivotbench.envs.enterprise.executor import ActionExecutor
from pivotbench.envs.enterprise.lifecycle.episode_reset import is_episode_reset_enabled, run_episode_reset
from pivotbench.envs.enterprise.lifecycle.readiness import run_startup_readiness
from pivotbench.envs.enterprise.stack import DockerStack


def make_action_executor(
    *,
    port_assignments: dict[str, dict[str, list[str]]],
    node_services: dict[str, str],
    nodes: dict[str, dict[str, Any]],
    config: dict[str, Any],
    attacker: dict[str, Any],
    compose_file: Path | None,
    project_dir: Path | None,
    docker_stack: DockerStack,
    dry_run: bool,
) -> ActionExecutor:
    """Create the action executor for the current synthesized stack.

    为当前合成栈创建动作执行器。
    """
    node_hosts = {
        node_name: str(node_config.get("hostname", node_name))
        for node_name, node_config in nodes.items()
    }
    # Resolve the Compose command only for the Docker backend. Skip detection for symbolic and dry
    # runs.
    # 模拟运行和试运行无需探测 Docker Compose。仅 Docker 后端需要解析 Compose 命令。
    compose_command = ["docker", "compose"] if dry_run else docker_stack.compose_command()
    use_attacker = False if dry_run else bool(attacker.get("enabled", True))
    return ActionExecutor(
        port_assignments,
        timeout=float(config.get("request_timeout", attacker.get("tool_timeout", 10.0))),
        compose_file=compose_file,
        project_dir=project_dir,
        compose_command=compose_command,
        attacker_service=str(attacker.get("service_name", "attacker")),
        node_services=node_services,
        node_hosts=node_hosts,
        use_attacker=use_attacker,
        offline_http=config_bool(config.get("isolation") or {}, "offline") and not uses_standard_action_protocol(config),
    )


def start_stack_and_make_executor(
    *,
    docker_stack: DockerStack,
    compose_file: Path,
    project_dir: Path,
    restart_each_episode: bool,
    config: dict[str, Any],
    attacker: dict[str, Any],
    port_assignments: dict[str, dict[str, list[str]]],
    node_services: dict[str, str],
    nodes: dict[str, dict[str, Any]],
    dry_run: bool,
    verbose: bool,
) -> ActionExecutor:
    """Start the Docker stack, wait for readiness, and create the executor.

    启动 Docker 栈、等待就绪检查，并创建执行器。
    """
    # Hold the startup slot until readiness checks finish, even after Compose returns.
    # 启动槽位应覆盖启动和就绪检查两个阶段，防止前一个实例尚未就绪就释放槽位。
    with docker_stack.startup_slot():
        # Reclaim same-run_id orphans when a crashed worker skipped close() Offline runs reserve
        # fresh project directories. Their own previous episode is removed by compose_up on
        # subsequent resets only.
        # 回收同一 run_id 下的残留资源。工作进程异常退出时可能来不及调用 close()。
        if not docker_stack.offline:
            docker_stack.stop(compose_file=compose_file, project_dir=project_dir)
        docker_stack.compose_up(
            compose_file=compose_file,
            project_dir=project_dir,
            restart_each_episode=restart_each_episode,
        )
        executor = make_action_executor(
            port_assignments=port_assignments,
            node_services=node_services,
            nodes=nodes,
            config=config,
            attacker=attacker,
            compose_file=compose_file,
            project_dir=project_dir,
            docker_stack=docker_stack,
            dry_run=dry_run,
        )
        if not dry_run and executor.use_attacker:
            run_startup_readiness(
                executor,
                config,
                port_assignments=port_assignments,
                attacker=attacker,
                compose_command=docker_stack.compose_command(),
                compose_file=compose_file,
                project_dir=project_dir,
                dry_run=dry_run,
                verbose=verbose,
            )
        return executor


def maybe_reset_running_episode(
    *,
    dry_run: bool,
    executor: ActionExecutor,
    containers_up: bool,
    starting_stack: bool,
    config: dict[str, Any],
    benchmark_actions: list[dict[str, Any]],
    verbose: bool,
) -> None:
    """Reset episode state in an already-running stack when needed.

    必要时重置已运行栈中的回合状态。
    """
    if dry_run or not executor.use_attacker or starting_stack or not containers_up:
        return
    if is_episode_reset_enabled(config):
        run_episode_reset(
            executor,
            config,
            benchmark_actions,
            verbose=verbose,
        )
