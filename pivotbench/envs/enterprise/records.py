"""Define small business records for offline HTTP services. Writes are idempotent. Reading the
same JSON resource back establishes the resulting state.

定义离线 HTTP 服务中的小型业务记录。写入具有幂等性，只有重新读取同一 JSON 资源才能核实写入后的状态。
"""

from __future__ import annotations

import json
import re
from typing import Any, Mapping


_PATH = re.compile(r"/records/[a-zA-Z0-9_-]{1,64}\.json")
_TOKEN = re.compile(r"[a-zA-Z0-9_-]{1,64}")


def valid_record(value: Any) -> bool:
    """Check that a record has one to eight valid string key-value pairs.

    检查记录是否包含 1 至 8 对符合格式约束的字符串键值。
    """
    return isinstance(value, dict) and 1 <= len(value) <= 8 and all(
        isinstance(part, str) and _TOKEN.fullmatch(part)
        for pair in value.items() for part in pair
    )


def parse_record(value: Any) -> dict[str, str] | None:
    """Parse a record, returning None for duplicate keys or invalid responses.

    解析业务记录。遇到重复键或无效响应时返回 None。
    """
    if not isinstance(value, str) or len(value) > 2048:
        return None

    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("duplicate field")
        return dict(pairs)

    try:
        decoded = json.loads(value, object_pairs_hook=unique)
    except (ValueError, RecursionError):
        return None
    return decoded if valid_record(decoded) else None


def is_record_put(fields: Mapping[str, Any]) -> bool:
    """Check whether a request conforms to the record write schema.

    判断请求字段是否满足业务记录写入规范。
    """
    path = fields.get("path")
    return (
        fields.get("method") == "PUT" and isinstance(path, str) and bool(_PATH.fullmatch(path))
        and fields.get("headers") == {"Content-Type": "application/json"}
        and valid_record(fields.get("body"))
        and not fields.keys() - {"target", "port", "method", "path", "headers", "body"}
    )


def record_read(fields: Mapping[str, Any]) -> dict[str, Any]:
    """Build a read request for the same record to verify the result of a write.

    构造读取同一条业务记录的请求，供写入后核对。
    """
    return {"target": fields["target"], "method": "GET", "path": fields["path"],
            "port": int(fields.get("port", 8080)), "headers": {}}


def record_enabled(node: Mapping[str, Any], fields: Mapping[str, Any]) -> bool:
    """Check whether this node permits the declared record request.

    检查节点是否允许该业务记录请求。
    """
    services = (node.get("capabilities") or {}).get("services") or ()
    return any(
        isinstance(service, dict) and service.get("protocol") == "http"
        and str(service.get("port")) == str(int(fields.get("port", 8080)))
        and isinstance(service.get("records"), list) and fields.get("path") in service["records"]
        for service in services
    )


def confirmed_record(fields: Mapping[str, Any], result: Mapping[str, Any], validator: Any) -> bool:
    """Check a fresh GET response from the executor, never replay the write.

    通过重新读取核实记录内容，避免再次写入改变状态。
    """
    return (
        not result.get("error") and result.get("returncode", 0) == 0
        and result.get("status_code") == 200 and parse_record(result.get("body")) == fields["body"]
        and validator.evaluate("http_request", fields["target"], {**result, **record_read(fields)})
    )


def simulate_record(fields: Mapping[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
    """Derive ephemeral record state only from this episode's verified writes.

    仅通过本回合已验证的写入推导临时记录状态。
    """
    saved = next((
        event["body"] for event in reversed(events)
        if event.get("type") == "http_request" and event.get("method") == "PUT"
        and event.get("success") is True and event.get("trusted") is True
        and event.get("target") == fields["target"] and event.get("path") == fields["path"]
        and event.get("port") == int(fields.get("port", 8080)) and valid_record(event.get("body"))
    ), None)
    if fields["method"] == "PUT":
        return {"status_code": 201 if saved is None else 204, "body": ""}
    return simulated_record_response(saved)


def simulated_record_response(saved: Mapping[str, str] | None) -> dict[str, Any]:
    """Describe the simulator's tentative state without adding a trusted event.

    描述模拟器中的暂定状态，无须添加已验证事件。
    """
    if saved is None:
        return {"status_code": 404, "body": ""}
    return {"status_code": 200, "body": json.dumps(saved, separators=(",", ":"))}
