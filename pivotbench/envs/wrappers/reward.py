"""Reward wrapper: transforms rewards after the environment returns a result.

奖励包装器：在环境返回结果后转换奖励。
"""

from __future__ import annotations

from typing import Any

from pivotbench.core.base_env import BaseEnv, reset_episode
from pivotbench.core.types import Action, Observation, Reward, StepResult


class RewardWrapper(BaseEnv):
    """Base wrapper for environment rewards.

    环境奖励包装基类。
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

    def reward(self, rew: Reward) -> Reward:
        """Transform a reward, unchanged by default.

        转换奖励，默认不修改。
        """
        return rew

    def reset(self, seed: int | None = None, *, max_steps: int | None = None) -> Observation:
        """Forward environment reset.

        转发环境重置。
        """
        return reset_episode(self.env, seed=seed, max_steps=max_steps)

    def step(self, action: Action) -> StepResult:
        """Execute an action and transform the reward in the result.

        执行动作并转换结果中的奖励。
        """
        result = self.env.step(action)
        return StepResult(
            observation=result.observation,
            reward=self.reward(result.reward),
            terminated=result.terminated,
            truncated=result.truncated,
            info=result.info,
        )

    def close(self) -> None:
        """Close the wrapped environment.

        关闭被包装环境。
        """
        self.env.close()
