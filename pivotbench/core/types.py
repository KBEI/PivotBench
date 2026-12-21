"""Frozen data classes shared across the framework.

定义框架共用的冻结数据类。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass(frozen=True, slots=True)
class Action:
    """A single agent action.

    Attributes:
        tool_name: Name of the tool to invoke.
        parameters: Keyword parameters passed to the tool.
        thought: Optional reasoning text produced by the agent.
        action_id: Optional identifier for tracking the action.

    智能体执行的单个动作。tool_name 指定工具名称，parameters 提供关键字参数。
    thought 可记录智能体生成的推理文本，action_id 可用于跟踪动作。
    """

    tool_name: str
    parameters: dict[str, Any] = field(default_factory=dict)
    thought: str = ""
    action_id: int | None = None


@dataclass(frozen=True, slots=True)
class Observation:
    """Environment observation returned to an agent.

    Attributes:
        raw_text: Raw textual observation.
        observation_vector: Optional vector representation.
        step: Current step index.
        done: Whether the episode has ended.
        info: Additional metadata.

    环境返回给智能体的观测。raw_text 保存原始文本，observation_vector 可提供向量表示。
    step 表示当前步号，done 表示回合是否结束，info 保存附加信息。
    """

    raw_text: str
    observation_vector: np.ndarray | None = None
    step: int = 0
    done: bool = False
    info: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Reward:
    """Scalar reward and optional components.

    标量奖励及可选的奖励分项。
    """

    value: float
    components: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class StepResult:
    """Result of executing one environment step.

    环境执行一步后返回的结果。
    """

    observation: Observation
    reward: Reward
    terminated: bool
    truncated: bool
    info: dict[str, Any] = field(default_factory=dict)
