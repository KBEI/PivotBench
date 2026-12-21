"""Public evaluation names. Importing the package does not load a concrete environment.

公开的评测接口。导入此包时不会加载具体环境。
"""

from importlib import import_module as _import_module
from typing import TYPE_CHECKING

from pivotbench.core.trace import EpisodeTrace

if TYPE_CHECKING:
    from pivotbench.eval.interfaces import AgenticBenchmark, OpenToolBenchmark, RLBenchmark, make_gym_env
    from pivotbench.eval.policy import (
        BenchmarkPolicy, CommandPolicy, JsonlCommandPolicy, PythonCallbackPolicy, StaticPolicy,
    )
    from pivotbench.eval.renderer import TextObservationRenderer, render_text_observation
    from pivotbench.eval.runners import run_agentic_episode, run_open_tool_episode, run_rl_episode

__all__ = [
    "AgenticBenchmark",
    "BenchmarkPolicy",
    "CommandPolicy",
    "EpisodeTrace",
    "JsonlCommandPolicy",
    "OpenToolBenchmark",
    "PythonCallbackPolicy",
    "RLBenchmark",
    "StaticPolicy",
    "TextObservationRenderer",
    "make_gym_env",
    "render_text_observation",
    "run_agentic_episode",
    "run_open_tool_episode",
    "run_rl_episode",
]

_MODULES = {
    "AgenticBenchmark": "pivotbench.eval.interfaces",
    "OpenToolBenchmark": "pivotbench.eval.interfaces",
    "RLBenchmark": "pivotbench.eval.interfaces",
    "make_gym_env": "pivotbench.eval.interfaces",
    "BenchmarkPolicy": "pivotbench.eval.policy",
    "CommandPolicy": "pivotbench.eval.policy",
    "JsonlCommandPolicy": "pivotbench.eval.policy",
    "PythonCallbackPolicy": "pivotbench.eval.policy",
    "StaticPolicy": "pivotbench.eval.policy",
    "TextObservationRenderer": "pivotbench.eval.renderer",
    "render_text_observation": "pivotbench.eval.renderer",
    "run_agentic_episode": "pivotbench.eval.runners",
    "run_open_tool_episode": "pivotbench.eval.runners",
    "run_rl_episode": "pivotbench.eval.runners",
}


def __getattr__(name):
    if name not in _MODULES:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(_import_module(_MODULES[name]), name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(__all__))
