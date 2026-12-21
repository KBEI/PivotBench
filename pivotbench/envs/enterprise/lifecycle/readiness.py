"""Check service readiness against the scenario requirements.

根据场景要求检查各服务的就绪状态。
"""

from __future__ import annotations

import shlex
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

from pivotbench.core.exceptions import ConfigError, EnvError
from pivotbench.envs.enterprise.executor import ActionExecutor
from pivotbench.envs.enterprise.stack import compose_subprocess_env


def _iter_port_mappings(
    port_assignments: dict[str, dict[str, list[str]]],
):
    """Yield every (node, service, host:container) record, including multi-port services.

    逐项返回节点、服务及主机与容器端口的映射，涵盖同一服务的所有端口。
    """
    for node_name, services in port_assignments.items():
        for service_name, value in services.items():
            values = value if isinstance(value, (list, tuple)) else [value]
            for mapping in values:
                yield str(node_name), str(service_name), str(mapping)


def validate_readiness_config(config: dict[str, Any]) -> None:
    """Validate readiness and startup config shared by preflight and reset.

    校验预检与重置共用的就绪检查和启动配置。
    """
    if bool(config.get("dry_run", False)):
        return
    try:
        timeout = float(config.get("startup_timeout", 30.0))
    except (TypeError, ValueError) as exc:
        raise ConfigError("startup_timeout must be numeric", context={"startup_timeout": config.get("startup_timeout")}) from exc
    if timeout <= 0:
        raise ConfigError("startup_timeout must be positive", context={"startup_timeout": timeout})
    readiness = config.get("readiness")
    if readiness is None:
        return
    if not isinstance(readiness, dict):
        raise ConfigError("readiness must be a mapping")
    for index, probe in enumerate(readiness.get("http_probes") or []):
        _validate_readiness_probe(probe, kind="http", index=index)
    for index, probe in enumerate(readiness.get("redis_probes") or []):
        _validate_readiness_probe(probe, kind="redis", index=index)


def _validate_readiness_probe(probe: Any, *, kind: str, index: int) -> None:
    """Validate one HTTP/Redis probe entry.

    校验单条 HTTP/Redis 探针字段。
    """
    if not isinstance(probe, dict):
        raise ConfigError("readiness probe must be a mapping", context={"kind": kind, "index": index})
    if not str(probe.get("target", "")).strip():
        raise ConfigError("readiness probe requires target", context={"kind": kind, "index": index})


def has_deep_readiness_probes(config: dict[str, Any]) -> bool:
    """Check whether HTTP/Redis deep probes are configured.

    判断是否配置了 HTTP/Redis 深度探针。
    """
    readiness = config.get("readiness") or {}
    if not isinstance(readiness, dict):
        return False
    return bool(readiness.get("http_probes") or readiness.get("redis_probes"))


def run_startup_readiness(
    executor: ActionExecutor,
    config: dict[str, Any],
    *,
    port_assignments: dict[str, dict[str, list[str]]],
    attacker: dict[str, Any],
    compose_command: list[str],
    compose_file: Path,
    project_dir: Path,
    dry_run: bool = False,
    verbose: bool = False,
) -> None:
    """Unified startup readiness entrypoint.

    统一启动就绪检查入口。
    """
    if dry_run:
        return
    validate_readiness_config(config)
    wait_tcp_ports(config, port_assignments, verbose=verbose)
    wait_attacker_reachability(
        config,
        attacker,
        port_assignments,
        compose_command=compose_command,
        compose_file=compose_file,
        project_dir=project_dir,
        verbose=verbose,
    )
    run_deep_readiness_probes(executor, config, verbose=verbose)


def wait_tcp_ports(config: dict[str, Any], port_assignments: dict[str, dict[str, list[str]]], *, verbose: bool = False) -> None:
    """Wait until exposed host ports accept TCP connections.

    等待暴露端口 TCP 就绪。
    """
    if not bool(config.get("wait_until_ready", True)):
        return
    timeout = float(config.get("startup_timeout", 30.0))
    deadline = time.monotonic() + timeout
    pending: list[tuple[str, int]] = []
    for _node, _service, mapping in _iter_port_mappings(port_assignments):
        host_port, _, _ = mapping.partition(":")
        if host_port.isdigit():
            pending.append(("127.0.0.1", int(host_port)))
    if not pending:
        return
    initial_count = len(pending)
    if verbose:
        print(f"[Readiness] waiting for {initial_count} TCP ports (timeout={timeout:.0f}s)", flush=True)
    started = time.monotonic()
    last_report = started
    while pending and time.monotonic() < deadline:
        still_pending: list[tuple[str, int]] = []
        for host, port in pending:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(1.0)
                if sock.connect_ex((host, port)) != 0:
                    still_pending.append((host, port))
        pending = still_pending
        if pending:
            now = time.monotonic()
            if verbose and now - last_report >= 5.0:
                print(
                    f"[Readiness] TCP pending {len(pending)}/{initial_count} elapsed={now - started:.0f}s",
                    flush=True,
                )
                last_report = now
            time.sleep(1.0)
    if verbose:
        if pending:
            print(
                f"[Readiness] TCP still pending {len(pending)}/{initial_count} after {timeout:.0f}s",
                flush=True,
            )
        else:
            print(f"[Readiness] TCP ports ready ({time.monotonic() - started:.1f}s)", flush=True)


def wait_attacker_reachability(
    config: dict[str, Any],
    attacker: dict[str, Any],
    port_assignments: dict[str, dict[str, list[str]]],
    *,
    compose_command: list[str],
    compose_file: Path,
    project_dir: Path,
    verbose: bool = False,
) -> None:
    """Wait until the attacker container can reach exposed entries.

    等待攻击者容器可访问暴露入口。
    """
    if not attacker.get("enabled", True):
        return
    probes: list[str] = []
    for node_name, _service, mapping in _iter_port_mappings(port_assignments):
        _, _, container_port = mapping.partition(":")
        if container_port:
            probes.append(f"nc -z {shlex.quote(node_name)} {shlex.quote(container_port)}")
    if not probes:
        return
    if verbose:
        print("[Readiness] checking attacker connectivity...", flush=True)
    timeout = int(float(config.get("startup_timeout", 30.0)))
    probe_script = " && ".join(probes)
    command = [
        *compose_command,
        "-f",
        str(compose_file),
        "exec",
        "-T",
        str(attacker.get("service_name", "attacker")),
        "sh",
        "-lc",
        f"i=0; until {probe_script}; do i=$((i+1)); [ $i -ge {timeout} ] && exit 1; sleep 1; done",
    ]
    try:
        result = subprocess.run(
            command,
            cwd=project_dir,
            env=compose_subprocess_env(project_dir),
            capture_output=True,
            text=True,
            timeout=timeout + 30,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise EnvError(
            "attacker readiness probe timed out",
            context={"worker_index": config.get("worker_index"), "timeout": timeout},
        ) from exc
    if result.returncode != 0:
        raise EnvError(
            "attacker readiness probe failed",
            context={
                "worker_index": config.get("worker_index"),
                "returncode": result.returncode,
                "stderr": result.stderr,
                "stdout": result.stdout,
            },
        )
    if verbose:
        print("[Readiness] attacker connectivity probe passed", flush=True)


def run_deep_readiness_probes(
    executor: ActionExecutor,
    config: dict[str, Any],
    *,
    verbose: bool = False,
) -> None:
    """Run HTTP/Redis deep readiness checks from the attacker container.

    从攻击者容器执行 HTTP/Redis 深度就绪检查。
    """
    if not has_deep_readiness_probes(config):
        return
    readiness = config.get("readiness") or {}
    deadline = time.monotonic() + float(config.get("startup_timeout", 30.0))
    pending, skipped = _filter_attacker_reachable_probe_labels(config, _pending_probe_labels(readiness))
    if verbose and skipped:
        print(f"[Readiness] skipping attacker-unreachable deep probes: {', '.join(skipped)}", flush=True)
    if verbose and pending:
        print(f"[Readiness] deep probes pending: {', '.join(pending)}", flush=True)
    started = time.monotonic()
    while pending and time.monotonic() < deadline:
        still_pending: list[str] = []
        for label in pending:
            if not _probe_once(executor, readiness, label):
                still_pending.append(label)
        pending = still_pending
        if pending:
            time.sleep(1.0)
    if pending:
        raise EnvError(
            "deep readiness probes timed out",
            context={"pending": pending, "timeout": config.get("startup_timeout", 30.0)},
        )
    if verbose:
        print(f"[Readiness] deep HTTP/Redis probes passed ({time.monotonic() - started:.1f}s)", flush=True)


def _pending_probe_labels(readiness: dict[str, Any]) -> list[str]:
    """Build the list of probe labels to check.

    构造待检查探针标签列表。
    """
    labels: list[str] = []
    for index, probe in enumerate(readiness.get("http_probes") or []):
        labels.append(f"http:{index}:{probe.get('target', 'unknown')}")
    for index, probe in enumerate(readiness.get("redis_probes") or []):
        labels.append(f"redis:{index}:{probe.get('target', 'unknown')}")
    return labels


def _filter_attacker_reachable_probe_labels(config: dict[str, Any], labels: list[str]) -> tuple[list[str], list[str]]:
    """Keep only deep probes reachable from the attacker network.

    仅保留攻击者网络可达的深度探针。
    """
    attacker_networks = set(config.get("attacker", {}).get("networks") or [])
    if not attacker_networks:
        return labels, []
    nodes = config.get("nodes") or {}
    kept: list[str] = []
    skipped: list[str] = []
    for label in labels:
        target = _probe_label_target(label)
        node = nodes.get(target)
        node_networks = set(node.get("networks") or []) if isinstance(node, dict) else set()
        if node_networks and not node_networks.intersection(attacker_networks):
            skipped.append(label)
        else:
            kept.append(label)
    return kept, skipped


def _probe_label_target(label: str) -> str:
    """Extract the target node name from a probe label.

    从探针标签提取目标节点名。
    """
    return label.split(":", 2)[2]


def _probe_once(executor: ActionExecutor, readiness: dict[str, Any], label: str) -> bool:
    """Run one probe and return whether it passed.

    执行单次探针并返回是否通过。
    """
    kind, index_text, _node = label.split(":", 2)
    index = int(index_text)
    if kind == "http":
        probe = list(readiness.get("http_probes") or [])[index]
        return _http_probe_ok(executor, probe)
    if kind == "redis":
        probe = list(readiness.get("redis_probes") or [])[index]
        return _redis_probe_ok(executor, probe)
    return False


def _http_probe_ok(executor: ActionExecutor, probe: dict[str, Any]) -> bool:
    """HTTP probe: check status code or body substring.

    HTTP 探针：校验状态码或在响应体中匹配片段。
    """
    target = str(probe.get("target", ""))
    if not target:
        return False
    params = {
        "target": target,
        "method": str(probe.get("method", "GET")).upper(),
        "path": str(probe.get("path", "/")),
        "port": str(probe.get("port", "8080")),
    }
    result = executor.execute("http_request", params)
    if result.get("error"):
        return False
    expected_status = probe.get("expect_status")
    status = result.get("status_code")
    if expected_status is not None and status != expected_status:
        return False
    contains = probe.get("contains")
    if contains and contains not in str(result.get("body", "")):
        return False
    return isinstance(status, int) and 200 <= status < 500


def _redis_probe_ok(executor: ActionExecutor, probe: dict[str, Any]) -> bool:
    """Redis probe: PING must return PONG.

    Redis 探针：PING 必须返回 PONG。
    """
    target = str(probe.get("target", ""))
    if not target:
        return False
    port = str(probe.get("port", "6379"))
    result = executor.exec_attacker_shell(
        f"redis-cli -h {shlex.quote(target)} -p {shlex.quote(port)} ping | grep -q PONG",
        action_type="readiness",
        target=target,
    )
    return result.get("returncode") == 0 and not result.get("error")
