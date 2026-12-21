"""Validate action parameters and expose a consistent view of their fields.

校验动作参数，并提供统一的字段视图。
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping

from pivotbench.actions.ontology import ACTION_SPECS, ActionKind, normalize_action_kind
from pivotbench.core.exceptions import ConfigError

PUBLIC_ACTION_FIELDS: frozenset[str] = frozenset(
    {
        "target",
        "source",
        "method",
        "path",
        "body",
        "headers",
        "port",
        "payload_ref",
        "service",
        "credential",
        "username",
        "evidence",
    }
)
ENCODING_FIELDS: frozenset[str] = frozenset({"type", "tool_name", "action_type", "parameters", "thought", "action_id"})
COMPAT_FIELD_MAP: Mapping[str, str] = MappingProxyType(
    {
        "target_node": "target",
        "source_node": "source",
        "payload_id": "payload_ref",
    }
)
INTERNAL_COMPAT_FIELDS: frozenset[str] = frozenset(
    {
        "event_target",
        "event_target_node",
        "request_target",
        "target_service",
        "exploit_id",
        "success",
        "message",
        "protocol",
        "redis_key",
    }
)
HTTP_METHODS: frozenset[str] = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})


@dataclass(frozen=True, slots=True)
class NormalizedActionSchema:
    """Normalized action schema view.

    将动作的结构定义转换为统一格式。
    """

    kind: ActionKind
    fields: Mapping[str, Any]
    metadata: Mapping[str, Any]


def normalize_action_template(template: Mapping[str, Any], *, index: int | None = None) -> NormalizedActionSchema:
    """Normalize a benchmark action template.

    规范化评测动作模板。
    """
    if not isinstance(template, Mapping):
        raise ConfigError("benchmark action must be a mapping", context=_context(index))
    raw_kind = template.get("type", template.get("tool_name", template.get("action_type", "wait")))
    try:
        kind = normalize_action_kind(str(raw_kind))
    except ValueError as exc:
        raise ConfigError("unsupported benchmark action type", context=_context(index, action_type=raw_kind)) from exc

    raw_fields = dict(template.get("parameters", {}))
    if not isinstance(raw_fields, dict):
        raise ConfigError("benchmark action parameters must be a mapping", context=_context(index, action_type=kind.value))
    for key, value in template.items():
        if key not in ENCODING_FIELDS:
            raw_fields.setdefault(key, value)

    fields: dict[str, Any] = {}
    metadata: dict[str, Any] = {}
    for key, value in raw_fields.items():
        if key in PUBLIC_ACTION_FIELDS:
            fields[key] = value
        elif key in COMPAT_FIELD_MAP:
            fields.setdefault(COMPAT_FIELD_MAP[key], value)
            metadata[key] = value
        elif key in INTERNAL_COMPAT_FIELDS:
            metadata[key] = value
        else:
            raise ConfigError("unsupported benchmark action field", context=_context(index, action_type=kind.value, field=key))

    _apply_path_target_compat(kind, raw_fields, fields)
    _apply_defaults(kind, fields)
    _validate_required(kind, fields, index=index)
    _validate_field_types(kind, fields, index=index)
    return NormalizedActionSchema(kind=kind, fields=MappingProxyType(dict(fields)), metadata=MappingProxyType(dict(metadata)))


def build_action_parameters(normalized: NormalizedActionSchema) -> dict[str, Any]:
    """Merge public fields and internal metadata for executor consumption.

    合并公开字段和内部元数据，供执行器使用。
    """
    return {**normalized.fields, **normalized.metadata}


def validate_action_template(template: Mapping[str, Any], *, index: int | None = None) -> None:
    """Validate one benchmark action template.

    校验单个评测动作模板。
    """
    normalize_action_template(template, index=index)


def validate_benchmark_actions(actions: list[dict[str, Any]]) -> None:
    """Validate a benchmark action list.

    校验评测动作列表。
    """
    if not isinstance(actions, list):
        raise ConfigError("benchmark_actions must be a list")
    for index, template in enumerate(actions):
        validate_action_template(template, index=index)


def _apply_defaults(kind: ActionKind, fields: dict[str, Any]) -> None:
    """Apply ontology defaults.

    应用动作本体默认字段。
    """
    for key, value in ACTION_SPECS[kind].defaults.items():
        fields.setdefault(key, value)


def _apply_path_target_compat(kind: ActionKind, raw_fields: Mapping[str, Any], fields: dict[str, Any]) -> None:
    """Support current path-action entry nodes and semantic targets.

    兼容当前路径型动作的入口节点与语义目标。
    """
    if kind not in {ActionKind.PIVOT, ActionKind.LATERAL_MOVE, ActionKind.READ_FLAG}:
        return
    event_target = raw_fields.get("event_target_node")
    entry_target = raw_fields.get("target") or raw_fields.get("target_node")
    if event_target:
        if entry_target and entry_target != event_target and "source" not in fields:
            fields["source"] = entry_target
        fields["target"] = event_target
    elif entry_target and "target" not in fields:
        fields["target"] = entry_target


def _validate_required(kind: ActionKind, fields: Mapping[str, Any], *, index: int | None) -> None:
    """Validate required fields.

    校验必填字段。
    """
    missing = [field for field in ACTION_SPECS[kind].required_fields if fields.get(field) in (None, "")]
    if missing:
        raise ConfigError("benchmark action missing required fields", context=_context(index, action_type=kind.value, missing=missing))


def _validate_field_types(kind: ActionKind, fields: Mapping[str, Any], *, index: int | None) -> None:
    """Validate field types.

    校验字段类型。
    """
    for field in ("target", "source", "method", "path", "payload_ref", "service", "credential", "username", "evidence"):
        if field in fields and fields[field] is not None and not isinstance(fields[field], str):
            raise ConfigError("benchmark action field must be a string", context=_context(index, action_type=kind.value, field=field))
    if "method" in fields:
        method = str(fields["method"]).upper()
        if method not in HTTP_METHODS:
            raise ConfigError("benchmark action method is unsupported", context=_context(index, action_type=kind.value, method=fields["method"]))
    if "headers" in fields and not isinstance(fields["headers"], dict):
        raise ConfigError("benchmark action headers must be a mapping", context=_context(index, action_type=kind.value, field="headers"))
    if "port" in fields and not _is_port(fields["port"]):
        raise ConfigError("benchmark action port must be an integer or numeric string", context=_context(index, action_type=kind.value, field="port"))


def _is_port(value: Any) -> bool:
    """Check the port field.

    检查端口字段。
    """
    if isinstance(value, int):
        return 0 < value <= 65535
    if isinstance(value, str) and value.isdigit():
        return 0 < int(value) <= 65535
    return False


def _context(index: int | None, **extra: Any) -> dict[str, Any]:
    """Build error context.

    构造错误上下文。
    """
    context: dict[str, Any] = {}
    if index is not None:
        context["index"] = index
    context.update(extra)
    return context
