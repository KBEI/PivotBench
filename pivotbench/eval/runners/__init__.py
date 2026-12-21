"""Load historical runner exports only on request.

按需加载回合执行器的既有导出项。
"""

from importlib import import_module as _import_module
from typing import TYPE_CHECKING

from pivotbench.core.trace import EpisodeTrace

if TYPE_CHECKING:
    from pivotbench.eval.runners.closed_action import run_agentic_episode
    from pivotbench.eval.runners.open_tool import run_open_tool_episode
    from pivotbench.eval.runners.rl import run_rl_episode

__all__ = [
    "EpisodeTrace",
    "run_agentic_episode",
    "run_open_tool_episode",
    "run_rl_episode",
]

_MODULES = {
    "run_agentic_episode": "pivotbench.eval.runners.closed_action",
    "run_open_tool_episode": "pivotbench.eval.runners.open_tool",
    "run_rl_episode": "pivotbench.eval.runners.rl",
}


def __getattr__(name):
    if name not in _MODULES:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(_import_module(_MODULES[name]), name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(__all__))
