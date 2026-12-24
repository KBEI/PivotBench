"""Run an evaluation by suite name within a scenario set or by path to a custom YAML file.

按场景集中的套件名称或自定义 YAML 文件路径运行评测。
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shlex
import sys
from dataclasses import replace
from pathlib import Path

import yaml

from pivotbench.cli.scoring import add_scoring_options, scoring_options
from pivotbench.core.portable import parse_json
from pivotbench.core.exceptions import ConfigError
from pivotbench.scenario import load_scenario_set
from pivotbench.suite.instance import freeze_suite_instances
from pivotbench.report.files import write_suite_reports
from pivotbench.suite.core import load_suite
from pivotbench.suite.tasks import register_run


def _static_action(text: str) -> dict:
    try:
        value = parse_json(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc
    if not isinstance(value, dict) or not value:
        raise argparse.ArgumentTypeError("expected a non-empty JSON object")
    return value


def main(argv: list[str] | None = None) -> None:
    """Parse arguments and run the benchmark.

    解析参数并运行评测。
    """
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "replay":
        from pivotbench.cli.replay import main as replay_main

        return replay_main(argv[1:])

    parser = argparse.ArgumentParser(
        description="Run PivotBench benchmark episodes. | 运行 PivotBench benchmark episode。",
        epilog="Use 'pivotbench-benchmark replay --help' for standalone validated logs.",
    )
    parser.add_argument(
        "--suite",
        help="Suite name in a scenario set or local suite YAML path. | 场景集内的套件名称或本地 YAML 路径。",
    )
    parser.add_argument("--scenario-set-root", help="Scenario set directory, manifest or registered name. | 场景集目录、清单或注册名。")
    parser.add_argument("--output-dir", help="Output directory. | 输出目录。")
    backend = parser.add_mutually_exclusive_group()
    backend.add_argument("--dry-run", action="store_true", help="Use the symbolic backend. | 使用符号后端。")
    backend.add_argument(
        "--docker-backend",
        action="store_true",
        help="Use Docker for the predefined-action setting (PA). The command-line setting (CLI) uses Docker by default. | 预定义动作设置使用 Docker 执行。命令行设置默认使用 Docker。",
    )
    policy_source = parser.add_mutually_exclusive_group()
    policy_source.add_argument("--policy-command", default="", help="External JSONL policy command. | 外部 JSONL policy 命令。")
    parser.add_argument(
        "--policy-timeout", type=float, default=60.0, metavar="SECONDS",
        help="Deadline per JSONL exchange (default 60s). | 单次 JSONL 通信超时秒数，默认 60 秒。",
    )
    policy_source.add_argument(
        "--static-action",
        type=_static_action,
        default='{"type":"wait"}',
        help="Static JSON tool call when no command is provided. | 无外部命令时的静态 JSON tool call。",
    )
    parser.add_argument("--baseline-id", default=None, help="Baseline identifier for reports. | 写入报告的 baseline 标识。")
    parser.add_argument(
        "--resource-source",
        default=None,
        help="Override the scenario resource source (e.g. vulhub, compose, dockerfile, image, local). | 覆盖场景资源来源。",
    )
    parser.add_argument(
        "--resource-root",
        default=None,
        help="Override the local resource root for custom sources. | 覆盖自定义资源的本地根目录。",
    )
    parser.add_argument("--interface", choices=["closed_action", "open_tool"], default=None, help="JSON policy interface. Use RLBenchmark in Python for Gymnasium.")
    parser.add_argument("--difficulty", default=None, help="Override suite difficulty. | 覆盖 suite difficulty 元数据。")
    parser.add_argument(
        "--freeze-instances",
        action="store_true",
        help="Freeze suite seeds into concrete scenario YAMLs and a manifest, then exit. | 冻结 suite seed 为实例 YAML 与 manifest 后退出。",
    )
    add_scoring_options(parser)
    args = parser.parse_args(argv)
    if scoring_options(args) and not args.freeze_instances:
        parser.error("Scoring options require replay or --freeze-instances with a standalone replay suite")
    if not math.isfinite(args.policy_timeout) or args.policy_timeout <= 0:
        parser.error("--policy-timeout must be a positive finite number of seconds")
    if args.baseline_id is not None and not args.baseline_id.strip():
        parser.error("--baseline-id must be a non-empty label")
    try:
        _run(args, parser)
    except (ConfigError, OSError, ValueError, yaml.YAMLError) as error:
        parser.error(str(error))


def _run(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Resolve the evaluation request and report the outcome of the run.

    解析评测任务并输出本次运行的结果。
    """
    reference = args.suite
    if args.suite is None:
        try:
            scenario_set = load_scenario_set(args.scenario_set_root)
            args.suite = scenario_set.default_suite()
            reference = scenario_set.suite_path(args.suite)
        except ConfigError as error:
            parser.error(f"Supply --suite or select a scenario set with a default suite. {error}")
    if args.output_dir is None:
        name = Path(args.suite).stem if Path(args.suite).is_file() else args.suite
        slug = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "suite"
        args.output_dir = str(Path("runs/benchmark") / slug)
    selection = {"scenario_set_root": args.scenario_set_root} if args.scenario_set_root else {}

    if args.freeze_instances:
        resource_overrides = (
            {"resource_root": args.resource_root} if args.resource_root is not None else None
        )
        manifest = freeze_suite_instances(
            reference,
            args.output_dir,
            **selection,
            **scoring_options(args),
            resource_source=args.resource_source,
            resource_overrides=resource_overrides,
        )
        print(
            json.dumps(
                {
                    "suite_id": manifest["suite_id"],
                    "instances": len(manifest["instances"]),
                    "output_dir": str(Path(args.output_dir)),
                    "manifest": str(Path(args.output_dir) / "manifest.yaml"),
                },
                ensure_ascii=False,
            )
        )
        return

    suite = load_suite(reference, **selection).with_metadata_overrides(
        difficulty=args.difficulty,
    )
    interface = args.interface or suite.interface or "closed_action"
    suite = replace(suite, interface=interface)
    if interface not in ("open_tool", "closed_action"):
        parser.error(f"Unsupported JSON policy interface {interface!r}. Use RLBenchmark in Python or the replay CLI.")

    from pivotbench.eval.interfaces import AgenticBenchmark, OpenToolBenchmark
    from pivotbench.eval.policy import CommandPolicy, StaticPolicy
    from pivotbench.eval.runners import run_agentic_episode, run_open_tool_episode

    docker_backend = (
        (interface == "open_tool" and not args.dry_run)
        or (interface == "closed_action" and args.docker_backend)
    )
    output_dir = Path(args.output_dir)
    traces = []
    seen = set()
    for scenario, seed, max_steps in suite.iter_runs():
        overrides = {
            "seed": seed,
            "max_steps": max_steps,
            "run_id": f"{suite.suite_id}_{scenario.scenario_id or scenario.path.stem}_{seed}",
            "execution_backend": "docker" if docker_backend else "symbolic",
        }
        if args.resource_source is not None:
            overrides["resource_source"] = args.resource_source
        if args.resource_root is not None:
            overrides["resource_root"] = args.resource_root
        benchmark = OpenToolBenchmark(scenario.path, **overrides) if interface == "open_tool" else AgenticBenchmark(scenario.path, **overrides)
        try:
            register_run(seen, scenario, benchmark.scenario_id, seed)
            if args.policy_command:
                policy = CommandPolicy(
                    shlex.split(args.policy_command), cwd=Path.cwd(), timeout_seconds=args.policy_timeout,
                )
            else:
                policy = StaticPolicy(args.static_action)
        except BaseException:
            benchmark.close()
            raise
        # The loader has already applied suite overrides and seed perturbations.
        # 加载器已应用套件的覆盖配置和种子扰动。
        runner = run_open_tool_episode if interface == "open_tool" else run_agentic_episode
        trace = runner(benchmark, policy, seed=seed)
        overrides_for_trace = {}
        if args.difficulty is not None and trace.metadata is not None:
            metadata = dict(trace.metadata)
            if "difficulty" in metadata and metadata["difficulty"] != suite.difficulty:
                metadata.setdefault("scenario_difficulty", metadata["difficulty"])
                metadata["difficulty"] = suite.difficulty
                overrides_for_trace["metadata"] = metadata
        if scenario.family_id is not None:
            overrides_for_trace["family_id"] = scenario.family_id
        if scenario.instance_id is not None:
            overrides_for_trace["instance_id"] = scenario.instance_id
        if scenario.instance_kind is not None:
            overrides_for_trace["instance_kind"] = scenario.instance_kind
        traces.append(replace(trace, **overrides_for_trace) if overrides_for_trace else trace)

    write_suite_reports(output_dir, traces, suite, input_files=(), baseline_id=args.baseline_id)
    print(
        json.dumps(
            {
                "suite_id": suite.suite_id,
                "difficulty": suite.difficulty,
                "interface": interface,
                "execution_backend": "docker" if docker_backend else "symbolic",
                "baseline_id": args.baseline_id,
                "episodes": len(traces),
                "output_dir": str(output_dir),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
