"""Check tool calls against the runtime policy.

检查工具调用是否符合运行策略。
"""

from __future__ import annotations

import re
from typing import Iterable
from urllib.parse import urlparse


class OpenToolPolicyGuard:
    """Validate shell commands against allowlist, denylist, and network policy.

    按 allowlist、denylist 和网络策略校验 shell 命令。
    """

    def __init__(
        self,
        *,
        allowlist: Iterable[str] = (),
        denylist: Iterable[str] = (),
        allowed_hosts: Iterable[str] = (),
        scenario_hosts: Iterable[str] = (),
        allow_external_network: bool = False,
    ) -> None:
        self.allowlist = [str(item) for item in allowlist]
        self.denylist = [str(item) for item in denylist]
        self.allowed_hosts = {str(item) for item in allowed_hosts}
        self.scenario_hosts = {str(item) for item in scenario_hosts}
        self.allow_external_network = bool(allow_external_network)
        # Only the runtime may populate this set. Keep it out of policy observations.
        self.scenario_ips: set[str] = set()

    def violation(self, command: str) -> str | None:
        """Return a rejection reason, or None when the command is allowed.

        返回拒绝原因；允许时返回 None。
        """
        if self.allowlist and not any(item in command for item in self.allowlist):
            return "command rejected by allowlist"
        for item in self.denylist:
            if item and item in command:
                return f"command rejected by denylist: {item}"
        if not self.allow_external_network:
            external = self.external_host(command)
            if external:
                return f"external network access is blocked: {external}"
        return None

    def external_host(self, command: str) -> str | None:
        """Return the first blocked HTTP(S) host found in a command.

        返回命令中第一个被阻断的 HTTP(S) 主机。
        """
        allowed = self.allowed_hosts | self.scenario_hosts | {"localhost", "127.0.0.1", "0.0.0.0"}
        for match in re.finditer(r"""https?://([^/\s?#'"]+)""", command, re.IGNORECASE):
            try:
                host = urlparse(match.group(0)).hostname
            except ValueError:
                return "invalid URL host"
            if not host:
                return "invalid URL host"
            if _is_shell_variable_host(host):
                continue
            if host not in allowed and host not in self.scenario_ips:
                return host
        return None


def _is_shell_variable_host(host: str) -> bool:
    """Check whether a URL host contains shell/printf placeholders to avoid static-guard false
    positives.

    判断 URL 主机是否含 shell/printf 占位符，避免静态 guard 误伤。
    """
    return "$" in host or "{" in host or "}" in host or "%" in host
