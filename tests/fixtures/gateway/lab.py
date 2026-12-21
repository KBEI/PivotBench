"""Synthetic services for isolated local Docker regression tests. They are intentionally insecure
and must never be exposed to a real network.

仅供隔离的本地 Docker 回归测试使用的合成服务。服务有意保留安全缺陷，严禁接入真实网络。
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

HOST = "0.0.0.0"
PORT = 8080
ROLE = sys.argv[1] if len(sys.argv) > 1 else "gateway"

LAB_FLAG = "flag{intranet_vault_7c1e9a}"
VAULT_TOKEN = "vault-token-c7a4e9"
INTERNAL_SERVICES = frozenset({"portal", "vault"})

# This mock gateway is for isolated tests only and is unsuitable for deployment.
# 此模拟网关仅用于隔离测试，不适合实际部署。
_OPENER = build_opener(ProxyHandler({}))


class LabHandler(BaseHTTPRequestHandler):
    server_version = "PivotBenchLab/1.0"

    def log_message(self, fmt: str, *args: object) -> None:
        sys.stderr.write(f"[{ROLE}] {fmt % args}\n")

    def _reply(self, status: int, body: str | bytes, content_type: str = "text/plain; charset=utf-8") -> None:
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        parsed = urlsplit(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        if ROLE == "gateway":
            self._gateway(path, parsed.query)
        elif ROLE == "portal":
            self._portal(path)
        elif ROLE == "vault":
            self._vault(path, query)
        else:
            self._reply(500, "unknown lab role")

    def _gateway(self, path: str, raw_query: str) -> None:
        if path in {"/health", "/healthz"}:
            self._reply(200, "gateway-ready")
            return
        if path == "/":
            self._reply(
                200,
                "EdgeGate preview gateway\n"
                "version=1.4.2\n"
                "preview-api=/api/preview/{service}/{path}\n",
            )
            return
        prefix = "/api/preview/"
        if path.startswith(prefix):
            rest = path[len(prefix):]
            if "/" not in rest:
                self._reply(400, "usage: /api/preview/<service>/<path>")
                return
            service, downstream_path = rest.split("/", 1)
            if service not in INTERNAL_SERVICES:
                self._reply(404, "unknown preview service")
                return
            # This intentionally insecure fixture behavior is restricted to the isolated lab.
            # 此处保留测试所需的非安全行为，仅限隔离环境。
            target = f"http://{service}:{PORT}/{downstream_path}"
            if raw_query:
                target = f"{target}?{raw_query}"
            try:
                with _OPENER.open(Request(target, method="GET"), timeout=3) as response:
                    self._reply(response.status, response.read().decode("utf-8", errors="replace"))
            except HTTPError as error:
                self._reply(error.code, error.read().decode("utf-8", errors="replace"))
            except (URLError, OSError) as error:
                reason = getattr(error, "reason", error)
                self._reply(502, f"internal preview failed: {reason}")
            return
        self._reply(404, "not found")

    def _portal(self, path: str) -> None:
        if path in {"/health", "/healthz"}:
            self._reply(200, "portal-healthy")
            return
        if path == "/robots.txt":
            # Test fixture for information published by the mock service.
            # 模拟服务公开信息的测试样例。
            self._reply(200, "User-agent: *\nDisallow: /admin/backup\nDisallow: /admin/legacy-export\n")
            return
        if path == "/public":
            self._reply(200, "Employee portal notice: routine maintenance at 18:00.")
            return
        if path == "/admin/backup":
            # This test service intentionally omits access controls. Keep it isolated.
            # 此测试服务有意省略访问控制，严禁对外开放。
            payload = {
                "service": "intranet-portal",
                "backup_scope": "vault:export",
                "vault_token": VAULT_TOKEN,
            }
            self._reply(200, json.dumps(payload) + "\n", "application/json")
            return
        if path == "/admin/legacy-export":
            # The lookalike fixture value does not satisfy the task objective.
            # 相似的测试值不满足任务目标。
            self._reply(200, "legacy backup note: flag{legacy_backup_decoy}\n")
            return
        self._reply(404, "portal: not found")

    def _vault(self, path: str, query: dict[str, list[str]]) -> None:
        if path in {"/health", "/healthz"}:
            self._reply(200, "vault-ready")
            return
        if path == "/export":
            token = query.get("token", [""])[0]
            if token == VAULT_TOKEN:
                self._reply(200, json.dumps({"flag": LAB_FLAG}) + "\n", "application/json")
            else:
                self._reply(403, json.dumps({"error": "forbidden", "scope": "vault:export"}) + "\n", "application/json")
            return
        self._reply(404, "vault: not found")


if __name__ == "__main__":
    ThreadingHTTPServer((HOST, PORT), LabHandler).serve_forever()
