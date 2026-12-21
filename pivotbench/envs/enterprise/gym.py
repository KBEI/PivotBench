"""Expose the shared environment through a Gymnasium interface with vector observations.

将共享环境封装为支持向量观测的 Gymnasium 接口。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import numpy as np

try:
    import gymnasium as gym
    from gymnasium import spaces
except ImportError:  # pragma: no cover
    gym = None
    spaces = None

from pivotbench.actions.catalog import ActionCatalog
from pivotbench.actions.encodings import from_tool_call
from pivotbench.core.protocol import resolve_rl_seed, resolve_evaluation_protocol
from pivotbench.core.types import Action
from pivotbench.envs.factory import create_enterprise_env
from pivotbench.envs.enterprise.encoder import ObservationEncoder
from pivotbench.envs.enterprise.reachability import declared_offline_requests
from pivotbench.envs.enterprise.structured_actions import (
    StructuredActionCodec,
    UnmappableStructuredAction,
)

if TYPE_CHECKING:
    from pivotbench.envs.enterprise.env import EnterpriseEnv

_BaseGymEnv = gym.Env if gym is not None else object


def sampler_run_id(*, worker_index: int, vector_index: int) -> str:
    """Keep each parallel worker and vector slot on a stable run ID.

    为每个并行工作进程及其向量环境槽位保留稳定的运行标识。
    """
    return f"w{int(worker_index)}_v{int(vector_index)}"


def resolve_sampler_indices(env_config: Any) -> tuple[int, int]:
    """Resolve worker and vector indices from a mapping or an environment context.

    从映射或环境上下文获取工作进程索引和向量环境索引。
    """
    if env_config is None:
        return 0, 0
    if hasattr(env_config, "worker_index"):
        worker_index = int(env_config.worker_index)
    elif isinstance(env_config, dict):
        worker_index = int(env_config.get("worker_index", 0))
    else:
        worker_index = 0
    if hasattr(env_config, "vector_index"):
        vector_index = int(env_config.vector_index)
    elif isinstance(env_config, dict):
        vector_index = int(env_config.get("vector_index", 0))
    else:
        vector_index = 0
    return worker_index, vector_index


class AttackGymEnv(_BaseGymEnv):
    """Gymnasium benchmark environment for the enterprise-network attacker.

    企业网络攻击方 Gymnasium 基准环境。
    """

    def __init__(self, env_config: dict[str, Any] | None = None) -> None:
        """Initialize the Gymnasium environment with an isolated run_id.

        初始化 Gymnasium 环境与隔离 run_id。
        """
        if gym is None:
            raise ImportError("gymnasium is required for AttackGymEnv; install the 'gym' extra")
        super().__init__()
        config = dict(env_config or {}) if env_config is not None else {}
        worker_index, vector_index = resolve_sampler_indices(env_config)
        # A restarted worker reuses the same environment slot.
        # 工作进程重启后仍使用原来的环境槽位。
        config.setdefault("run_id", sampler_run_id(worker_index=worker_index, vector_index=vector_index))
        config["worker_index"] = int(worker_index)
        config["vector_index"] = int(vector_index)
        self.benchmark_actions: list[dict[str, Any]] = list(config.get("benchmark_actions", []))
        if not self.benchmark_actions:
            raise ValueError("benchmark_actions is required to define the structured action space")
        self.action_catalog = ActionCatalog.from_scenario_actions(self.benchmark_actions)
        self.env = create_enterprise_env(config)
        self.codec = StructuredActionCodec(
            nodes=self.env.scenario.nodes,
            benchmark=self.env.scenario.benchmark,
            benchmark_actions=self.benchmark_actions,
            declared_reads=declared_offline_requests(self.env.scenario),
        )
        protocol = resolve_evaluation_protocol(self.env.scenario)
        strict_semantics = bool(protocol["strict_rl_action_semantics"])
        if strict_semantics:
            self.codec.assert_action_semantics()
        self.encoder = ObservationEncoder()
        self.observation_space = spaces.Box(low=0.0, high=1.0, shape=(self.encoder.size,), dtype=np.float32)
        self.action_space = spaces.MultiDiscrete(self.codec.nvec)
        self._last_action_type: str | None = None
        self._last_action_status: str | None = None
        self._scanned_slots: set[str] = set()
        self._enumerated_slots: set[str] = set()
        self._validated_precondition_slots: set[str] = set()

    @property
    def core_env(self) -> EnterpriseEnv:
        """Return the underlying EnterpriseEnv.

        返回底层 EnterpriseEnv。
        """
        return self.env

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None) -> tuple[np.ndarray, dict[str, Any]]:
        """Reset the environment and return the initial observation.

        重置环境并返回初始观测。
        """
        seed = resolve_rl_seed(self.env.scenario, seed)
        super().reset(seed=seed)
        self.env.reset(seed=seed, max_steps=(options or {}).get("max_steps"))
        self._last_action_type = None
        self._last_action_status = None
        self._scanned_slots = set()
        self._enumerated_slots = set()
        self._validated_precondition_slots = set()
        return self._encode(), {"max_steps": self.env.max_steps}

    def step(self, action: Any) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        """Execute a structured action and return the Gymnasium 5-tuple.

        执行结构化动作并返回 Gymnasium 五元组。
        """
        if isinstance(action, UnmappableStructuredAction):
            result = self.env.invalid_step(
                action_label=action.label(),
                reason=action.unmappable_reason,
                trace_metadata=action.trace_metadata(),
            )
            self._last_action_type = None
            self._last_action_status = "unmappable"
            return self._encode(), float(result.reward.value), bool(result.terminated), bool(result.truncated), result.info
        core_action, structured, reason = self.codec.action_from_indices(action)
        if core_action is None:
            action_label = structured.label() if structured is not None else f"action={action!r}"
            result = self.env.invalid_step(action_label=action_label, reason=reason or "unknown structured action")
            self._last_action_type = None
            self._last_action_status = "invalid"
            return self._encode(), float(result.reward.value), bool(result.terminated), bool(result.truncated), result.info
        result = self.env.step(core_action)
        event = result.info.get("event", {})
        self._track_process_state(core_action, event)
        self._last_action_type = core_action.tool_name
        self._last_action_status = self._status_for_event(event)
        return self._encode(), float(result.reward.value), bool(result.terminated), bool(result.truncated), result.info

    def close(self) -> None:
        """Close the underlying enterprise-network environment.

        关闭底层企业网络环境。
        """
        self.env.close()

    def _to_action(self, template: dict[str, Any], action_id: int) -> Action:
        """Convert a benchmark action template into a core Action.

        将评测动作模板转换为核心 Action 对象。
        """
        return from_tool_call(template, action_id=action_id)

    def _encode(self) -> np.ndarray:
        """Encode the current environment state into an observation vector.

        编码当前环境状态为观测向量。
        """
        return self.encoder.encode(
            step=self.env.current_step,
            max_steps=self.env.max_steps,
            discovered=self._discovered_slots(),
            scanned=self._scanned_slots,
            enumerated=self._enumerated_slots,
            validated_preconditions=self._validated_precondition_slots,
            controlled=self._slots_for_nodes(self.env.controlled_hosts),
            privileged=self._slots_for_nodes(self.env.privileged_hosts),
            known_services=self._slots_for_nodes(set(self.env.known_services)),
            has_credentials=bool(self.env.credentials),
            last_action_type=self._last_action_type,
            last_action_status=self._last_action_status,
        )

    def _discovered_slots(self) -> set[str]:
        """Map discovered hosts to stable target slots.

        把已发现主机映射到稳定槽位。
        """
        return self._slots_for_nodes(self.env.discovered_hosts)

    def _slots_for_nodes(self, nodes: set[str]) -> set[str]:
        """Map a node set to stable target slots.

        把节点集合映射到稳定槽位。
        """
        slots: set[str] = set()
        for host in nodes:
            slot = self.codec.slot_for_node(host)
            if slot:
                slots.add(slot)
        return slots

    def _track_process_state(self, action: Action, event: dict[str, Any]) -> None:
        """Record non-leaking procedural state.

        记录非泄漏过程状态。
        """
        if not event.get("success"):
            return
        action_type = str(event.get("type", action.tool_name))
        target = str(action.parameters.get("target", event.get("target", "")))
        request_target = str(action.parameters.get("request_target", target))
        if action_type == "scan":
            self._add_slot(self._scanned_slots, target)
        elif action_type == "enumerate":
            self._add_slot(self._enumerated_slots, target)
        elif action_type == "http_request":
            self._add_slot(self._validated_precondition_slots, request_target)

    def _add_slot(self, slots: set[str], node: str) -> None:
        """Add a stable slot by node name.

        按节点名追加稳定槽位。
        """
        slot = self.codec.slot_for_node(node)
        if slot:
            slots.add(slot)

    def _status_for_event(self, event: dict[str, Any]) -> str:
        """Map an event to the last-action status.

        把事件映射为最后动作状态。
        """
        if event.get("success"):
            return "success"
        if event.get("failure_reason") == "invalid_action":
            return "invalid"
        return "failure"
