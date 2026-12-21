"""Reproducible random utilities: manage Python, NumPy, and PyTorch random states consistently.

可复现随机数工具：统一管理 Python、NumPy 与 PyTorch 随机状态。
"""

from __future__ import annotations

import random
from typing import Any


def set_seed(seed: int) -> None:
    """Set Python, NumPy, and PyTorch random seeds consistently.

    统一设置 Python、NumPy 与 PyTorch 随机种子。
    """
    random.seed(seed)
    try:
        import numpy as np

        np.random.seed(seed)
    except Exception:  # pragma: no cover
        pass
    try:
        import torch

        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
    except Exception:  # pragma: no cover
        pass


def seed_everything(seed: int) -> None:
    """Keep the old name and delegate to set_seed.

    兼容旧名称并委托给 set_seed。
    """
    set_seed(seed)


def get_random_state() -> dict[str, Any]:
    """Get a snapshot of the current random states.

    获取当前随机状态快照。
    """
    state: dict[str, Any] = {"python": random.getstate()}
    try:
        import numpy as np

        state["numpy"] = np.random.get_state()
    except Exception:  # pragma: no cover
        state["numpy"] = None
    try:
        import torch

        state["torch"] = torch.get_rng_state()
        state["torch_cuda"] = torch.cuda.get_rng_state_all() if torch.cuda.is_available() else None
    except Exception:  # pragma: no cover
        state["torch"] = None
        state["torch_cuda"] = None
    return state


def set_random_state(state: dict[str, Any]) -> None:
    """Restore a random state snapshot.

    恢复随机状态快照。
    """
    if "python" in state:
        random.setstate(state["python"])
    if state.get("numpy") is not None:
        import numpy as np

        np.random.set_state(state["numpy"])
    if state.get("torch") is not None:
        import torch

        torch.set_rng_state(state["torch"])
        if state.get("torch_cuda") is not None and torch.cuda.is_available():
            torch.cuda.set_rng_state_all(state["torch_cuda"])


def rng_choice(items: list[Any]) -> Any:
    """Randomly choose one item from a list.

    从列表中随机选择一个元素。
    """
    return random.choice(items)
