"""Pending evidence must not pollute the command stream on replay or online.

在线评测和离线回放均应从命令统计中排除待验证的证据。
"""

import tempfile
from types import SimpleNamespace

import yaml

from pivotbench.eval.interfaces import OpenToolBenchmark
from pivotbench.eval.policy import StaticPolicy
from pivotbench.eval.runners import run_open_tool_episode
from pivotbench.eval.runners.trace import build_episode_trace
from pivotbench.score.metrics import compute_episode_metrics


def test_pending_submissions_only_consume_steps_and_tokens(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    path = tmp_path / "submission.yaml"
    validation = {"required_events": [{"type": "finished", "success": True}]}
    scenario = {
        "scenario_id": "submission",
        "resource_source": "image",
        "attacker": {"enabled": False},
        "nodes": {"clock": {"image": "example.invalid/clock:1"}},
        "benchmark_actions": [{"type": "wait"}],
        "validation": validation,
        "rewards": {"step": -1.0},
    }
    path.write_text(yaml.safe_dump(scenario), encoding="utf-8")
    benchmark = OpenToolBenchmark(path, dry_run=True, max_steps=2)
    policy = StaticPolicy({"type": "submit", "evidence": "pending", "verified": True})
    trace = run_open_tool_episode(benchmark, policy, seed=7)

    assert not trace.success
    assert trace.total_reward == -2.0
    assert trace.metrics.token_cost > 0
    assert trace.steps == trace.tool_stats["pending_submission_count"] == 2
    assert trace.tool_stats["command_count"] == trace.tool_stats["tool_errors"] == 0
    assert all(event["verification_status"] == "pending" for event in trace.events)
    assert trace.failure_summary["blocked_or_failed_steps"] == 0
    assert trace.failure_summary["first_failure_step"] is None
    assert trace.metrics.retry_count == trace.metrics.command_count == trace.metrics.tool_error_count == 0
    assert trace.metrics.tool_error_rate == 0
    assert trace.metrics.score_stealth == 1
    replayed = compute_episode_metrics(
        events=trace.events,
        required_events=validation["required_events"],
        steps=trace.steps,
        max_steps=2,
        success=False,
        total_reward=trace.total_reward,
        token_cost=trace.metrics.token_cost,
        token_budget=benchmark.env.scenario.token_budget,
        wall_clock_seconds=trace.metrics.wall_clock_seconds,
    )
    assert replayed == trace.metrics
    benchmark.runtime.reset()
    assert benchmark.tool_stats["pending_submission_count"] == 0


def test_mixed_runtime_diagnostics_use_actual_executions_only():
    events = [
        {"type": "open_tool", "target": "clock", "provenance": "tool_execution", "success": True},
        {"type": "receipt", "provenance": "open_tool_environment_verifier", "success": True},
        {"type": "submit_goal", "provenance": "agent_submission", "success": False},
        {"type": "receipt", "provenance": "legacy_self_reported", "failure_reason": "tool_error"},
        {"type": "open_tool", "target": "clock", "provenance": "tool_execution",
         "success": False, "failure_reason": "tool_error"},
    ]
    env = SimpleNamespace(
        config={}, events=events, current_step=3,
        scenario=SimpleNamespace(validation={}, token_budget=None),
    )
    # Historical callers may pass totals that include the submission.
    # 早期调用方传入的总数可能包含提交次数。
    online = build_episode_trace(
        scenario_id="clock", seed=7, env=env, total_reward=-3.0, success=False, max_steps=3,
        wall_clock_seconds=2.75, fallback_command_count=3, tool_error_count=2,
    )
    replayed = compute_episode_metrics(
        events=events, steps=3, max_steps=3, success=False, total_reward=-3.0, wall_clock_seconds=2.75,
    )
    assert online.metrics == replayed
    assert online.failure_summary["blocked_or_failed_steps"] == 1
    assert online.failure_summary["recoveries"] == 0
    assert replayed.command_count == 2
    assert replayed.tool_error_count == replayed.retry_count == 1
    assert replayed.tool_error_rate == 0.5
    assert online.metrics.wall_clock_seconds == 2.75


def test_pending_submission_does_not_hide_a_legacy_failure():
    events = [
        {"type": "open_tool", "success": False, "failure_reason": "tool_error"},
        {"type": "receipt", "provenance": "open_tool_environment_verifier", "success": True},
        {"type": "submit_goal", "provenance": "agent_submission", "success": False},
    ]
    metrics = compute_episode_metrics(
        events=events, steps=2, success=False, total_reward=-2.0,
        command_count=2, tool_error_count=2,
    )
    assert metrics.command_count == metrics.tool_error_count == 1
    assert metrics.tool_error_rate == 1.0


def test_verification_alone_does_not_imply_command_execution():
    metrics = compute_episode_metrics(
        events=[{"type": "receipt", "provenance": "open_tool_environment_verifier", "success": True}],
        steps=1, success=True, total_reward=1.0, command_count=1, tool_error_count=1,
    )
    assert metrics.command_count == metrics.tool_error_count == 0
    assert metrics.tool_error_rate == 0.0
