"""Marked event helpers shared by Open-Tool runtime and baselines.

为 OpenTool 运行时和基线策略提供带标记事件的读写方法。
"""

from __future__ import annotations

import json
from typing import Any

EVENT_PREFIX = "PIVOTBENCH_EVENT:"


def parse_marked_events(output: str) -> list[dict[str, Any]]:
    """Parse lines prefixed with PIVOTBENCH_EVENT into benchmark events.

    将以 PIVOTBENCH_EVENT 开头的行解析为评测事件。
    """
    events: list[dict[str, Any]] = []
    for line in output.splitlines():
        if not line.startswith(EVENT_PREFIX):
            continue
        try:
            event = json.loads(line[len(EVENT_PREFIX) :])
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and "type" in event:
            event.setdefault("success", True)
            event.setdefault("message", f"open-tool emitted {event['type']}")
            events.append(event)
    return events


def marked_event_line(event: dict[str, Any]) -> str:
    """Serialize one benchmark event as a marked stdout line.

    将一个评测事件序列化为带标记的标准输出行。
    """
    return f"{EVENT_PREFIX}{json.dumps(event, separators=(',', ':'))}"
