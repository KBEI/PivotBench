"""PivotBench environment abstractions.

PivotBench 的环境抽象接口。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from pivotbench.core.spaces import Space
from pivotbench.core.types import Action, Observation, StepResult


def reset_episode(env: Any, *, seed: int | None, max_steps: int | None) -> Any:
    """Pass max_steps to reset only when the caller specifies a step limit.

    仅在调用方指定回合步数上限时，才向 reset 传入 max_steps。
    """
    if max_steps is None:
        return env.reset(seed=seed)
    return env.reset(seed=seed, max_steps=max_steps)


class BaseEnv(ABC):
    """Abstract environment interface.

    定义环境的抽象接口。
    """

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    @property
    @abstractmethod
    def observation_space(self) -> Space:
        """Return the observation space.

        返回观测空间。
        """
        raise NotImplementedError

    @property
    @abstractmethod
    def action_space(self) -> Space:
        """Return the action space.

        返回动作空间。
        """
        raise NotImplementedError

    @property
    @abstractmethod
    def max_steps(self) -> int:
        """Return the maximum number of steps per episode.

        返回每个回合的最大步数。
        """
        raise NotImplementedError

    @abstractmethod
    def reset(self, seed: int | None = None, *, max_steps: int | None = None) -> Observation:
        """Reset the environment and return the initial observation.

        重置环境并返回初始观测。
        """
        raise NotImplementedError

    @abstractmethod
    def step(self, action: Action) -> StepResult:
        """Execute one action in the environment.

        在环境中执行一个动作。
        """
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        """Release any environment resources.

        释放环境占用的资源。
        """
        raise NotImplementedError
