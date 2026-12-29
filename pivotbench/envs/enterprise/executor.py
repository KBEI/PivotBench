"""Manage action execution and result recording in the enterprise environment.

管理企业网络环境的动作执行及结果记录。
"""

from __future__ import annotations

import json
import locale
import logging
import os
import shlex
import signal
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, BinaryIO
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from pivotbench.envs.enterprise.stack import compose_subprocess_env


_LOG = logging.getLogger(__name__)
_CLEANUP_GRACE_SECONDS = 1.0


def _terminate_process_tree(process: subprocess.Popen[Any]) -> None:
    """Bound host-side cleanup, including the final wait for the direct child."""
    deadline = time.monotonic() + _CLEANUP_GRACE_SECONDS
    if os.name == "nt":
        try:
            # Reserve part of the same deadline for the direct-child fallback.
            result = subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=_CLEANUP_GRACE_SECONDS * 0.75,
                check=False,
            )
            if result.returncode:
                _LOG.warning("taskkill failed for PID %d (exit %d)", process.pid, result.returncode)
        except (OSError, subprocess.TimeoutExpired) as exc:
            _LOG.warning("taskkill failed for PID %d: %s", process.pid, exc)
    else:
        try:
            # start_new_session makes the child's PID the isolated group ID.
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError as exc:
            _LOG.warning("Could not stop process group %d: %s", process.pid, exc)
    if process.poll() is None:
        try:
            process.kill()
        except ProcessLookupError:
            pass
        except OSError as exc:
            _LOG.warning("Could not stop PID %d: %s", process.pid, exc)
    try:
        process.wait(timeout=max(0.0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        _LOG.warning("PID %d still running at cleanup deadline", process.pid)


def _read_snapshot(stream: BinaryIO) -> str:
    """Read at most the bytes present now, even if another writer survives."""
    size = os.fstat(stream.fileno()).st_size
    stream.seek(0)
    text = stream.read(size).decode(locale.getpreferredencoding(False), errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


class HostExecutor:
    """Host-direct facade for scan, HTTP, and pivot reachability.

    宿主机直连执行门面：扫描、HTTP 与 pivot 可达性。
    """

    def __init__(
        self,
        port_map: dict[str, dict[str, list[str]]],
        *,
        host: str = "127.0.0.1",
        timeout: float = 5.0,
    ) -> None:
        """Store host execution context.

        保存宿主机执行上下文。
        """
        self.port_map = port_map
        self.host = host
        self.timeout = timeout
        self._opener = build_opener(ProxyHandler({}))

    def host_ports(self, node: str) -> list[int]:
        """Return every host-exposed port for a node.

        返回节点暴露到宿主机的全部端口。
        """
        service_map = self.port_map.get(node, {})
        ports: list[int] = []
        for mapping in service_map.values():
            values = mapping if isinstance(mapping, (list, tuple)) else [mapping]
            for value in values:
                host_port, _, _ = str(value).partition(":")
                try:
                    port = int(host_port)
                except ValueError:
                    continue
                if port not in ports:
                    ports.append(port)
        return ports

    def host_port(self, node: str) -> int | None:
        """Return the first host-exposed port for a node.

        返回节点暴露到宿主机的首个端口。
        """
        ports = self.host_ports(node)
        return ports[0] if ports else None

    def scan(self, target: str, params: dict[str, Any]) -> dict[str, Any]:
        """Probe connectivity to the target host port.

        对目标宿主机端口做连通性扫描。
        """
        port = params.get("port") or self.host_port(target)
        if port is None:
            return {"action_type": "scan", "open": False, "services": []}
        try:
            with socket.create_connection((self.host, int(port)), timeout=self.timeout):
                return {"action_type": "scan", "open": True, "services": [f"{self.host}:{port}"]}
        except OSError as exc:
            return {"action_type": "scan", "open": False, "error": str(exc)}

    def http(self, target: str, params: dict[str, Any], action_type: str) -> dict[str, Any]:
        """Perform an HTTP request against a host-exposed port.

        对宿主机暴露端口执行 HTTP 请求。
        """
        port = params.get("port") or self.host_port(target)
        if port is None:
            return {"action_type": action_type, "error": f"no exposed port for node: {target}"}
        path = str(params.get("path", "/"))
        method = str(params.get("method", "GET")).upper()
        url = str(params.get("url", f"http://{self.host}:{port}{path if path.startswith('/') else '/' + path}"))
        body = params.get("body") or params.get("payload")
        headers = params.get("headers", {}) or {}
        data = body.encode("utf-8") if isinstance(body, str) else body
        request = Request(url, data=data, headers=headers, method=method)
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                content = response.read().decode("utf-8", errors="replace")
                return {"action_type": action_type, "status_code": response.status, "body": content[:4096], "url": url}
        except HTTPError as exc:
            content = exc.read().decode("utf-8", errors="replace") if hasattr(exc, "read") else ""
            return {"action_type": action_type, "status_code": exc.code, "body": content[:4096], "url": url}
        except URLError as exc:
            return {"action_type": action_type, "error": str(exc.reason), "url": url}
        except Exception as exc:  # pragma: no cover - defensive
            return {"action_type": action_type, "error": str(exc), "url": url}

    def pivot(self, target: str, params: dict[str, Any]) -> dict[str, Any]:
        """Assess reachability from a controlled node to the target.

        评估从已控节点到目标节点的可达性。
        """
        reachable = self.host_port(target) is not None
        return {"action_type": "pivot", "target": target, "reachable": reachable}


class AttackerExecutor:
    """Attacker-container facade for curl, redis-cli, and compose exec.

    Attacker 容器内执行门面：curl、redis-cli 与 Compose exec。
    """

    def __init__(
        self,
        *,
        timeout: float,
        compose_file: Path | None,
        project_dir: Path | None,
        compose_command: list[str],
        attacker_service: str,
        node_services: dict[str, str],
        node_hosts: dict[str, str] | None = None,
        offline_http: bool = False,
    ) -> None:
        """Store attacker execution context.

        保存攻击者执行上下文。
        """
        self.timeout = timeout
        self.compose_file = compose_file
        self.project_dir = project_dir
        self.compose_command = compose_command
        self.attacker_service = attacker_service
        self.node_services = node_services
        self.node_hosts = node_hosts or {}
        self.offline_http = offline_http

    def execute(self, action_type: str, target: str, params: dict[str, Any]) -> dict[str, Any]:
        """Execute an action from inside the attacker container.

        从攻击者容器内执行动作。
        """
        if action_type == "scan":
            port = str(params.get("port", params.get("ports", "8080")))
            host = self._resolve_http_host(target)
            command = ["sh", "-lc", f"nc -zvw1 {host} {port} || (command -v nmap >/dev/null && nmap -Pn -p {port} {host})"]
            return self._exec_attacker(command, action_type, target)
        if action_type in {"http_request", "exploit_attempt", "read_flag", "pivot"}:
            if action_type == "read_flag" and str(params.get("protocol", "")).lower() == "redis":
                return self._read_flag_redis(action_type, target, params)
            url = self._target_url(target, params)
            method = str(params.get("method", "GET")).upper()
            body = params.get("body") or params.get("payload")
            local_read = self.offline_http and action_type == "http_request"
            command = self._curl_command(method, url, body, params.get("headers", {}) or {}, local_read=local_read)
            result = self._exec_attacker(command, action_type, target)
            status = self._parse_status(result.get("stdout", ""))
            result["status_code"] = status
            content = self._strip_status(result.get("stdout", ""))
            if local_read:
                content = "" if method == "HEAD" else content.removesuffix("\n")
            result["body"] = content[:4096]
            result["url"] = url
            if action_type == "pivot":
                result["reachable"] = status is not None and 200 <= status < 500
            return result
        return {"action_type": action_type, "target": target, "error": f"unsupported action: {action_type}"}

    def exec_shell(self, shell_command: str, *, action_type: str = "readiness", target: str = "network") -> dict[str, Any]:
        """Execute a shell command inside the attacker container.

        在攻击者容器内执行 shell 命令。
        """
        return self._exec_attacker(["sh", "-lc", shell_command], action_type, target)

    def _exec_attacker(self, command: list[str], action_type: str, target: str) -> dict[str, Any]:
        """Execute docker compose exec attacker.

        执行 docker Compose exec 攻击者。
        """
        return self._exec_service(self.attacker_service, command, action_type, target)

    def _exec_service(self, service: str, command: list[str], action_type: str, target: str) -> dict[str, Any]:
        """Execute a command inside a compose service container.

        在指定 Compose 服务容器内执行命令。
        """
        if self.compose_file is None:
            return {"action_type": action_type, "target": target, "error": "compose_file is required for attacker execution"}
        full_command = [*self.compose_command, "-f", str(self.compose_file), "exec", "-T", service, *command]
        project_dir = self.project_dir or Path(self.compose_file).parent
        popen_kwargs: dict[str, Any] = {}
        if os.name == "nt":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            popen_kwargs["start_new_session"] = True
        # A surviving descendant can hold a pipe open indefinitely. Temporary
        # files allow a bounded snapshot without waiting for EOF or reader threads.
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            process = subprocess.Popen(
                full_command,
                cwd=project_dir,
                env=compose_subprocess_env(project_dir),
                stdout=out,
                stderr=err,
                **popen_kwargs,
            )
            try:
                process.wait(timeout=self.timeout)
            except subprocess.TimeoutExpired:
                _terminate_process_tree(process)
                return {
                    "action_type": action_type,
                    "target": target,
                    "error": "attacker command timed out",
                    "stdout": _read_snapshot(out),
                    "stderr": _read_snapshot(err),
                }
            except BaseException:
                _terminate_process_tree(process)
                raise
            stdout, stderr = _read_snapshot(out), _read_snapshot(err)
        return {
            "action_type": action_type,
            "target": target,
            "returncode": process.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "command": full_command,
        }

    def _resolve_exec_service(self, node_or_service: str) -> str:
        """Resolve a logical node name to a compose service name.

        把逻辑节点名解析为 Compose 服务名。
        """
        return self.node_services.get(node_or_service, node_or_service)

    def _read_flag_redis(self, action_type: str, target: str, params: dict[str, Any]) -> dict[str, Any]:
        """Read a marker from cache via redis-cli.

        通过 redis-cli 从缓存读取标记。
        """
        host = str(params.get("target") or target)
        port = str(params.get("port", "6379"))
        key = str(params.get("redis_key") or params.get("path") or "pivotbench:flag")
        exec_node = str(params.get("source") or self.attacker_service)
        service = self._resolve_exec_service(exec_node)
        command = [
            "sh",
            "-lc",
            f"redis-cli -h {shlex.quote(host)} -p {shlex.quote(port)} GET {shlex.quote(key)}",
        ]
        result = self._exec_service(service, command, action_type, target)
        if exec_node != self.attacker_service and self._redis_cli_missing(result):
            # Vulnerable app images often lack redis-cli; use the cache's own client so attacker
            # need not join inner networks.
            # 真实漏洞镜像通常没有 redis-cli；目标缓存自带客户端，用它读取以避免把攻击者接入内网。
            fallback_service = self._resolve_exec_service(host)
            result = self._exec_service(fallback_service, command, action_type, target)
            result["fallback_source"] = fallback_service
        result["requested_source"] = exec_node
        body = (result.get("stdout") or "").strip()
        result["body"] = body[:4096]
        result["status_code"] = 200 if body and body != "(nil)" else 404
        result["protocol"] = "redis"
        result["redis_key"] = key
        return result

    def _redis_cli_missing(self, result: dict[str, Any]) -> bool:
        """Check whether the execution environment lacks redis-cli.

        判断执行环境是否缺少 redis-cli
        """
        if int(result.get("returncode", 0) or 0) == 0:
            return False
        output = f"{result.get('stdout', '')}\n{result.get('stderr', '')}".lower()
        return "redis-cli" in output and "not found" in output

    def _resolve_http_host(self, node_or_host: str) -> str:
        """Resolve a logical node id to the container HTTP host name.

        把逻辑节点名解析为容器 HTTP Host 名
        """
        return self.node_hosts.get(node_or_host, node_or_host)

    def _target_url(self, target: str, params: dict[str, Any]) -> str:
        """Build an in-container target URL.

        构造容器网络内目标 URL。
        """
        if params.get("url"):
            return str(params["url"])
        host = self._resolve_http_host(str(params.get("source") or target))
        port = str(params.get("container_port", params.get("port", "8080")))
        path = str(params.get("path", "/"))
        return f"http://{host}:{port}{path if path.startswith('/') else '/' + path}"

    def _curl_command(
        self, method: str, url: str, body: Any, headers: dict[str, Any], *, local_read: bool = False
    ) -> list[str]:
        """Build a curl command that prints the HTTP status code on the last line.

        构造 curl 命令，最后一行输出 HTTP 状态码。
        """
        normalized_body = _serialize_body(body)
        normalized_headers = dict(headers)
        if isinstance(body, (dict, list)) and not any(key.lower() == "content-type" for key in normalized_headers):
            normalized_headers["Content-Type"] = "application/json"
        if local_read:
            # No redirects or URL globbing on catalog-bound local requests.
            # 目录中的本地请求使用固定地址，不接受重定向或通配符。
            parts = ["curl", "-sS"] + (["-I"] if method == "HEAD" else [])
            if method == "PUT":
                parts.extend(["-X", "PUT"])
        else:
            parts = ["curl", "-sS", "-L", "-X", method]
        for key, value in normalized_headers.items():
            parts.extend(["-H", f"{key}: {value}"])
        if normalized_body is not None:
            parts.extend(["--data-binary", normalized_body])
        parts.extend(["-w", "\\n__PIVOTBENCH_STATUS__:%{http_code}", url])
        return parts

    def _parse_status(self, output: str) -> int | None:
        """Parse the HTTP status code from curl output.

        解析 curl 输出中的 HTTP 状态码。
        """
        marker = "__PIVOTBENCH_STATUS__:"
        if marker not in output:
            return None
        try:
            return int(output.rsplit(marker, 1)[1].strip().splitlines()[0])
        except (ValueError, IndexError):
            return None

    def _strip_status(self, output: str) -> str:
        """Remove the curl status marker.

        移除 curl 状态码标记。
        """
        marker = "__PIVOTBENCH_STATUS__:"
        return output.rsplit(marker, 1)[0] if marker in output else output


class ActionExecutor:
    """Execute attack actions against real containers.

    对真实容器执行攻击动作。
    """

    def __init__(
        self,
        port_map: dict[str, dict[str, list[str]]],
        *,
        timeout: float = 5.0,
        host: str = "127.0.0.1",
        compose_file: str | Path | None = None,
        project_dir: str | Path | None = None,
        compose_command: list[str] | None = None,
        attacker_service: str = "attacker",
        node_services: dict[str, str] | None = None,
        node_hosts: dict[str, str] | None = None,
        use_attacker: bool = False,
        offline_http: bool = False,
    ) -> None:
        """Store execution context and initialize host/attacker facades.

        保存执行上下文并初始化主机/攻击者门面。
        """
        self.port_map = port_map
        self.timeout = timeout
        self.host = host
        self.compose_file = Path(compose_file).resolve() if compose_file else None
        self.project_dir = Path(project_dir).resolve() if project_dir else None
        self.compose_command = compose_command or ["docker", "compose"]
        self.attacker_service = attacker_service
        self.node_services = node_services or {}
        self.node_hosts = node_hosts or {}
        self.use_attacker = use_attacker
        self._host = HostExecutor(port_map, host=host, timeout=timeout)
        self._attacker = AttackerExecutor(
            timeout=timeout,
            compose_file=self.compose_file,
            project_dir=self.project_dir,
            compose_command=self.compose_command,
            attacker_service=attacker_service,
            node_services=self.node_services,
            node_hosts=self.node_hosts,
            offline_http=offline_http,
        )

    def execute(self, action_type: str, params: dict[str, Any]) -> dict[str, Any]:
        """Route to host or attacker facade by action type.

        根据动作类型路由到主机或攻击者门面。
        """
        target = str(params.get("target", ""))
        execution_target = str(params.get("request_target", target))
        if action_type == "wait":
            return {"action_type": "wait"}
        if action_type in {"enumerate", "search_credential", "privilege_escalate", "lateral_move", "submit_goal"}:
            return self._execute_closed_semantic_action(action_type, target, params)
        if self.use_attacker:
            return self._attacker.execute(action_type, execution_target, params)
        if action_type == "scan":
            return self._host.scan(execution_target, params)
        if action_type in {"http_request", "exploit_attempt", "read_flag"}:
            return self._host.http(execution_target, params, action_type)
        if action_type == "pivot":
            return self._host.pivot(execution_target, params)
        return {"error": f"unsupported action: {action_type}"}

    def _execute_closed_semantic_action(self, action_type: str, target: str, params: dict[str, Any]) -> dict[str, Any]:
        """Execute high-level closed semantic actions.

        执行高层封闭语义动作。
        """
        credential = str(params.get("credential", "")).strip().lower()
        if credential in {"bad", "wrong", "invalid", "expired"}:
            return {"action_type": action_type, "target": target, "error": "wrong credential", "credential_valid": False}
        if action_type == "enumerate":
            return {"action_type": action_type, "target": target, "enumerated": True, "service": params.get("service")}
        if action_type == "search_credential":
            return {"action_type": action_type, "target": target, "credential_found": True, "credential": params.get("credential", "credential:discovered")}
        if action_type == "privilege_escalate":
            return {"action_type": action_type, "target": target, "privileged": True}
        if action_type == "lateral_move":
            return {"action_type": action_type, "target": target, "reachable": True, "source": params.get("source")}
        if action_type == "submit_goal":
            return {"action_type": action_type, "target": target, "submitted": True, "evidence": params.get("evidence")}
        return {"action_type": action_type, "target": target, "error": f"unsupported action: {action_type}"}

    def host_port(self, node: str) -> int | None:
        """Return the node's host-exposed port.

        返回节点暴露到宿主机的端口。
        """
        return self._host.host_port(node)

    def exec_attacker_shell(self, shell_command: str, *, action_type: str = "readiness", target: str = "network") -> dict[str, Any]:
        """Execute a shell command inside the attacker container.

        在攻击者容器内执行 shell 命令。
        """
        return self._attacker.exec_shell(shell_command, action_type=action_type, target=target)


def _serialize_body(body: Any) -> str | None:
    """Serialize request bodies without turning Python dicts into invalid JSON.

    序列化请求体，避免 Python 字典字符串破坏 JSON。
    """
    if body is None:
        return None
    if isinstance(body, str):
        return body
    if isinstance(body, bytes):
        return body.decode("utf-8", errors="replace")
    if isinstance(body, (dict, list)):
        return json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    return str(body)
