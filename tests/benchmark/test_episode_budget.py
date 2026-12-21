"""Check that the quickstart policies, the simulator and reports see one step budget.

检查快速开始的策略、模拟器和报告是否使用同一个步数预算。
"""

from dataclasses import replace
import json
from unittest.mock import Mock

import pytest

from examples.quickstart._lib.llm import Completion, LlmClosedActionPolicy, LlmOpenToolPolicy
from examples.quickstart._lib.rule_policy import RuleBasedAgenticPolicy
from examples.quickstart._lib.suite import quickstart_suite
from pivotbench.eval.interfaces import AgenticBenchmark, OpenToolBenchmark, RLBenchmark
from pivotbench.eval.progress import BenchmarkProgress
from pivotbench.eval.runners import run_agentic_episode, run_open_tool_episode, run_rl_episode
from pivotbench.report.files import write_suite_reports
from pivotbench.suite import freeze_suite_instances


@pytest.fixture
def frozen_task(tmp_path):
    suite = replace(quickstart_suite(), seeds=(42,))
    directory = tmp_path / "frozen"
    [entry] = freeze_suite_instances(suite, directory)["instances"]
    assert entry["max_steps"] == 50
    return suite, directory / entry["path"], entry["evaluation_config_digest"]


@pytest.mark.parametrize("interface,benchmark_type,runner", [
    ("closed_action", AgenticBenchmark, run_agentic_episode),
    ("open_tool", OpenToolBenchmark, run_open_tool_episode),
    ("rl", RLBenchmark, run_rl_episode),
])
def test_short_runs_and_default_share_one_frozen_instance(
    frozen_task, tmp_path, interface, benchmark_type, runner,
):
    suite, path, digest = frozen_task
    benchmark = benchmark_type(path, execution_backend="symbolic")
    if interface == "rl":
        policy = Mock(return_value=benchmark.env.codec.indices_from_template({"type": "wait"}))
    else:
        model = Mock()
        if interface == "closed_action":
            reply = {"action_id": benchmark.benchmark_actions.index({"type": "wait"})}
            policy = LlmClosedActionPolicy(model)
        else:
            reply = {"type": "shell", "cmd": "echo quickstart"}
            policy = LlmOpenToolPolicy(model)
        model.complete.return_value = Completion(text=json.dumps(reply))

    # A short run must neither shrink the next run's ceiling nor overwrite the frozen task.
    # 缩短单次运行的预算，不能降低下次运行的上限或覆盖冻结任务。
    for requested, limit in ((2, 2), (5, 5), (None, 50)):
        progress = Mock(spec=BenchmarkProgress)
        trace = runner(benchmark, policy, max_steps=requested, progress=progress)
        assert trace.steps == limit and not trace.success
        assert trace.metrics.score_efficiency == 0
        updates = [call.kwargs for call in progress.step_update.call_args_list]
        assert [(u["limit"], u["terminated"], u["truncated"]) for u in updates] == [
            (limit, False, step == limit) for step in range(1, limit + 1)
        ]
        if interface == "rl":
            assert policy.call_count == limit
            for step, call in enumerate(policy.call_args_list):
                vector, info = call.args
                assert info["max_steps"] == limit
                assert vector[:2] == pytest.approx((step / limit, (limit - step) / limit))
            policy.reset_mock()
        else:
            assert model.complete.call_count == limit
            assert policy.call_log.parse_errors == 0
            for step, call in enumerate(model.complete.call_args_list):
                lines = call.kwargs["user_prompt"].splitlines()
                episode = json.loads(lines[lines.index("## Episode") + 1])
                observation = json.loads(lines[lines.index("## Observation") + 1])
                assert episode["step"] == step and not episode["done"]
                assert episode["max_steps"] == observation["max_steps"] == limit
            model.reset_mock()

        output = tmp_path / str(limit)
        write_suite_reports(output, [trace], replace(suite, interface=interface), input_files=[path])
        markdown = (output / "benchmark_report.md").read_text(encoding="utf-8")
        assert {f"max_steps={limit}", "scenario_max_steps=50"}.issubset(markdown.split())
        [record] = json.loads((output / "benchmark_report.json").read_bytes())["episodes"]
        for episode in (record, json.loads((output / "episodes.jsonl").read_bytes())):
            metadata = episode["metadata"]
            assert episode["steps"] == episode["max_steps"] == metadata["max_steps"] == limit
            assert episode["scenario_max_steps"] == metadata["scenario_max_steps"] == 50
            assert metadata["evaluation_config_digest"] == digest


def test_success_on_last_allowed_step_takes_priority_over_truncation(frozen_task):
    _, path, _ = frozen_task
    benchmark = AgenticBenchmark(path, execution_backend="symbolic")
    for limit, success in ((9, False), (10, True), (50, True)):
        progress = Mock(spec=BenchmarkProgress)
        trace = run_agentic_episode(benchmark, RuleBasedAgenticPolicy(), max_steps=limit, progress=progress)
        assert trace.steps == min(limit, 10)
        assert trace.success is success
        assert trace.metrics.score_efficiency == pytest.approx(1 - trace.steps / limit)
        last = progress.step_update.call_args.kwargs
        assert last["terminated"] is success
        assert last["truncated"] == (not success)
