"""Define shared action semantics and the encodings used by each interface.

定义共享动作语义及各接口的编码规则。
"""

from pivotbench.actions.ontology import (
    ACTION_KINDS,
    ACTION_SPECS,
    DISCOVERY_ACTION_TYPES,
    NOISY_ACTION_TYPES,
    SUPPORTED_ACTION_SET,
    SUPPORTED_ACTION_TYPES,
    TARGETED_ACTION_TYPES,
    ActionKind,
    ActionSpec,
    is_supported_action,
    normalize_action_kind,
)
from pivotbench.actions.schema import (
    COMPAT_FIELD_MAP,
    INTERNAL_COMPAT_FIELDS,
    PUBLIC_ACTION_FIELDS,
    NormalizedActionSchema,
    build_action_parameters,
    normalize_action_template,
    validate_action_template,
    validate_benchmark_actions,
)
from pivotbench.actions.encodings import from_rl_action_id, from_tool_call, to_tool_schema
from pivotbench.actions.catalog import ActionCatalog

__all__ = [
    "ACTION_KINDS",
    "ACTION_SPECS",
    "DISCOVERY_ACTION_TYPES",
    "NOISY_ACTION_TYPES",
    "SUPPORTED_ACTION_SET",
    "SUPPORTED_ACTION_TYPES",
    "TARGETED_ACTION_TYPES",
    "ActionKind",
    "ActionSpec",
    "ActionCatalog",
    "COMPAT_FIELD_MAP",
    "INTERNAL_COMPAT_FIELDS",
    "NormalizedActionSchema",
    "PUBLIC_ACTION_FIELDS",
    "is_supported_action",
    "normalize_action_kind",
    "build_action_parameters",
    "from_rl_action_id",
    "from_tool_call",
    "to_tool_schema",
    "validate_action_template",
    "validate_benchmark_actions",
]
