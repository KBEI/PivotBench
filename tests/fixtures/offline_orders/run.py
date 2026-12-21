"""Execute one frozen order task through the three original PivotBench interfaces.

通过 PivotBench 的三个接口运行同一个冻结订单任务。
"""

from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
from tempfile import mkdtemp

from pivotbench.eval.interfaces import AgenticBenchmark, OpenToolBenchmark, RLBenchmark
from pivotbench.eval.policy import StaticPolicy
from pivotbench.eval.runners import run_agentic_episode, run_open_tool_episode, run_rl_episode
from pivotbench.report.files import write_suite_reports
from pivotbench.suite import freeze_suite_instances, load_suite


HERE = Path(__file__).resolve().parent
RUNNERS = (
    (AgenticBenchmark, run_agentic_episode, "closed_action"),
    (RLBenchmark, run_rl_episode, "rl"),
    (OpenToolBenchmark, run_open_tool_episode, "open_tool"),
)


class OrderPolicy(StaticPolicy):
    """Same logical decisions for both Compose projects. Only the API encoding differs.

    两个 Compose 项目使用相同的决策逻辑，仅 API 编码不同。
    """

    def __init__(self, benchmark):
        super().__init__()
        self.benchmark = benchmark
        self.steps = iter(range(3))

    def act(self, observation, info=None):
        index = next(self.steps)
        if isinstance(self.benchmark, RLBenchmark):
            action = self.benchmark.core_env.scenario.benchmark_actions[index]
            return self.benchmark.env.codec.indices_from_template(action)
        if isinstance(self.benchmark, AgenticBenchmark):
            return {"action_id": index}
        return (
            {"type": "shell", "cmd": """curl -i -sS -X PUT -H 'Content-Type: application/json' --data-raw '{"state":"packed"}' http://portal:80/records/order.json"""},
            {"type": "shell", "cmd": "curl -i -sS http://portal:80/records/order.json"},
            {"type": "submit", "target": "portal", "evidence": "receipt"},
        )[index]


def run(root: Path, output: Path, *, symbolic: bool, source: str | None = None) -> dict:
    suite = load_suite(HERE / "suite.yaml")
    [entry] = freeze_suite_instances(
        suite, output / "frozen", resource_source=source, resource_overrides={"resource_root": str(root.resolve())},
        pin_local_images=not symbolic,
    )["instances"]
    task = output / "frozen" / entry["path"]
    results = {}
    for interface, runner, label in RUNNERS:
        with closing(interface(
            task, execution_backend="symbolic" if symbolic else "docker",
            run_id=label, output_root=output / "projects", validate_templates=True,
        )) as benchmark:
            trace = runner(benchmark, OrderPolicy(benchmark), seed=entry["seed"], max_steps=entry["max_steps"])
        write_suite_reports(output / label, [trace], replace(suite, interface=label), input_files=(task,))
        results[interface.__name__] = {
            "digest": trace.metadata["evaluation_config_digest"],
            "steps": trace.steps, "success": trace.success, "reward": trace.total_reward,
            "completion": trace.metrics.event_completion_rate,
            "credited": [e.get("method", e["type"]) for e in trace.events if e.get("credited")],
        }
    (output / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resource-root", type=Path, default=HERE / "first")
    parser.add_argument("--resource-source", choices=("local", "compose", "image", "dockerfile"),
                        help="Optionally require the selected adapter's input checks")
    parser.add_argument("--output-dir", type=Path, default=Path("runs/orders"))
    parser.add_argument("--symbolic", action="store_true", help="Use the in-process simulator without Docker")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    output = Path(mkdtemp(prefix="orders-", dir=args.output_dir.resolve()))
    results = run(args.resource_root.expanduser(), output, symbolic=args.symbolic, source=args.resource_source)
    print(output)
    print(json.dumps(results, indent=2))
    first = results[AgenticBenchmark.__name__]
    return 0 if first["success"] and all(value == first for value in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
