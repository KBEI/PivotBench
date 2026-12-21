"""Public entry points for the command line and evaluation.

统一导出命令行与评测入口。
"""

from importlib import import_module

from pivotbench.score.metrics import EpisodeMetrics, aggregate_metrics, compute_attack_score, compute_episode_metrics
from pivotbench.report.core import build_report_payload
from pivotbench.suite.core import BenchmarkScenario, BenchmarkSuite, load_suite
from pivotbench.core.trace import EpisodeTrace


def __getattr__(name):
    if name not in __all__:
        raise AttributeError(name)
    if name == "main":
        module = "pivotbench.cli.main"
    elif name in {"generate_instance_manifest", "freeze_suite_instances"}:
        module = "pivotbench.suite.instance"
    else:
        module = "pivotbench.eval"
    value = getattr(import_module(module), name)
    globals()[name] = value
    return value


__all__ = [
    "AgenticBenchmark",
    "BenchmarkScenario",
    "BenchmarkSuite",
    "BenchmarkPolicy",
    "CommandPolicy",
    "EpisodeMetrics",
    "EpisodeTrace",
    "JsonlCommandPolicy",
    "PythonCallbackPolicy",
    "RLBenchmark",
    "OpenToolBenchmark",
    "StaticPolicy",
    "TextObservationRenderer",
    "aggregate_metrics",
    "build_report_payload",
    "compute_attack_score",
    "compute_episode_metrics",
    "freeze_suite_instances",
    "generate_instance_manifest",
    "load_suite",
    "main",
    "make_gym_env",
    "render_text_observation",
    "run_agentic_episode",
    "run_open_tool_episode",
    "run_rl_episode",
]


def __dir__():
    return sorted(set(globals()) | set(__all__))
