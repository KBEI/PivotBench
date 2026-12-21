"""Helpers for the isolated service-name regression tests.

隔离环境中服务名回归测试的辅助函数。
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import mkdtemp

from pivotbench.eval.interfaces import AgenticBenchmark, OpenToolBenchmark, RLBenchmark
from pivotbench.eval.runners import run_agentic_episode, run_open_tool_episode, run_rl_episode
from pivotbench.report.files import write_suite_reports
from pivotbench.suite import freeze_suite_instances, load_suite

from . import llm, ppo

HERE = Path(__file__).resolve().parent
INTERFACES = {
    "ppo": (RLBenchmark, run_rl_episode, "rl"),
    "actions": (AgenticBenchmark, run_agentic_episode, "closed_action"),
    "cli": (OpenToolBenchmark, run_open_tool_episode, "open_tool"),
}


def evaluate(mode, output, *, backend, model=None, port=1234):
    checkpoint = output / "ppo.npz"
    if mode == "ppo" and not checkpoint.is_file():
        raise ValueError("Missing PPO checkpoint for service-name fixture.")
    suite = load_suite(HERE / "suite.yaml")
    interface, runner, label = INTERFACES[mode]
    suite = replace(suite, interface=label)
    directory = Path(mkdtemp(prefix=mode + "-", dir=output.resolve()))
    [entry] = freeze_suite_instances(
        suite, directory / "frozen", pin_local_images=backend == "docker",
        resource_overrides={"resource_root": str(HERE / "service")},
    )["instances"]
    task = directory / "frozen" / entry["path"]
    with closing(interface(task, execution_backend=backend, run_id=directory.name,
                           output_root=directory / "projects", validate_templates=True)) as env:
        if mode == "ppo":
            agent = ppo.load_policy(env, entry["max_steps"], checkpoint)
        else:
            agent = llm.policy(mode, model, port)
        trace = runner(env, agent, seed=entry["seed"], max_steps=entry["max_steps"])
    write_suite_reports(directory, [trace], suite, input_files=(task,))
    print(f"{mode} ({backend})  success={trace.success}  steps={trace.steps}")
    print(directory / "benchmark_report.md")
    return directory
