"""Evaluate an OpenAI-compatible chat model in the command-line setting. The symbolic backend is
the default.

在命令行设置下评测兼容 OpenAI 的对话模型，默认使用模拟后端。
"""

from __future__ import annotations

import argparse
import os
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import mkdtemp

from pivotbench.eval.interfaces import OpenToolBenchmark
from pivotbench.eval.runners import run_open_tool_episode
from pivotbench.report.files import write_suite_reports
from pivotbench.suite import freeze_suite_instances

if __package__:
    from ._lib.llm import (
        LlmCallLog,
        LlmOpenToolPolicy,
        OpenAIChatModel,
        endpoint_host,
    )
    from ._lib.suite import quickstart_suite
else:
    from _lib.llm import LlmCallLog, LlmOpenToolPolicy, OpenAIChatModel, endpoint_host
    from _lib.suite import quickstart_suite


def build_parser() -> argparse.ArgumentParser:
    """Define options for the model, execution backend and command-line evaluation.

    定义模型、执行后端和命令行评测选项。
    """
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=None, help="Chat model name (default: OPENAI_MODEL).")
    parser.add_argument("--base-url", default=None, help="OpenAI-compatible base URL (default: OPENAI_BASE_URL).")
    parser.add_argument("--api-key-env", default="OPENAI_API_KEY", help="Environment variable holding the API key.")
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--max-tokens", type=int, default=None, help="Optional maximum output tokens.")
    parser.add_argument("--timeout", type=float, default=120.0, help="Request timeout in seconds.")
    parser.add_argument("--max-retries", type=int, default=2, help="SDK transport retries per request.")
    parser.add_argument("--seeds", nargs="+", type=int, default=None, help="Optional subset of evaluation seeds.")
    parser.add_argument("--max-steps", type=int, default=None, help="Optional shorter per-episode budget (<= frozen limit).")
    parser.add_argument(
        "--backend",
        choices=("symbolic", "docker"),
        default="symbolic",
        help="Use simulated feedback (symbolic, default) or container execution (docker).",
    )
    parser.add_argument("--output-dir", type=Path, default=Path("runs/quickstart/llm_open_tool"))
    return parser


def evaluate(args: argparse.Namespace) -> Path:
    """Record tool calls and evaluation results and return the report directory.

    记录工具调用和评测结果，返回报告目录。
    """
    suite = quickstart_suite()
    output = args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    directory = Path(mkdtemp(prefix="run-", dir=output.resolve()))
    frozen = directory / "frozen"
    instances = freeze_suite_instances(suite, frozen)["instances"]
    if args.seeds:
        available = {entry["seed"] for entry in instances}
        unknown = sorted(set(args.seeds) - available)
        if unknown:
            raise SystemExit(f"Seeds {unknown} are not in the quickstart suite; available: {sorted(available)}")
        instances = [entry for entry in instances if entry["seed"] in set(args.seeds)]
    tasks = [frozen / entry["path"] for entry in instances]

    try:
        model = OpenAIChatModel(
            args.model or os.environ.get("OPENAI_MODEL", ""),
            base_url=args.base_url,
            api_key_env=args.api_key_env,
            temperature=args.temperature,
            max_tokens=args.max_tokens,
            timeout=args.timeout,
            max_retries=args.max_retries,
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    destination = directory / "open_tool"
    call_log = LlmCallLog(destination)
    policy = LlmOpenToolPolicy(model, call_log=call_log)
    traces = []
    for task, entry in zip(tasks, instances):
        with closing(
            OpenToolBenchmark(task, execution_backend=args.backend, allow_host_execution=False)
        ) as benchmark:
            if not traces:
                print(f"Scenario: {benchmark.scenario_id}")
                print("Interface: OpenTool")
                print(f"Execution backend: {benchmark.env.execution_backend}")
            trace = run_open_tool_episode(
                benchmark,
                policy,
                seed=entry["seed"],
                max_steps=args.max_steps if args.max_steps is not None else entry["max_steps"],
            )
        if any(
            trace.metadata[key] != entry[key]
            for key in ("evaluation_protocol", "evaluation_config_digest")
        ):
            raise ValueError(f"Protocol or task mismatch for LLM tool evaluation, seed {entry['seed']}")
        traces.append(trace)

    write_suite_reports(destination, traces, replace(suite, interface="open_tool"),
                        input_files=tasks, baseline_id="llm_open_tool")
    call_log.write_summary(
        {
            "interface": "open_tool",
            "execution_backend": args.backend,
            "model": model.model_name,
            "endpoint_host": endpoint_host(getattr(model, "base_url", None)),
            "temperature": args.temperature,
            "max_tokens": args.max_tokens,
            "suite_id": suite.suite_id,
            "episodes": len(traces),
        }
    )
    print(f"llm open_tool: {len(traces)} episodes, {sum(trace.success for trace in traces)} task successes")
    print(f"LLM calls: {call_log.total_calls}, parse errors: {call_log.parse_errors}")
    print(destination / "benchmark_report.md")
    return destination


def main() -> None:
    """Parse arguments and run the command-line evaluation.

    解析参数并启动命令行评测。
    """
    args = build_parser().parse_args()
    evaluate(args)


if __name__ == "__main__":
    main()
