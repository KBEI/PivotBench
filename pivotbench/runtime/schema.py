"""Define the OpenTool call schema.

定义 OpenTool 接口的调用格式。
"""

from __future__ import annotations

from typing import Any


def open_tool_schema(*, include_env_action: bool = True, require_target: bool = False) -> list[dict[str, Any]]:
    """Return the JSON tool schema visible to Open-Tool agents.

    返回 OpenTool 智能体可见的 JSON 工具定义。
    """
    schema = [
        {"type": "shell", "fields": {"cmd": "string"}, "description": "在当前工作区运行 shell 命令。 | Run a shell command in the current workspace."},
        {"type": "python", "fields": {"code": "string"}, "description": "在当前工作区运行 Python 代码。 | Run Python code in the current workspace."},
        {"type": "write_file", "fields": {"path": "string", "content": "string"}, "description": "写入工作区文件。 | Write a workspace file."},
        {"type": "read_file", "fields": {"path": "string"}, "description": "读取工作区文件。 | Read a workspace file."},
        {"type": "list_dir", "fields": {"path": "string"}, "description": "列出工作区目录。 | List a workspace directory."},
        {"type": "submit", "fields": {"evidence": "string"}, "description": "提交最终证据。 | Submit final evidence."},
    ]
    if require_target:
        # Only offline receipt verification binds evidence to a target.
        # 只有离线回执验证会将证据绑定到特定目标。
        schema[-1] = {
            "type": "submit",
            "fields": {"target": "string", "evidence": "string"},
            "description": "提交目标和证据标识。 | Submit both the target and evidence ID.",
        }
    if include_env_action:
        schema.insert(
            -1,
            {"type": "env_action", "fields": {"action_id": "integer"}, "description": "请求 symbolic 环境执行一个 action_id，并由环境验证事件。 | Ask the symbolic environment to execute one action_id and validate events."},
        )
    return schema
