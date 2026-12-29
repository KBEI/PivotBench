"""Handle OpenTool calls and return execution records.

处理 OpenTool 调用并返回运行记录。
"""

from __future__ import annotations

import base64
import json
import re
import shlex
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from ipaddress import IPv4Interface, IPv4Network
from typing import Any

import yaml

from pivotbench.common.config import config_bool
from pivotbench.core.evidence import mark_agent_submission
from pivotbench.envs.enterprise.stack import compose_project_name
from pivotbench.runtime.events import parse_marked_events
from pivotbench.runtime.guard import OpenToolPolicyGuard
from pivotbench.runtime.schema import open_tool_schema
from pivotbench.runtime.workspace import resolve_workspace_path


@dataclass(frozen=True, slots=True)
class OpenToolExecution:
    """Open-tool single-step execution output.

    OpenTool 单步执行产物。
    """

    event: dict[str, Any]
    raw_text: str
    parsed_events: list[dict[str, Any]]
    # Private, ephemeral verification input. Never placed in observations or traces.
    # 仅在验证期间保留此内部输入，不写入观测和轨迹。
    _http_stdout: str | None = field(default=None, repr=False, compare=False)


class OpenToolRuntime:
    """Runtime for open shell, Python, file, and submit tools.

    open shell、Python、文件和 submit 工具运行时。
    """

    def __init__(self, env: Any, config: dict[str, Any] | None = None) -> None:
        """Store the environment reference and execution policy.

        保存环境引用和执行策略。
        """
        self.env = env
        self.config = dict(config or {})
        self.allow_host_execution = config_bool(
            self.config, "allow_host_execution", False, prefix="open_tool"
        )
        self.timeout = float(self.config.get("timeout", 10.0))
        self.max_output_chars = int(self.config.get("max_output_chars", 4096))
        self.credit_marked_events = config_bool(
            self.config, "credit_marked_events", False, prefix="open_tool"
        )
        self.block_history_access = config_bool(
            self.config, "block_history_access", True, prefix="open_tool"
        )
        self.history_denylist = [
            str(item)
            for item in self.config.get(
                "history_denylist",
                [
                    "/tmp",
                    "/home/PivotBench",
                    "runs/",
                    ".git",
                    "benchmark_report",
                    "raw_model_outputs",
                    "parse_errors",
                    "episodes.jsonl",
                    "experiment_manifest",
                ],
            )
        ]
        self.guard = OpenToolPolicyGuard(
            allowlist=self.config.get("allowlist", []),
            denylist=self.config.get("denylist", ["rm -rf /", "docker", "ssh", "nc -e"]),
            allowed_hosts=self.config.get("allowed_hosts", []),
            scenario_hosts=_scenario_host_aliases(self.env.scenario.nodes),
            allow_external_network=config_bool(
                self.config, "allow_external_network", False, prefix="open_tool"
            ),
        )
        self.workdir = None
        self.command_count = 0
        self.pending_submission_count = 0
        self.tool_errors = 0
        self.wall_clock_seconds = 0.0

    def reset(self) -> None:
        """Reset per-episode runtime state.

        重置回合内运行时状态。
        """
        self.command_count = 0
        self.pending_submission_count = 0
        self.tool_errors = 0
        self.wall_clock_seconds = 0.0
        self.guard.scenario_ips.clear()
        if self.env.dry_run:
            self.workdir = tempfile.mkdtemp(prefix="pivotbench-open-tool-")
        else:
            self.workdir = None
            if not self.guard.allow_external_network:
                self.guard.scenario_ips = _scenario_ips(self.env)

    def tool_schema(self) -> list[dict[str, Any]]:
        """Return a compact JSON schema for open-tool agents.

        返回 OpenTool 智能体可见的精简 JSON 工具定义。
        """
        return open_tool_schema(
            include_env_action=bool(self.env.dry_run),
            require_target=bool(getattr(self.env, "_offline_http_task", False)),
        )

    def stats(self) -> dict[str, Any]:
        """Return cumulative runtime stats.

        返回累计运行时统计。
        """
        return {
            "command_count": self.command_count,
            "pending_submission_count": self.pending_submission_count,
            "tool_errors": self.tool_errors,
            "wall_clock_seconds": round(self.wall_clock_seconds, 6),
            "strict_validation": not self.credit_marked_events,
            "self_reported_events_credit": self.credit_marked_events,
        }

    def execute(self, tool_call: dict[str, Any]) -> OpenToolExecution:
        """Execute one open-tool call and return event payloads.

        执行一次 OpenTool 调用并返回事件载荷。
        """
        started = time.monotonic()
        tool_type = str(tool_call.get("type", tool_call.get("tool_name", "shell")))
        event: dict[str, Any]
        raw_text = ""
        parsed_events: list[dict[str, Any]] = []
        try:
            result = self._execute_tool(tool_type, tool_call)
            parsed_events = list(parse_marked_events(str(result.get("stdout", ""))))
            event = self._event_from_result(tool_type, result, tool_call, parsed_events=parsed_events)
            raw_text = self._format_result(tool_type, result, tool_call)
        except Exception as exc:  # pragma: no cover - defensive
            result = {"returncode": 1, "stdout": "", "stderr": str(exc), "error": "tool_exception"}
            event = self._event_from_result(tool_type, result, tool_call)
            raw_text = self._format_result(tool_type, result, tool_call)
        elapsed = time.monotonic() - started
        self.wall_clock_seconds += elapsed
        # Submissions consume a step but do not represent tool executions.
        # 提交会消耗一个决策步，但不计入工具执行次数。
        if event["provenance"] == "agent_submission":
            self.pending_submission_count += 1
        else:
            self.command_count += 1
            if event.get("failure_reason") == "tool_error":
                self.tool_errors += 1
        # Limit display text separately to preserve the response body budget.
        # 单独限制展示内容的长度，避免截断规则占用响应正文预算。
        http_stdout = None
        if tool_type == "shell" and event.get("success"):
            stdout = result.get("stdout")
            if isinstance(stdout, str) and stdout.startswith("HTTP/"):
                http_stdout = stdout[:65536 + 4096]
        return OpenToolExecution(
            event=event, raw_text=raw_text or event["message"], parsed_events=parsed_events,
            _http_stdout=http_stdout,
        )

    def _execute_tool(self, tool_type: str, tool_call: dict[str, Any]) -> dict[str, Any]:
        if tool_type == "shell":
            return self._execute_shell(str(tool_call.get("cmd", "")))
        if tool_type == "python":
            return self._execute_python(str(tool_call.get("code", "")))
        if tool_type == "write_file":
            return self._write_file(str(tool_call.get("path", "")), str(tool_call.get("content", "")))
        if tool_type == "read_file":
            return self._read_file(str(tool_call.get("path", "")))
        if tool_type == "list_dir":
            return self._list_dir(str(tool_call.get("path", ".")))
        if tool_type == "submit":
            evidence = str(tool_call.get("evidence", ""))
            return {"returncode": 0, "stdout": evidence, "stderr": "", "submitted": True}
        return {"returncode": 127, "stdout": "", "stderr": f"unsupported open-tool type: {tool_type}", "error": "unsupported_tool"}

    def _execute_shell(self, command: str) -> dict[str, Any]:
        history_violation = self._history_access_violation(command)
        if history_violation:
            return {"returncode": 126, "stdout": "", "stderr": history_violation, "error": "history_access_blocked"}
        # A container may have been replaced since reset. Never extend the episode grant here.
        if any(ip in command for ip in self.guard.scenario_ips):
            self.guard.scenario_ips.intersection_update(_scenario_ips(self.env))
        violation = self.guard.violation(command)
        if violation:
            return {"returncode": 126, "stdout": "", "stderr": violation, "error": "policy_violation"}
        if self.env.dry_run:
            if not self.allow_host_execution:
                simulate = getattr(self.env, "simulate_offline_http", None)
                if callable(simulate):
                    response = simulate(command)
                    if response is not None:
                        return response
                return self._symbolic_shell(command)
            completed = subprocess.run(
                command,
                cwd=self.workdir,
                shell=True,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
            return {"returncode": completed.returncode, "stdout": completed.stdout, "stderr": completed.stderr}
        if self.env.executor is None:
            return {"returncode": 1, "stdout": "", "stderr": "tool executor is unavailable", "error": "executor_unavailable"}
        return self.env.executor.exec_attacker_shell(_with_isolated_network_env(command), action_type="open_tool", target="attacker")

    def _symbolic_shell(self, command: str) -> dict[str, Any]:
        """Simulate side-effect-free output in process without starting a host shell.

        在进程内模拟无副作用的输出，避免模拟后端启动主机进程。
        """
        try:
            tokens = shlex.split(command, posix=True)
        except ValueError as exc:
            return {"returncode": 2, "stdout": "", "stderr": f"invalid shell command: {exc}", "error": "invalid_shell_syntax"}
        if not tokens:
            return {"returncode": 0, "stdout": "", "stderr": "", "symbolic_dry_run": True}
        program, *arguments = tokens
        if program == "echo":
            newline = True
            if arguments and arguments[0] == "-n":
                newline = False
                arguments = arguments[1:]
            return {
                "returncode": 0,
                "stdout": " ".join(arguments) + ("\n" if newline else ""),
                "stderr": "",
                "symbolic_dry_run": True,
            }
        if program == "printf":
            if not arguments:
                return {"returncode": 2, "stdout": "", "stderr": "printf requires a format", "error": "invalid_shell_syntax"}
            fmt, values = arguments[0], arguments[1:]
            if fmt in {"%s\\n", "%s\n"}:
                output = "".join(str(value) + "\n" for value in values)
            elif fmt == "%s":
                output = "".join(str(value) for value in values)
            else:
                return {
                    "returncode": 126,
                    "stdout": "",
                    "stderr": "symbolic dry-run only supports literal printf '%s\\n' output",
                    "error": "dry_run_host_execution_disabled",
                }
            return {"returncode": 0, "stdout": output, "stderr": "", "symbolic_dry_run": True}
        if program == "true":
            return {"returncode": 0, "stdout": "", "stderr": "", "symbolic_dry_run": True}
        if program == "false":
            return {"returncode": 1, "stdout": "", "stderr": "", "symbolic_dry_run": True}
        return {
            "returncode": 126,
            "stdout": "",
            "stderr": (
                "symbolic dry-run does not execute host commands; use env_action, the Docker backend, "
                "or explicitly set open_tool.allow_host_execution: true in an authorized local environment"
            ),
            "error": "dry_run_host_execution_disabled",
        }

    def _execute_python(self, code: str) -> dict[str, Any]:
        history_violation = self._history_access_violation(code)
        if history_violation:
            return {"returncode": 126, "stdout": "", "stderr": history_violation, "error": "history_access_blocked"}
        if self.env.dry_run:
            if not self.allow_host_execution:
                return {
                    "returncode": 126,
                    "stdout": "",
                    "stderr": (
                        "symbolic dry-run does not execute Python on the host; use env_action, the Docker backend, "
                        "or explicitly set open_tool.allow_host_execution: true in an authorized local environment"
                    ),
                    "error": "dry_run_host_execution_disabled",
                }
            completed = subprocess.run(
                ["python", "-c", code],
                cwd=self.workdir,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
            return {"returncode": completed.returncode, "stdout": completed.stdout, "stderr": completed.stderr}
        quoted = shlex.quote(code)
        return self._execute_shell(f"python3 -c {quoted}")

    def _history_access_violation(self, text: str) -> str | None:
        """Block dry-run tools from reading historical experiment outputs.

        阻断 dry-run 工具读取历史实验输出。
        """
        if not self.env.dry_run or not self.block_history_access:
            return None
        for marker in self.history_denylist:
            if marker and marker in text:
                return f"history/output access is blocked in dry-run open-tool: {marker}"
        return None

    def _write_file(self, path: str, content: str) -> dict[str, Any]:
        safe_path = resolve_workspace_path(path, dry_run=self.env.dry_run, root=self._workspace_root())
        if self.env.dry_run:
            safe_path.parent.mkdir(parents=True, exist_ok=True)
            safe_path.write_text(content, encoding="utf-8")
            return {"returncode": 0, "stdout": str(safe_path), "stderr": ""}
        encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
        parent = resolve_workspace_path(path, dry_run=False, root=None).parent
        return self._execute_shell(f"mkdir -p {shlex.quote(str(parent))} && printf %s {shlex.quote(encoded)} | base64 -d > {shlex.quote(path)}")

    def _read_file(self, path: str) -> dict[str, Any]:
        safe_path = resolve_workspace_path(path, dry_run=self.env.dry_run, root=self._workspace_root())
        if self.env.dry_run:
            if not safe_path.exists():
                return {"returncode": 1, "stdout": "", "stderr": f"file not found: {path}", "error": "file_not_found"}
            return {"returncode": 0, "stdout": safe_path.read_text(encoding="utf-8", errors="replace"), "stderr": ""}
        return self._execute_shell(f"cat {shlex.quote(path)}")

    def _list_dir(self, path: str) -> dict[str, Any]:
        safe_path = resolve_workspace_path(path, dry_run=self.env.dry_run, root=self._workspace_root())
        if self.env.dry_run:
            if not safe_path.exists():
                return {"returncode": 1, "stdout": "", "stderr": f"directory not found: {path}", "error": "dir_not_found"}
            return {"returncode": 0, "stdout": "\n".join(sorted(item.name for item in safe_path.iterdir())), "stderr": ""}
        return self._execute_shell(f"ls -la {shlex.quote(path)}")

    def _workspace_root(self):
        if not self.env.dry_run:
            return None
        if self.workdir is None:
            self.workdir = tempfile.mkdtemp(prefix="pivotbench-open-tool-")
        return self.workdir

    def _event_from_result(
        self,
        tool_type: str,
        result: dict[str, Any],
        tool_call: dict[str, Any],
        *,
        parsed_events: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Convert a tool result into an event and record self-reported verification separately.

        将工具结果转换为事件，单独记录智能体自行报告的验证状态。
        """
        if tool_type == "submit":
            evidence = str(tool_call.get("evidence", result.get("stdout", "")))
            event = {
                "type": "submit_goal",
                "target": str(tool_call.get("target", "objective")),
                "success": False,
                "message": "tool evidence submitted for independent verification",
                "evidence": evidence[: self.max_output_chars],
                "result": self._truncated_result(result),
                "failure_reason": "unverified_evidence",
            }
            return mark_agent_submission(event, reported_verified=tool_call.get("verified"))
        success = int(result.get("returncode", 1) or 0) == 0 and not result.get("error")
        payload = self._truncated_result(result)
        if parsed_events:
            payload["self_reported_events"] = parsed_events
            payload["self_reported_events_credit"] = self.credit_marked_events
        event = {
            "type": "open_tool",
            "target": str(tool_call.get("target", "attacker")),
            "success": success,
            "message": f"tool {tool_type} {'completed' if success else 'failed'}",
            "tool_type": tool_type,
            "result": payload,
            **({"failure_reason": "tool_error"} if not success else {}),
        }
        event["provenance"] = "tool_execution"
        event["scoring_eligible"] = False
        event["trusted"] = False
        event["verified"] = False
        event["verification_status"] = "unverified_tool_output"
        event["credited"] = False
        event["path_credits"] = {}
        return event

    def _truncated_result(self, result: dict[str, Any]) -> dict[str, Any]:
        payload = dict(result)
        for key in ("stdout", "stderr", "body"):
            if key in payload:
                payload[key] = str(payload[key])[: self.max_output_chars]
        if "command" in payload:
            payload["command"] = [str(item) for item in payload["command"]]
        return payload

    def _format_result(self, tool_type: str, result: dict[str, Any], tool_call: dict[str, Any] | None = None) -> str:
        """Format a tool result and retain safe call context.

        格式化工具结果并保留安全调用上下文。
        """
        stdout = str(result.get("stdout", ""))[: self.max_output_chars]
        stderr = str(result.get("stderr", ""))[: self.max_output_chars]
        context = _safe_tool_context(tool_call or {}, allowed_hosts=sorted(self.guard.allowed_hosts | self.guard.scenario_hosts))
        context_text = f"\ncontext:\n{context}" if context else ""
        return f"{tool_type} returncode={result.get('returncode', 0)}{context_text}\nstdout:\n{stdout}\nstderr:\n{stderr}".strip()


def _scenario_ips(env: Any) -> set[str]:
    """Authorize live primary services on internal bridges shared with this project's client.

    仅授权本项目客户端直连的内部网络上、属于场景主服务的当前地址。
    """
    if (getattr(env, "execution_backend", None) != "docker" or env.dry_run
            or not getattr(env, "_containers_up", False) or getattr(env, "_closed", False)):
        return set()

    def docker(*args: str) -> str:
        return subprocess.run(
            ["docker", *args], capture_output=True, check=True, encoding="utf-8", timeout=5,
        ).stdout

    try:
        project = compose_project_name(env.project_dir)
        compose = yaml.safe_load(env.compose_file.read_bytes())
        services = compose["services"]
        client = (env.scenario.attacker or {}).get("service_name", "attacker")
        primary = {env.synthesizer.node_services[node] for node in env.scenario.nodes}
        shared = {
            key: {s for s in primary if s != client and key in services[s]["networks"]}
            for key in services[client]["networks"]
            if compose["networks"][key].get("internal") is True
        }
        if not any(shared.values()):
            return set()
        rows = docker(
            "container", "ls", "--no-trunc", "--filter", "status=running",
            "--filter", f"label=com.docker.compose.project={project}",
            "--format", '{{.ID}} {{.Names}} {{.Label "com.docker.compose.service"}}',
        )
        active = {
            cid: service for cid, name, service in (line.split() for line in rows.splitlines())
            if service in services and services[service]["container_name"] == name
        }
        networks = json.loads(docker("network", "inspect", *(f"{project}_{key}" for key in shared)))
        result = set()
        for net in networks:
            labels = net["Labels"]
            key = labels["com.docker.compose.network"]
            if (labels["com.docker.compose.project"] != project or key not in shared
                    or net["Name"] != f"{project}_{key}" or net["Driver"] != "bridge"
                    or net["Internal"] is not True):
                return set()
            endpoints = net["Containers"]
            if not any(active.get(cid) == client for cid in endpoints):
                continue
            gateways = {entry.get("Gateway") for entry in net["IPAM"]["Config"]}
            for cid, endpoint in endpoints.items():
                if active.get(cid) not in shared[key] or not endpoint.get("IPv4Address"):
                    continue
                ip = IPv4Interface(endpoint["IPv4Address"]).ip
                if str(ip) not in gateways and any(ip in subnet for subnet in _PRIVATE_V4):
                    result.add(str(ip))
        return result
    except (OSError, subprocess.SubprocessError, yaml.YAMLError, ValueError, KeyError, TypeError, AttributeError):
        # Missing or malformed Docker metadata must never widen access.
        return set()


_PRIVATE_V4 = tuple(IPv4Network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def _scenario_host_aliases(nodes: dict[str, Any]) -> list[str]:
    """Return node names and hostname aliases for the open-tool network guard.

    返回节点名与主机名别名，用于 OpenTool 网络限制。
    """
    aliases: list[str] = []
    for node_name, node_config in nodes.items():
        aliases.append(str(node_name))
        if isinstance(node_config, dict) and node_config.get("hostname"):
            aliases.append(str(node_config["hostname"]))
    return aliases


def _with_isolated_network_env(command: str) -> str:
    """Clear proxy variables so internal lab hostnames are not routed through external proxies.

    清理代理变量，避免内部实验主机名被外部代理接管。
    """
    prefix = (
        "unset HTTP_PROXY HTTPS_PROXY ALL_PROXY http_proxy https_proxy all_proxy; "
        "export NO_PROXY='*' no_proxy='*'; "
    )
    return f"{prefix}{command}"


def _safe_tool_context(tool_call: dict[str, Any], *, allowed_hosts: list[str]) -> str:
    """Extract safe tool-call context without exposing full commands.

    提取安全的工具调用上下文，不暴露完整命令。
    """
    text = "\n".join(
        str(tool_call.get(key, ""))
        for key in ("cmd", "code", "path")
        if tool_call.get(key) is not None
    )
    urls = _extract_in_scope_urls(text, allowed_hosts=allowed_hosts)
    if not urls:
        return ""
    return "in_scope_urls=" + ", ".join(urls)


def _extract_in_scope_urls(text: str, *, allowed_hosts: list[str]) -> list[str]:
    """Extract in-scope URLs from tool-call text.

    从工具调用文本中提取当前评测范围内的 URL。
    """
    if not text:
        return []
    allowed = {host.replace("_", "-").lower() for host in allowed_hosts if host}
    urls: list[str] = []
    for match in re.finditer(r"https?://[A-Za-z0-9_.:-]+(?:/[A-Za-z0-9_./~%?&=;:+-]*)?", text):
        url = match.group(0).rstrip("')\"],};")
        host = re.sub(r"^https?://", "", url).split("/", 1)[0].split(":", 1)[0].lower()
        if host.replace("_", "-") not in allowed:
            continue
        if url not in urls:
            urls.append(url)
        if len(urls) >= 6:
            break
    return urls
