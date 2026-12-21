"""Suite definitions, loading, and instance generation.

定义和加载评测套件，并生成任务实例。
"""

from pivotbench.suite.core import BenchmarkScenario, BenchmarkSuite, CatalogSuite, load_suite, load_suite_file


def __getattr__(name):
    if name in {"generate_instance_manifest", "freeze_suite_instances"}:
        from pivotbench.suite import instance
        return getattr(instance, name)
    raise AttributeError(name)

__all__ = [
    "BenchmarkScenario",
    "BenchmarkSuite",
    "CatalogSuite",
    "freeze_suite_instances",
    "generate_instance_manifest",
    "load_suite",
    "load_suite_file",
]
