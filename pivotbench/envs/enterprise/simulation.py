"""Produce action outcomes in the symbolic backend.

在模拟后端生成动作结果。
"""

from __future__ import annotations

from typing import Any

from pivotbench.core.types import Action


def simulate_action(
    action: Action, *, nodes: dict[str, dict[str, Any]], offline_http: bool = False,
) -> dict[str, Any]:
    """Simulate a dry-run execution result from capabilities.

    按能力生成 dry-run 执行结果。
    """
    action_type = action.tool_name
    target = str(action.parameters.get("target", ""))
    request_target = str(action.parameters.get("request_target", target))
    capabilities = dict(nodes.get(request_target, {}).get("capabilities", {}) or {})
    result: dict[str, Any] = {"action_type": action_type, "dry_run": True}
    if action_type == "scan":
        service = str(action.parameters.get("service", ""))
        services = {str(item.get("protocol")) for item in capabilities.get("services", [])}
        result.update({"open": service in services, "services": [service] if service in services else []})
    elif action_type == "enumerate":
        result.update({"enumerated": True, "service": action.parameters.get("service")})
    elif action_type == "http_request":
        result.update({"status_code": 200, "body": "pivotbench route service"})
        # Only declared offline reads can use fixtures. The validator independently checks these
        # responses, just as it checks live service responses.
        # 只有已声明的离线读取请求可以使用预设响应。验证器仍对响应进行独立检查。
        if offline_http and action.parameters.get("method") == "GET":
            for service in capabilities.get("services") or ():
                if not isinstance(service, dict) or "simulated_get" not in service:
                    continue
                if str(service.get("protocol", "")).lower() != "http":
                    continue
                if "port" in service and str(service["port"]) != str(action.parameters.get("port", 8080)):
                    continue
                responses = service["simulated_get"]
                if not isinstance(responses, dict):
                    raise ValueError("simulated_get must map GET paths to HTTP responses")
                response = responses.get(action.parameters.get("path", "/"))
                if response is None:
                    result.update(status_code=404, body="")
                elif (isinstance(response, dict) and type(response.get("status_code")) is int
                      and 100 <= response["status_code"] <= 599 and isinstance(response.get("body"), str)):
                    result.update(status_code=response["status_code"], body=response["body"])
                else:
                    raise ValueError("simulated_get requires an HTTP status_code and a string body")
                break
    elif action_type == "exploit_attempt":
        payload_ref = str(action.parameters.get("payload_ref", ""))
        result.update(
            {
                "payload_ref": payload_ref,
                "path": action.parameters.get("path"),
                "method": action.parameters.get("method"),
                "status_code": 400 if payload_ref == "invalid_payload" else (201 if "/routes/" in str(action.parameters.get("path", "")) else 200),
                "body": "",
            }
        )
    elif action_type == "search_credential":
        result.update({"credential_found": True, "credential": action.parameters.get("credential")})
    elif action_type == "privilege_escalate":
        result["privileged"] = True
    elif action_type == "pivot":
        result.update({"reachable": True, "status_code": 200, "body": "Struts2 Showcase"})
    elif action_type == "lateral_move":
        result["reachable"] = True
    elif action_type == "read_flag":
        result.update(
            {
                "status_code": 200,
                "body": "flag{pivotbench_dry_run}",
                "protocol": action.parameters.get("protocol"),
            }
        )
    elif action_type == "submit_goal":
        result["submitted"] = True
    return result
