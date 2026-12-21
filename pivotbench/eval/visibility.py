"""Public policy inputs, shared by the episode runners and standalone adapters.

The evaluator retains full step results for scoring and reports. A policy receives
detached values drawn from the public action, observation and tool schemas. Raw
observations and the contents of public action payloads are task inputs.

回合执行器和独立适配器共用的公开策略输入。评测端保留完整的单步结果，用于计分和报告。策略接收公开动作、观测和工具定义的独立副本。
原始观测与公开动作的参数均属于任务输入。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from pivotbench.actions.schema import COMPAT_FIELD_MAP, PUBLIC_ACTION_FIELDS
from pivotbench.core.types import Observation


_EVENT = (
    "action_id", "step", "type", "target", "success", "failure_reason",
    "message", "method", "path", "payload_ref",
)
_ATTEMPT = _EVENT + (
    "attempts", "successes", "failures", "last_step", "last_success", "last_failure_reason",
)
_LISTS = (
    "discovered_hosts", "scanned_hosts", "enumerated_hosts", "validated_precondition_hosts",
    "controlled_hosts", "privileged_hosts", "credentials", "objective_evidence",
)
_ACTION_FIELDS = tuple(sorted(PUBLIC_ACTION_FIELDS))
_SCALAR_TYPES = (str, int, float, bool, type(None))


def _scalars(data: Mapping, keys: Sequence[str]) -> dict:
    return {key: data[key] for key in keys if key in data and type(data[key]) in _SCALAR_TYPES}


def _records(items: Any) -> list[Mapping]:
    return [item for item in items if isinstance(item, Mapping)] if isinstance(items, (list, tuple)) else []


def _strings(values: Any) -> list[str]:
    return [v for v in values if type(v) is str] if isinstance(values, (list, tuple)) else []


def policy_info(info: Mapping[str, Any] | None) -> dict[str, Any]:
    """Select observable state and step feedback without grader progress or evidence internals.

    选取可观测状态和单步反馈，排除内部计分进度和证据细节。
    """
    if not isinstance(info, Mapping):
        return {}
    result = _scalars(info, (
        "scenario_id", "max_steps", "success", "terminated", "truncated", "reward", "invalid_action",
    ))
    for key in _LISTS:
        if key in info:
            result[key] = _strings(info[key])
    services = info.get("known_services")
    if isinstance(services, Mapping):
        result["known_services"] = {
            host: _strings(values) for host, values in services.items()
            if type(host) is str and isinstance(values, (list, tuple))
        }
    if isinstance(info.get("event"), Mapping):
        result["event"] = _scalars(info["event"], _EVENT)
    for key in ("recent_events", "event_history", "action_attempt_summary"):
        if key in info:
            fields = _ATTEMPT if key == "action_attempt_summary" else _EVENT
            result[key] = [_scalars(row, fields) for row in _records(info[key])]
    return result


def policy_observation(observation: Observation) -> Observation:
    """Return a detached policy view. Keep the raw task output intact.

    为策略返回独立的观测副本，保留原始任务输出。
    """
    vector = observation.observation_vector
    return Observation(
        raw_text=observation.raw_text, step=observation.step, done=observation.done,
        observation_vector=None if vector is None else vector.copy(),
        info=policy_info(observation.info),
    )


def _action(template: Mapping) -> dict[str, Any]:
    # Preserve the catalog index. Grader hints and execution-only fields can occur both alongside
    # the type and inside parameters.
    # 保留动作目录索引。动作类型所在层级和参数内部都可能含有评分提示或仅供执行时使用的字段。
    kind = template.get("type", template.get("tool_name", template.get("action_type", "wait")))
    parameters = template.get("parameters")
    fields = dict(template)
    if isinstance(parameters, Mapping):
        fields.update(parameters)
    for alias, field in COMPAT_FIELD_MAP.items():
        if alias in fields:
            fields.setdefault(field, fields[alias])
    public = _scalars(fields, _ACTION_FIELDS)
    for key in ("headers", "body"):
        # A declared request can contain a flat map of public field values.
        # 已声明的请求可以包含一层公开字段与取值的映射。
        values = fields.get(key)
        if isinstance(values, Mapping):
            public[key] = _scalars(values, [k for k in values if type(k) is str])
    return {"type": kind if type(kind) is str else "", **public}


def policy_metadata(metadata: Mapping[str, Any] | None) -> dict[str, Any]:
    """Project a reset context onto the public interface contract.

    按公开接口的约定提取重置时可见的信息。
    """
    if not isinstance(metadata, Mapping):
        return {}
    result = _scalars(metadata, ("scenario_id", "seed", "interface", "max_steps"))
    interface = result.get("interface")
    open_tool = interface == "open_tool" or "open_tool_schema" in metadata
    symbolic = metadata.get("allow_env_action") is True
    actions = metadata.get("benchmark_actions")
    show_catalog = symbolic if open_tool else interface in (None, "closed_action")
    if show_catalog and isinstance(actions, Sequence) and not isinstance(actions, (str, bytes)):
        if not all(isinstance(action, Mapping) for action in actions):
            raise ValueError("Expected a catalog of action mappings")
        result["benchmark_actions"] = [_action(action) for action in actions]
    if open_tool:
        result["allow_env_action"] = symbolic
        result["visible_entrypoints"] = []
        for entry in _records(metadata.get("visible_entrypoints")):
            node = _scalars(entry, ("host", "node_id"))
            node["aliases"] = _strings(entry.get("aliases"))
            ports = entry.get("ports")
            node["ports"] = [port for port in ports if type(port) is int] if isinstance(ports, list) else []
            result["visible_entrypoints"].append(node)
        result["open_tool_schema"] = []
        for tool in _records(metadata.get("open_tool_schema")):
            if tool.get("type") == "env_action" and not symbolic:
                continue
            call = _scalars(tool, ("type", "description"))
            fields = tool.get("fields")
            if isinstance(fields, Mapping):
                call["fields"] = {k: v for k, v in fields.items() if type(k) is str and type(v) is str}
            result["open_tool_schema"].append(call)
    return result
