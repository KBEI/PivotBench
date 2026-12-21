"""Action wrapper: transforms actions before they enter the environment.

动作包装器：在动作进入环境前进行转换。
"""

from __future__ import annotations

from typing import Any

from pivotbench.core.base_env import BaseEnv, reset_episode
from pivotbench.core.types import Action, Observation, StepResult


class ActionWrapper(BaseEnv):
    """Base wrapper for environment actions.

    环境动作包装基类。
    """

    def __init__(self, env: BaseEnv) -> None:
        """Store the wrapped environment.

        保存被包装环境。
        """
        self.env = env
        self.config = getattr(env, "config", {})

    @property
    def observation_space(self) -> Any:
        """Forward the observation space.

        转发观测空间。
        """
        return self.env.observation_space

    @property
    def action_space(self) -> Any:
        """Forward the action space.

        转发动作空间。
        """
        return self.env.action_space

    @property
    def max_steps(self) -> int:
        """Forward the maximum number of steps.

        转发最大步数。
        """
        return self.env.max_steps

    def action(self, act: Action) -> Action:
        """Transform an action, unchanged by default.

        转换动作，默认不修改。
        """
        return act

    def reset(self, seed: int | None = None, *, max_steps: int | None = None) -> Observation:
        """Forward environment reset.

        转发环境重置。
        """
        return reset_episode(self.env, seed=seed, max_steps=max_steps)

    def step(self, action: Action) -> StepResult:
        """Transform the action and execute one step.

        转换动作后执行一步。
        """
        return self.env.step(self.action(action))

    def close(self) -> None:
        """Close the wrapped environment.

        关闭被包装环境。
        """
        self.env.close()
