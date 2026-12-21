"""Evaluate the quickstart rule baseline and write standard reports. The policy uses only public
observations and the public action catalog.

用规则智能体评测快速开始的示例场景，并生成标准报告。策略只使用公开观测和公开动作目录。
"""

from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import mkdtemp

from pivotbench.eval.interfaces import AgenticBenchmark
from pivotbench.eval.runners import run_agentic_episode
from pivotbench.report.files import write_suite_reports
from pivotbench.suite import freeze_suite_instances

if __package__:
    from ._lib.rule_policy import RuleBasedAgenticPolicy
    from ._lib.suite import quickstart_suite
else:
    from _lib.rule_policy import RuleBasedAgenticPolicy
    from _lib.suite import quickstart_suite


def evaluate(output: Path) -> Path:
    """Evaluate all frozen quickstart instances and write the standard reports.

    评测快速开始的全部冻结实例并生成标准报告。
    """
    suite = quickstart_suite()
    output.mkdir(parents=True, exist_ok=True)
    directory = Path(mkdtemp(prefix="rule-", dir=output.resolve()))
    frozen = directory / "frozen"
    instances = freeze_suite_instances(suite, frozen)["instances"]
    tasks = [frozen / entry["path"] for entry in instances]

    traces = []
    for task, entry in zip(tasks, instances):
        with closing(AgenticBenchmark(task, execution_backend="symbolic")) as benchmark:
            trace = run_agentic_episode(
                benchmark,
                RuleBasedAgenticPolicy(),
                seed=entry["seed"],
                max_steps=entry["max_steps"],
            )
        if any(
            trace.metadata[key] != entry[key]
            for key in ("evaluation_protocol", "evaluation_config_digest")
        ):
            raise ValueError(f"Protocol or task mismatch for rule baseline, seed {entry['seed']}")
        traces.append(trace)

    destination = directory / "rule"
    write_suite_reports(destination, traces, replace(suite, interface="closed_action"),
                        input_files=tasks, baseline_id="rule")
    print(f"rule baseline: {len(traces)} episodes, {sum(trace.success for trace in traces)} task successes")
    print(destination / "benchmark_report.md")
    return destination


def main() -> None:
    """Parse run options and evaluate the rule baseline.

    读取运行参数并评测规则智能体。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("runs/quickstart/rule"))
    args = parser.parse_args()
    evaluate(args.output_dir)


if __name__ == "__main__":
    main()
