"""One measurement window per episode across all interactive interfaces.

各交互接口使用相同的回合计时范围。
"""

from io import StringIO
from unittest.mock import Mock

import pytest
import yaml

from pivotbench.core.exceptions import ConfigError
from pivotbench.core.types import Action
from pivotbench.suite.core import BenchmarkSuite
from pivotbench.eval.interfaces import AgenticBenchmark, OpenToolBenchmark, RLBenchmark
from pivotbench.eval.progress import BenchmarkProgress
from pivotbench.eval.runners import run_agentic_episode, run_open_tool_episode, run_rl_episode


@pytest.fixture
def clock_task(tmp_path):
    path = tmp_path / "clock.yaml"
    path.write_text(yaml.safe_dump({
        "scenario_id": "clock", "resource_source": "image", "attacker": {"enabled": False},
        "nodes": {"clock": {"image": "example.invalid/clock:1"}},
        "benchmark_actions": [{"type": "wait"}],
        "validation": {"required_events": [{"type": "finished", "success": True}]},
    }), encoding="utf-8")
    return path


@pytest.mark.parametrize("cls,runner", [
    (AgenticBenchmark, run_agentic_episode), (OpenToolBenchmark, run_open_tool_episode),
    (RLBenchmark, run_rl_episode),
])
def test_only_decision_loop_is_timed(clock_task, cls, runner, monkeypatch):
    bench = cls(clock_task, dry_run=True, max_steps=1, output_root=clock_task.parent)
    now = 0

    def advance(seconds):
        nonlocal now
        now += seconds

    def timed(fn, seconds):
        def call(*args, **kwargs):
            advance(seconds)
            return fn(*args, **kwargs)
        return call

    def decide(*args):
        advance(3)
        if cls is RLBenchmark:
            return bench.env.codec.indices_from_template({"type": "wait"})
        if cls is OpenToolBenchmark:
            return {"type": "submit", "evidence": "pending"}
        return {"action_id": 0}

    monkeypatch.setattr("time.monotonic", lambda: now)
    for name, delay in [("reset", 7), ("step", 2), ("close", 13)]:
        monkeypatch.setattr(bench, name, timed(getattr(bench, name), delay))
    policy = Mock(side_effect=decide)
    policy.act.side_effect = decide
    policy.reset.side_effect = lambda metadata: advance(11)
    policy.close.side_effect = lambda: advance(17)
    trace = runner(bench, policy, seed=3)
    assert now >= 25
    assert trace.metrics.wall_clock_seconds == 5
    if cls is OpenToolBenchmark:
        assert trace.tool_stats["wall_clock_seconds"] == 0
    output = StringIO()
    BenchmarkProgress(stream=output).episode_done(trace)
    assert "elapsed=5.0s" in output.getvalue()


def test_open_tool_counts_each_record_of_the_step(clock_task, monkeypatch):
    bench = OpenToolBenchmark(clock_task, dry_run=True, max_steps=2, output_root=clock_task.parent)
    followup = {"type": "note", "target": "clock", "success": True, "message": "noted"}
    monkeypatch.setattr("pivotbench.envs.enterprise.env.defense_followup_events",
                        Mock(side_effect=[[followup], []]))
    policy = Mock()
    policy.act.return_value = {"type": "env_action", "action_id": 0}
    progress = Mock(spec=BenchmarkProgress)
    trace = run_open_tool_episode(bench, policy, seed=3, progress=progress)
    assert len(trace.events) == 3
    assert [call.kwargs["new_events"] for call in progress.step_update.call_args_list] == [2, 1]
    assert trace.metrics.event_completion_rate == 0


@pytest.mark.parametrize("scenario_override", [False, True])
def test_rl_suite_validates_seed_lists_without_restricting_replay(clock_task, scenario_override):
    data = {"suite_id": "clock", "seeds": [0], "scenarios": [{"path": str(clock_task)}]}
    source = data["scenarios"][0] if scenario_override else data
    source["seeds"] = [-1]
    with pytest.raises(ConfigError, match="RL seed must be a non-negative integer"):
        BenchmarkSuite.from_dict(dict(data, interface="rl"))
    assert BenchmarkSuite.from_dict(dict(data, interface="replay")).iter_runs()[0][1] == -1
    source["seeds"] = [0]
    assert BenchmarkSuite.from_dict(dict(data, interface="rl")).iter_runs()[0][1] == 0


def test_rl_runner_rejects_negative_seed_before_reset(clock_task, monkeypatch):
    bench = RLBenchmark(clock_task, dry_run=True, max_steps=1, output_root=clock_task.parent)
    monkeypatch.setattr(bench, "reset", Mock())
    with pytest.raises(ConfigError, match="RL seed must be a non-negative integer"):
        run_rl_episode(bench, Mock(), seed=-1)
    bench.reset.assert_not_called()


def test_rl_reset_checks_configured_seed_and_accepts_zero(clock_task):
    bench = RLBenchmark(clock_task, seed=-1, dry_run=True, max_steps=1, output_root=clock_task.parent)
    try:
        with pytest.raises(ConfigError, match="RL seed must be a non-negative integer"):
            bench.reset()
        bench.reset(seed=0)
    finally:
        bench.close()


@pytest.mark.parametrize("cls,runner", [(AgenticBenchmark, run_agentic_episode), (OpenToolBenchmark, run_open_tool_episode)])
@pytest.mark.parametrize("decision,exception", [
    (Action("wait"), TypeError),
    ([{"action_id": 0}], TypeError),
    ({"action_id": float("nan")}, ValueError),
])
def test_policy_must_return_a_json_dictionary_before_execution(clock_task, monkeypatch, cls, runner, decision, exception):
    bench = cls(clock_task, dry_run=True, max_steps=1, output_root=clock_task.parent)
    monkeypatch.setattr(bench, "step", Mock())
    monkeypatch.setattr(bench, "close", Mock(wraps=bench.close))
    policy = Mock()
    policy.act.return_value = decision
    with pytest.raises(exception, match=r"policy\.act"):
        runner(bench, policy, seed=0)
    bench.step.assert_not_called()
    policy.close.assert_called_once()
    bench.close.assert_called_once()


def test_manual_agentic_step_still_accepts_an_action(clock_task):
    bench = AgenticBenchmark(clock_task, dry_run=True, max_steps=1, output_root=clock_task.parent)
    try:
        bench.reset(seed=0)
        bench.step(Action("wait"))
        assert bench.env.current_step == 1
    finally:
        bench.close()
