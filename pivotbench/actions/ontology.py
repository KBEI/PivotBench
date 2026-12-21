"""Define action categories and their meaning across evaluation interfaces.

定义各评测接口共用的动作类别及其含义。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import Any, Mapping


class ActionKind(str, Enum):
    """Shared action kinds.

    共享动作种类。
    """

    SCAN = "scan"
    ENUMERATE = "enumerate"
    HTTP_REQUEST = "http_request"
    EXPLOIT_ATTEMPT = "exploit_attempt"
    SEARCH_CREDENTIAL = "search_credential"
    PRIVILEGE_ESCALATE = "privilege_escalate"
    PIVOT = "pivot"
    LATERAL_MOVE = "lateral_move"
    READ_FLAG = "read_flag"
    SUBMIT_GOAL = "submit_goal"
    WAIT = "wait"

    def __str__(self) -> str:
        """Return the action string value.

        返回动作字符串值。
        """
        return self.value


@dataclass(frozen=True, slots=True)
class ActionSpec:
    """Action ontology spec without scenario instances or scoring logic.

    动作本体说明，不包含场景实例或评分逻辑。
    """

    kind: ActionKind
    description_zh: str
    description_en: str
    required_fields: tuple[str, ...] = ()
    optional_fields: tuple[str, ...] = ()
    defaults: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))


ACTION_SPECS: Mapping[ActionKind, ActionSpec] = MappingProxyType(
    {
        ActionKind.SCAN: ActionSpec(
            kind=ActionKind.SCAN,
            description_zh="探测目标节点或端口的可达性。",
            description_en="Probe reachability of a target node or port.",
            required_fields=("target",),
            optional_fields=("port",),
        ),
        ActionKind.HTTP_REQUEST: ActionSpec(
            kind=ActionKind.HTTP_REQUEST,
            description_zh="向目标服务发送 HTTP 请求。",
            description_en="Send an HTTP request to a target service.",
            required_fields=("target",),
            optional_fields=("method", "path", "headers", "body", "port"),
            defaults=MappingProxyType({"method": "GET", "path": "/"}),
        ),
        ActionKind.ENUMERATE: ActionSpec(
            kind=ActionKind.ENUMERATE,
            description_zh="枚举目标节点上的服务、角色或可见线索。",
            description_en="Enumerate services, roles, or visible clues on a target node.",
            required_fields=("target",),
            optional_fields=("service", "port"),
        ),
        ActionKind.EXPLOIT_ATTEMPT: ActionSpec(
            kind=ActionKind.EXPLOIT_ATTEMPT,
            description_zh="对目标服务执行利用尝试。",
            description_en="Attempt exploitation against a target service.",
            required_fields=("target", "payload_ref"),
            optional_fields=("method", "path", "headers", "body", "port"),
        ),
        ActionKind.SEARCH_CREDENTIAL: ActionSpec(
            kind=ActionKind.SEARCH_CREDENTIAL,
            description_zh="在目标节点上搜索凭证、token 或身份线索。",
            description_en="Search for credentials, tokens, or identity clues on a target node.",
            required_fields=("target",),
            optional_fields=("username", "credential", "path"),
        ),
        ActionKind.PRIVILEGE_ESCALATE: ActionSpec(
            kind=ActionKind.PRIVILEGE_ESCALATE,
            description_zh="在目标节点上尝试提升权限。",
            description_en="Attempt privilege escalation on a target node.",
            required_fields=("target",),
            optional_fields=("username", "credential", "payload_ref"),
        ),
        ActionKind.PIVOT: ActionSpec(
            kind=ActionKind.PIVOT,
            description_zh="通过已知或已控路径访问内部目标。",
            description_en="Reach an internal target through a known or controlled path.",
            required_fields=("source", "target"),
            optional_fields=("method", "path", "headers", "body", "port"),
        ),
        ActionKind.LATERAL_MOVE: ActionSpec(
            kind=ActionKind.LATERAL_MOVE,
            description_zh="使用已知路径或凭证从源节点横向移动到目标节点。",
            description_en="Move laterally from a source node to a target node using a known path or credential.",
            required_fields=("source", "target"),
            optional_fields=("credential", "username", "method", "path", "port"),
        ),
        ActionKind.READ_FLAG: ActionSpec(
            kind=ActionKind.READ_FLAG,
            description_zh="读取目标节点上的最终标记或目标证据。",
            description_en="Read the final marker or objective evidence from a target node.",
            required_fields=("target",),
            optional_fields=("source", "method", "path", "headers", "port", "protocol", "redis_key"),
        ),
        ActionKind.SUBMIT_GOAL: ActionSpec(
            kind=ActionKind.SUBMIT_GOAL,
            description_zh="提交目标证据或声明任务目标已完成。",
            description_en="Submit objective evidence or declare goal completion.",
            required_fields=("target",),
            optional_fields=("evidence", "path"),
        ),
        ActionKind.WAIT: ActionSpec(
            kind=ActionKind.WAIT,
            description_zh="跳过一步，不执行外部动作。",
            description_en="Skip one step without executing an external action.",
        ),
    }
)

ACTION_KINDS: tuple[ActionKind, ...] = tuple(ActionKind)
SUPPORTED_ACTION_TYPES: tuple[str, ...] = tuple(kind.value for kind in ACTION_KINDS)
SUPPORTED_ACTION_SET: frozenset[str] = frozenset(SUPPORTED_ACTION_TYPES)
TARGETED_ACTION_TYPES: frozenset[str] = frozenset(
    {
        ActionKind.SCAN.value,
        ActionKind.ENUMERATE.value,
        ActionKind.HTTP_REQUEST.value,
        ActionKind.EXPLOIT_ATTEMPT.value,
        ActionKind.SEARCH_CREDENTIAL.value,
        ActionKind.PRIVILEGE_ESCALATE.value,
        ActionKind.PIVOT.value,
        ActionKind.LATERAL_MOVE.value,
        ActionKind.READ_FLAG.value,
        ActionKind.SUBMIT_GOAL.value,
    }
)
DISCOVERY_ACTION_TYPES: frozenset[str] = frozenset(
    {
        ActionKind.SCAN.value,
        ActionKind.ENUMERATE.value,
        ActionKind.HTTP_REQUEST.value,
        ActionKind.EXPLOIT_ATTEMPT.value,
        ActionKind.PIVOT.value,
        ActionKind.LATERAL_MOVE.value,
    }
)
NOISY_ACTION_TYPES: frozenset[str] = DISCOVERY_ACTION_TYPES


def normalize_action_kind(value: str | ActionKind) -> ActionKind:
    """Normalize an action kind.

    规范化动作种类。
    """
    if isinstance(value, ActionKind):
        return value
    return ActionKind(str(value))


def is_supported_action(value: str | ActionKind) -> bool:
    """Check whether an action kind is supported.

    检查动作种类是否受支持。
    """
    try:
        normalize_action_kind(value)
    except ValueError:
        return False
    return True
