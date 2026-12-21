"""Encode RL observations by role slot.

按角色槽位编码强化学习观测。
"""

from __future__ import annotations

from typing import Any

import numpy as np

from pivotbench.actions.ontology import SUPPORTED_ACTION_TYPES
from pivotbench.envs.enterprise.structured_actions import TARGET_SLOTS

ACTION_TYPES = SUPPORTED_ACTION_TYPES
STATE_PLANES = (
    "discovered",
    "scanned",
    "enumerated",
    "validated_preconditions",
    "controlled",
    "privileged",
    "known_services",
)
SCALAR_FEATURES = ("step_fraction", "remaining_steps_fraction")
LAST_ACTION_STATUS = ("none", "success", "failure", "invalid", "unmappable")


class ObservationEncoder:
    """Encode enterprise-network state into a fixed role-slot vector.

    把企业网络状态编码为固定角色槽位向量。
    """

    def __init__(self, target_slots: list[str] | None = None) -> None:
        """Store stable target-slot order.

        保存稳定槽位顺序。
        """
        self.target_slots = list(target_slots or TARGET_SLOTS)

    @property
    def size(self) -> int:
        """Return the observation vector size.

        返回观测向量长度。
        """
        return (
            len(SCALAR_FEATURES)
            + len(STATE_PLANES) * len(self.target_slots)
            + 1
            + len(ACTION_TYPES)
            + len(LAST_ACTION_STATUS)
        )

    def encode(
        self,
        *,
        step: int,
        max_steps: int,
        discovered: set[str],
        scanned: set[str] | None = None,
        enumerated: set[str] | None = None,
        validated_preconditions: set[str] | None = None,
        controlled: set[str] | None = None,
        privileged: set[str] | None = None,
        known_services: set[str] | None = None,
        has_credentials: bool = False,
        last_action_type: str | None,
        last_action_status: str | None = None,
    ) -> np.ndarray:
        """Encode the current state into a fixed vector.

        编码当前状态为固定向量。
        """
        vector = np.zeros(self.size, dtype=np.float32)
        vector[0] = min(1.0, step / max_steps) if max_steps else 0.0
        vector[1] = max(0.0, min(1.0, (max_steps - step) / max_steps)) if max_steps else 0.0
        offset = len(SCALAR_FEATURES)
        for values in (
            discovered,
            scanned or set(),
            enumerated or set(),
            validated_preconditions or set(),
            controlled or set(),
            privileged or set(),
            known_services or set(),
        ):
            for index, slot in enumerate(self.target_slots):
                vector[offset + index] = 1.0 if slot in values else 0.0
            offset += len(self.target_slots)
        vector[offset] = 1.0 if has_credentials else 0.0
        offset += 1
        if last_action_type in ACTION_TYPES:
            vector[offset + ACTION_TYPES.index(last_action_type)] = 1.0
        offset += len(ACTION_TYPES)
        status = last_action_status if last_action_status in LAST_ACTION_STATUS else "none"
        vector[offset + LAST_ACTION_STATUS.index(status)] = 1.0
        return vector

    def describe(self) -> dict[str, Any]:
        """Return the encoding layout description.

        返回编码布局说明。
        """
        return {
            "target_slots": self.target_slots,
            "scalar_features": list(SCALAR_FEATURES),
            "state_planes": list(STATE_PLANES),
            "credential_present": True,
            "action_types": list(ACTION_TYPES),
            "last_action_status": list(LAST_ACTION_STATUS),
            "size": self.size,
            "leakage_policy": {
                "included": "agent-observable security state only | 仅包含 agent 可观察安全状态",
                "excluded": "next_oracle_action, required_events, canonical_path, progress_fraction, semantic_milestones | 不包含 next_oracle_action、required_events、canonical_path、进度比例、语义里程碑",
            },
        }
