"""Translate between scenario actions and Gymnasium MultiDiscrete encodings.

在场景动作与 Gymnasium 的 MultiDiscrete 编码之间转换。
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from numbers import Integral
from typing import Any, Mapping, Sequence

import numpy as np

from pivotbench.actions.encodings import from_tool_call
from pivotbench.actions.ontology import SUPPORTED_ACTION_TYPES
from pivotbench.actions.semantics import ACTION_VARIANTS, action_variant
from pivotbench.actions.schema import build_action_parameters, normalize_action_template
from pivotbench.core.exceptions import ConfigError
from pivotbench.core.types import Action
from pivotbench.envs.enterprise.reachability import canonical_request

ACTION_TYPES: tuple[str, ...] = SUPPORTED_ACTION_TYPES
TARGET_SLOTS: tuple[str, ...] = (
    "none",
    "entry_gateway:0",
    "business_application:0",
    "objective_cache:0",
    "decoy_service:0",
    "decoy_service:1",
    "decoy_service:2",
    *tuple(f"support_asset:{index}" for index in range(19)),
)
ACTION_SPACE_NVEC = np.array(
    (len(ACTION_TYPES), len(TARGET_SLOTS), len(TARGET_SLOTS), len(ACTION_VARIANTS)),
    dtype=np.int64,
)
INVALID_ACTION_TYPE = "invalid_action"
# Alternative labels for local web tasks occupy existing variant indices.
# 本地网络任务的替代标签沿用既有的变体索引。
_HTTP_OPTIONS = tuple(f"http_option_{i}" for i in range(len(ACTION_VARIANTS)))


def _request_key(fields: Mapping[str, Any]) -> str:
    return json.dumps(canonical_request(fields), sort_keys=True)


@dataclass(frozen=True, slots=True)
class StructuredAction:
    """Decoded structured action plus human-readable labels.

    解码后的结构化动作及可读标签。
    """

    action_type: str
    source_slot: str
    target_slot: str
    variant: str

    def as_tuple(self) -> tuple[int, int, int, int]:
        """Return integer MultiDiscrete coordinates.

        返回整数 MultiDiscrete 坐标。
        """
        return (
            ACTION_TYPES.index(self.action_type),
            TARGET_SLOTS.index(self.source_slot),
            TARGET_SLOTS.index(self.target_slot),
            (_HTTP_OPTIONS if self.variant in _HTTP_OPTIONS else ACTION_VARIANTS).index(self.variant),
        )

    def label(self) -> str:
        """Return a compact action label for progress reporting.

        返回进度报告使用的紧凑标签。
        """
        return f"action=({self.action_type}, {self.source_slot}, {self.target_slot}, {self.variant})"


@dataclass(frozen=True, slots=True)
class UnmappableStructuredAction:
    """Internal carrier for a stable semantic action that cannot map to the current scenario.

    稳定语义动作无法映射到当前场景时的内部载体。
    """

    chosen_action_id: int
    semantic_action: StructuredAction | None
    unmappable_reason: str

    def label(self) -> str:
        """Return a readable label for the unmappable action.

        返回无映射动作的可读标签。
        """
        action = self.semantic_action.label() if self.semantic_action is not None else "action=malformed"
        return f"{action} mapping_status=unmappable"

    def trace_metadata(self) -> dict[str, Any]:
        """Return trace fields persisted onto the event.

        返回需要保存在事件中的轨迹字段。
        """
        return {
            "chosen_action_id": self.chosen_action_id,
            "semantic_action": self.semantic_action.label() if self.semantic_action is not None else None,
            "mapping_status": "unmappable",
            "unmappable_reason": self.unmappable_reason,
            "executed_action": "invalid_step",
        }


class StructuredActionCodec:
    """Map stable MultiDiscrete actions to scenario-specific templates.

    把稳定 MultiDiscrete 动作映射到场景动作模板。
    """

    def __init__(
        self,
        *,
        nodes: Mapping[str, Mapping[str, Any]],
        benchmark: Mapping[str, Any],
        benchmark_actions: Sequence[Mapping[str, Any]],
        declared_reads: Sequence[Mapping[str, Any]] = (),
    ) -> None:
        self.nodes = dict(nodes)
        self.benchmark_actions = [dict(action) for action in benchmark_actions]
        self.node_to_slot = self._build_node_slots(benchmark)
        self.slot_to_node = {slot: node for node, slot in self.node_to_slot.items()}
        self._request_variants: dict[str, str] = {}
        self._request_labels: dict[tuple[str, int], str] = {}
        self._bind_offline_requests(declared_reads)

    def _bind_offline_requests(self, entries: Sequence[Mapping[str, Any]]) -> None:
        """Keep existing coordinates, using spare indices only for distinct requests.

        Order is the frozen catalog order. Private metadata cannot disambiguate
        identical public requests. Strict validation still rejects such conflicts.

        保持既有动作坐标，按冻结目录顺序为不同请求分配空闲索引。公共字段相同的请求无法靠私有元数据区分，严格校验会拒绝此类冲突。
        """
        by_slot: dict[str, dict[str, str]] = {}
        for fields in entries:
            slot = self.node_to_slot.get(str(fields["target"]))
            if slot is not None:
                preferred = action_variant({"type": "http_request", **fields})
                by_slot.setdefault(slot, {})[_request_key(fields)] = preferred
        for slot, requests in by_slot.items():
            reserved = set(requests.values())
            free = iter(i for i, label in enumerate(ACTION_VARIANTS) if label not in reserved)
            used: set[str] = set()
            for key, preferred in requests.items():
                label = preferred
                if preferred in used:
                    index = next(free, None)
                    if index is None:
                        raise ConfigError(
                            "Too many distinct offline HTTP requests for one RL target",
                            context={"slot": slot, "capacity": len(ACTION_VARIANTS)},
                        )
                    label = _HTTP_OPTIONS[index]
                    self._request_labels[slot, index] = label
                used.add(label)
                self._request_variants[key] = label

    @property
    def nvec(self) -> np.ndarray:
        """Return Gymnasium MultiDiscrete dimensions.

        返回 Gymnasium MultiDiscrete 维度。
        """
        return ACTION_SPACE_NVEC.copy()

    def _semantic_fingerprint(self, template: Mapping[str, Any]) -> str:
        normalized = normalize_action_template(template)
        return json.dumps(
            {
                "kind": normalized.kind.value,
                "fields": dict(normalized.fields),
                "metadata": dict(normalized.metadata),
            },
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )

    def semantic_conflicts(self) -> list[dict[str, Any]]:
        """Report groups of semantically different actions that share one RL encoding.

        列出语义不同却使用相同强化学习编码的动作组。
        """
        grouped: dict[tuple[int, int, int, int], dict[str, Any]] = {}
        for index, template in enumerate(self.benchmark_actions):
            structured = self.structured_from_template(template)
            if structured is None:
                continue
            key = structured.as_tuple()
            entry = grouped.setdefault(key, {"structured": structured, "templates": []})
            entry["templates"].append((index, template))
        conflicts: list[dict[str, Any]] = []
        for key in sorted(grouped):
            entry = grouped[key]
            groups: dict[str, list[dict[str, Any]]] = {}
            for index, template in entry["templates"]:
                normalized = normalize_action_template(template)
                fingerprint = self._semantic_fingerprint(template)
                groups.setdefault(fingerprint, []).append(
                    {
                        "action_index": index,
                        "type": normalized.kind.value,
                        "fields": dict(normalized.fields),
                        "metadata": dict(normalized.metadata),
                    }
                )
            if len(groups) > 1:
                structured = entry["structured"]
                conflicts.append(
                    {
                        "structured_action": list(key),
                        "label": structured.label(),
                        "semantic_groups": list(groups.values()),
                    }
                )
        return conflicts

    def unrepresentable_actions(self) -> list[dict[str, Any]]:
        """Report actions whose target/source cannot be faithfully encoded in the fixed space.

        列出固定动作空间无法准确表示其来源或目标的动作。
        """
        problems: list[dict[str, Any]] = []
        for index, template in enumerate(self.benchmark_actions):
            normalized = normalize_action_template(template)
            structured = self.structured_from_template(template)
            if structured is None:
                problems.append(
                    {
                        "action_index": index,
                        "reason": "target or action cannot be mapped to the fixed RL action space",
                        "fields": dict(normalized.fields),
                    }
                )
                continue
            source = normalized.fields.get("source")
            if source and str(source) not in self.node_to_slot:
                problems.append(
                    {
                        "action_index": index,
                        "reason": f"source node {source!r} has no RL target slot",
                        "fields": dict(normalized.fields),
                    }
                )
        return problems

    def assert_action_semantics(self) -> None:
        """Fail fast when the fixed structured action space would conflate or drop custom actions.

        在运行前拒绝固定动作空间无法区分或完整表示的自定义动作。
        """
        conflicts = self.semantic_conflicts()
        if conflicts:
            raise ConfigError(
                "RL structured action space conflates semantically different actions",
                context={
                    "conflicts": conflicts,
                        "hint": (
                            "make each action semantically unique within its fixed RL target/variant encoding, "
                            "use AgenticBenchmark/OpenToolBenchmark without the fixed space, or explicitly set "
                            "strict_rl_action_semantics: false to accept the legacy lossy mapping; "
                            "also avoid templates that differ only by success flags"
                        ),
                },
            )
        unrepresentable = self.unrepresentable_actions()
        if unrepresentable:
            raise ConfigError(
                "RL structured action space cannot represent every scenario action",
                context={
                    "unrepresentable_actions": unrepresentable,
                    "hint": (
                        "ensure every target/source node has a target slot (up to 25 nodes), "
                        "use AgenticBenchmark/OpenToolBenchmark, or set strict_rl_action_semantics: false explicitly"
                    ),
                },
            )

    def structured_from_indices(self, action: Any) -> StructuredAction | None:
        """Decode raw MultiDiscrete coordinates into labels.

        把原始 MultiDiscrete 坐标解码为标签。
        """
        try:
            # Check coordinates before an integer cast can turn invalid inputs into actions.
            # 先校验坐标再转换为整数，避免截断无效数值后得到有效动作。
            values = np.asarray(action, dtype=object).reshape(-1)
        except (TypeError, ValueError):
            return None
        if values.size != 4 or any(isinstance(v, bool) or not isinstance(v, Integral) for v in values):
            return None
        action_i, source_i, target_i, variant_i = (int(item) for item in values)
        if not (
            0 <= action_i < len(ACTION_TYPES)
            and 0 <= source_i < len(TARGET_SLOTS)
            and 0 <= target_i < len(TARGET_SLOTS)
            and 0 <= variant_i < len(ACTION_VARIANTS)
        ):
            return None
        variant = ACTION_VARIANTS[variant_i]
        if ACTION_TYPES[action_i] == "http_request" and TARGET_SLOTS[source_i] == "none":
            variant = self._request_labels.get((TARGET_SLOTS[target_i], variant_i), variant)
        return StructuredAction(ACTION_TYPES[action_i], TARGET_SLOTS[source_i], TARGET_SLOTS[target_i], variant)

    def action_from_indices(self, action: Any) -> tuple[Action | None, StructuredAction | None, str | None]:
        """Resolve a MultiDiscrete action or return an invalid reason.

        解析 MultiDiscrete 动作或返回无效原因。
        """
        structured = self.structured_from_indices(action)
        if structured is None:
            return None, None, "malformed structured action"
        core_action = self.action_from_structured(structured)
        if core_action is None:
            return None, structured, "no matching scenario action"
        return core_action, structured, None

    def action_from_structured(self, structured: StructuredAction) -> Action | None:
        """Resolve a structured action against the current scenario catalog.

        在当前场景目录中解析结构化动作。
        """
        if structured.action_type == "wait":
            return self._wait_action()
        target = self.slot_to_node.get(structured.target_slot)
        if structured.target_slot == "none" or target is None:
            return None
        matches: list[tuple[int, Mapping[str, Any]]] = []
        for index, template in enumerate(self.benchmark_actions):
            if self.structured_from_template(template) == structured:
                matches.append((index, template))
        if not matches:
            return None
        success_matches = [
            (index, template) for index, template in matches
            if normalize_action_template(template).metadata.get("success") is True
        ]
        index, template = (success_matches or matches)[0]
        return from_tool_call(template, action_id=index)

    def structured_from_template(self, template: Mapping[str, Any]) -> StructuredAction | None:
        """Convert an action template into MultiDiscrete labels.

        把动作模板转换为 MultiDiscrete 标签。
        """
        normalized = normalize_action_template(template)
        action_type = normalized.kind.value
        if action_type == "wait":
            return StructuredAction("wait", "none", "none", "default")
        target = normalized.fields.get("target")
        if not target:
            return None
        source = normalized.fields.get("source")
        source_slot = self.node_to_slot.get(str(source), "none") if source else "none"
        target_slot = self.node_to_slot.get(str(target))
        if target_slot is None:
            return None
        # Use the same fields and defaults for the variant as for slot lookup, regardless of
        # whether the template used flat or nested parameters.
        # 解析变体和查找槽位时使用相同字段与默认值，兼容扁平及嵌套模板。
        variant = action_variant({"type": action_type, **build_action_parameters(normalized)})
        if action_type == "http_request" and self._request_variants:
            key = _request_key(normalized.fields)
            if key not in self._request_variants:
                return None
            variant = self._request_variants[key]
        return StructuredAction(action_type, source_slot, target_slot, variant)

    def indices_from_template(self, template: Mapping[str, Any]) -> tuple[int, int, int, int]:
        """Convert an action template to MultiDiscrete coordinates.

        把动作模板转换为 MultiDiscrete 坐标。
        """
        structured = self.structured_from_template(template)
        if structured is None:
            raise ValueError(f"template cannot be represented as a structured action: {template}")
        return structured.as_tuple()

    def label_for_action(self, action: Any) -> str:
        """Return a readable label for a raw action.

        返回原始动作的可读标签。
        """
        if isinstance(action, UnmappableStructuredAction):
            return action.label()
        structured = self.structured_from_indices(action)
        return structured.label() if structured is not None else f"action={action!r}"

    def slot_for_node(self, node: str) -> str | None:
        """Return the stable role slot for a concrete node.

        返回节点的稳定角色槽位。
        """
        return self.node_to_slot.get(node)

    def _wait_action(self) -> Action:
        for index, template in enumerate(self.benchmark_actions):
            if normalize_action_template(template).kind.value == "wait":
                return from_tool_call(template, action_id=index)
        return from_tool_call({"type": "wait"})

    def _build_node_slots(self, benchmark: Mapping[str, Any]) -> dict[str, str]:
        """Preserve standard slot assignments and use spare slots for additional nodes.

        保留标准场景的槽位分配，额外节点使用剩余的固定槽位。
        """
        role_assets = dict(((benchmark.get("family") or {}).get("role_assets") or {}))
        if not role_assets:
            role_assets = {node: self._infer_role(node, config) for node, config in self.nodes.items()}
        grouped: dict[str, list[str]] = {}
        node_roles: dict[str, str] = {}
        for node in self.nodes:
            role = str(role_assets.get(node, self._infer_role(node, self.nodes[node])))
            node_roles[node] = role
            grouped.setdefault(role, []).append(node)
        slots: dict[str, str] = {}
        used: set[str] = set()
        # Preserve the historical role-slot mapping for standard scenarios.
        # 标准场景沿用原有角色与槽位的对应关系。
        for role, nodes in grouped.items():
            for index, node in enumerate(nodes):
                slot = f"{role}:{index}"
                if slot in TARGET_SLOTS and slot not in used:
                    slots[node] = slot
                    used.add(slot)
        # Custom scenarios may contain additional nodes of a role. They use remaining fixed slots
        # rather than becoming silently unaddressable; standard scenarios (all nodes canonically
        # mapped above) are unchanged.
        # 自定义场景中同一角色可有多个节点。为额外节点分配剩余槽位，避免遗漏。
        support_slots = [slot for slot in TARGET_SLOTS if slot.startswith("support_asset:")]
        for node in self.nodes:
            if node in slots:
                continue
            role = node_roles[node]
            candidates = [
                slot
                for slot in TARGET_SLOTS
                if slot.startswith(f"{role}:") and slot not in used
            ]
            if not candidates:
                candidates = [slot for slot in support_slots if slot not in used]
            if not candidates:
                candidates = [slot for slot in TARGET_SLOTS if slot != "none" and slot not in used]
            if not candidates:
                break
            slots[node] = candidates[0]
            used.add(candidates[0])
        return slots

    def _infer_role(self, node: str, config: Mapping[str, Any]) -> str:
        raw_role = str((config.get("environment") or {}).get("PIVOTBENCH_ROLE", "")).lower()
        text = f"{node} {raw_role}".lower()
        if "gateway" in text or "entry" in text or "vpn" in text:
            return "entry_gateway"
        if "app" in text or "application" in text:
            return "business_application"
        if "cache" in text or "redis" in text or "flag" in text:
            return "objective_cache"
        if "decoy" in text or "honeypot" in text:
            return "decoy_service"
        return "support_asset"
