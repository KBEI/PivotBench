"""Core space definitions for observations and actions.

定义观测空间和动作空间。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import numpy as np


class Space(ABC):
    """Abstract base class for all spaces.

    所有空间的抽象基类。
    """

    @abstractmethod
    def sample(self) -> Any:
        """Return a random sample from the space.

        从空间中随机采样并返回样本。
        """
        raise NotImplementedError

    @abstractmethod
    def contains(self, x: Any) -> bool:
        """Return whether ``x`` belongs to the space.

        判断 x 是否属于该空间。
        """
        raise NotImplementedError


@dataclass(slots=True)
class DiscreteSpace(Space):
    """Finite discrete space with values in ``[0, n-1]``.

    取值范围为 [0, n-1] 的有限离散空间。
    """

    n: int

    def sample(self) -> int:
        """Draw an integer uniformly from 0 through n-1.

        从 0 到 n-1 等概率抽取一个整数。
        """
        return int(np.random.randint(0, self.n))

    def contains(self, x: Any) -> bool:
        """Check whether x is an integer from 0 through n-1.

        检查 x 是否为 0 到 n-1 之间的整数。
        """
        return isinstance(x, int) and 0 <= x < self.n


@dataclass(slots=True)
class TextSpace(Space):
    """Variable-length random text space.

    长度可变的文本空间。
    """

    max_length: int

    def sample(self) -> str:
        """Generate a random string of 1 to max_length lowercase letters and digits.

        用小写英文字母和数字生成长度在 1 到 max_length 之间的随机字符串。
        """
        length = int(np.random.randint(1, self.max_length + 1))
        alphabet = list("abcdefghijklmnopqrstuvwxyz0123456789")
        return "".join(np.random.choice(alphabet, size=length))

    def contains(self, x: Any) -> bool:
        """Check whether x is a string no longer than max_length.

        检查 x 是否为长度不超过 max_length 的字符串。
        """
        return isinstance(x, str) and len(x) <= self.max_length


@dataclass(slots=True)
class VectorSpace(Space):
    """A space of NumPy arrays with a fixed shape.

    由形状固定的 NumPy 数组构成的空间。
    """

    shape: tuple[int, ...]

    def sample(self) -> np.ndarray:
        """Draw an array of the specified shape from the standard normal distribution.

        按指定形状生成服从标准正态分布的随机数组。
        """
        return np.random.randn(*self.shape)

    def contains(self, x: Any) -> bool:
        """Check whether x is a NumPy array of the expected shape.

        检查 x 是否为形状匹配的 NumPy 数组。
        """
        return isinstance(x, np.ndarray) and x.shape == self.shape


@dataclass(slots=True)
class JSONSpace(Space):
    """A simple space of JSON-like objects described by a dictionary of fields.

    用字典描述字段的简易 JSON 对象空间。
    """

    schema: dict[str, Any] = field(default_factory=dict)

    def sample(self) -> dict[str, Any]:
        """Build a sample dictionary recursively from the field definitions.

        按字段定义递归生成示例字典。
        """
        sample: dict[str, Any] = {}
        for key, value in self.schema.items():
            if isinstance(value, dict):
                sample[key] = JSONSpace(value).sample()
            elif value == "string":
                sample[key] = "sample"
            elif value == "number":
                sample[key] = 0
            elif value == "integer":
                sample[key] = 0
            elif value == "boolean":
                sample[key] = False
            else:
                sample[key] = value
        return sample

    def contains(self, x: Any) -> bool:
        """Check only that x is a dictionary containing every required top-level key.

        仅检查 x 是否为包含全部顶层必需键的字典。
        """
        return isinstance(x, dict) and all(key in x for key in self.schema)
