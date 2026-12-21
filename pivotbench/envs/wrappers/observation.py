"""Observation wrapper: transforms observations without changing the main environment logic.

观测包装器：在不改变环境主体逻辑的情况下转换观测。
"""

from __future__ import annotations

from typing import Any

from pivotbench.core.base_env import BaseEnv, reset_episode
from pivotbench.core.types import Action, Observation, StepResult


class ObservationWrapper(BaseEnv):
    """Base wrapper for environment observations.

    环境观测包装基类。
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

    def observation(self, obs: Observation) -> Observation:
        """Transform an observation, unchanged by default.

        转换观测，默认不修改。
        """
        return obs

    def reset(self, seed: int | None = None, *, max_steps: int | None = None) -> Observation:
        """Reset the environment and transform the initial observation.

        重置环境并转换初始观测。
        """
        return self.observation(reset_episode(self.env, seed=seed, max_steps=max_steps))

    def step(self, action: Action) -> StepResult:
        """Execute an action and transform the observation in the result.

        执行动作并转换结果中的观测。
        """
        result = self.env.step(action)
        return StepResult(
            observation=self.observation(result.observation),
            reward=result.reward,
            terminated=result.terminated,
            truncated=result.truncated,
            info=result.info,
        )

    def close(self) -> None:
        """Close the wrapped environment.

        关闭被包装环境。
        """
        self.env.close()
