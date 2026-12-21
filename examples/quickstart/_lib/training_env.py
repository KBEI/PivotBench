"""Gymnasium wrapper shared by the PPO training examples.

PPO 训练示例共用的 Gymnasium 包装器。
"""

from __future__ import annotations

from typing import Any

import gymnasium as gym
from gymnasium import spaces

from .ppo import semantic_action_catalog


class SemanticActionEnv(gym.Wrapper):
    """Expose the scenario action catalog as a compact Discrete action space.

    将场景的动作目录映射为紧凑的 Discrete 动作空间。
    """

    def __init__(self, env: Any) -> None:
        super().__init__(env)
        self.catalog = semantic_action_catalog(env)
        if not self.catalog:
            raise ValueError("The scenario has no representable catalog actions.")
        self._coordinates = [tuple(entry["coordinates"]) for entry in self.catalog]
        self.observation_space = env.observation_space
        self.action_space = spaces.Discrete(len(self._coordinates))

    def step(self, action: Any) -> tuple[Any, float, bool, bool, dict[str, Any]]:
        """Check the catalog index and pass its structured coordinates to the environment.

        检查动作编号，将对应的结构化坐标交给环境执行。
        """
        index = int(action)
        if not 0 <= index < len(self._coordinates):
            raise ValueError(f"catalog action index out of range: {index}")
        return self.env.step(self._coordinates[index])
