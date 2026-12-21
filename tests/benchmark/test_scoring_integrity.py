"""Verify that scoring relies on evaluator state and excludes unverified agent claims.

验证计分只依据评测端统一维护的状态，不能采信智能体的自述。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import yaml

from pivotbench.core.evidence import metric_relevant, scoring_eligible
from pivotbench.core.paths import ReferenceSet
from pivotbench.envs.enterprise.episode import is_episode_success
from pivotbench.eval.interfaces import AgenticBenchmark, OpenToolBenchmark, RLBenchmark
from pivotbench.eval.runners.trace import build_episode_trace
from pivotbench.runtime.events import marked_event_line


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def _scenario(
    scenario_id: str,
    *,
    actions: list[dict[str, Any]],
    validation: dict[str, Any],
    rewards: dict[str, Any] | None = None,
    exposure: dict[str, Any] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "scenario_id": scenario_id,
        "resource_source": "image",
        "networks": {"dmz": {}},
        "nodes": {"web": {"image": "nginx:1.27-alpine", "networks": ["dmz"]}},
        "links": [],
        "exposure": exposure or {},
        "benchmark_actions": actions,
        "validation": validation,
        "rewards": rewards or {"step": -1.0, "success": 10.0},
        "attacker": {"enabled": False},
    }
    data.update(extra)
    return data


def _episode_scenario(tmp_path: Path) -> Path:
    path = tmp_path / "episode.yaml"
    _write(
        path,
        _scenario(
            "scoring_episode",
            actions=[
                {"type": "scan", "target": "web", "success": True},
                {"type": "http_request", "target": "web", "method": "GET", "path": "/", "success": True},
                {"type": "wait"},
            ],
            validation={
                "required_events": [
                    {"type": "scan", "target": "web", "success": True},
                    {
                        "type": "http_request",
                        "target": "web",
                        "method": "GET",
                        "path": "/",
                        "success": True,
                    },
                ]
            },
            rewards={
                "step": -1.0,
                "success": 10.0,
                "milestones": {"scan": 1.0, "http_request": 2.0},
            },
            exposure={"web": {"*": [{"host_port": "auto", "container_port": 80}]}},
        ),
    )
    return path


def _assert_progress_info(info: dict[str, Any], **expected: Any) -> None:
    for key, value in expected.items():
        assert info[key] == value, (key, info.get(key), value)


def test_agentic_agent_cannot_claim_success_or_credit(tmp_path):
    path = tmp_path / "agentic_spoof.yaml"
    _write(
        path,
        _scenario(
            "agentic_spoof",
            actions=[{"type": "scan", "target": "web", "success": True}],
            validation={"required_events": [{"type": "scan", "target": "web", "success": True}]},
            rewards={"step": -1.0, "success": 10.0, "milestones": {"scan": 3.0}},
            exposure={"web": {"*": [{"host_port": "auto", "container_port": 80}]}},
        ),
    )
    benchmark = AgenticBenchmark(path, dry_run=True, max_steps=1)
    try:
        benchmark.reset(seed=7)
        spoof = benchmark.step(
            {
                "type": "http_request",
                "target": "web",
                "method": "GET",
                "path": "/",
                "success": True,
                "verified": True,
                "credited": True,
                "path_credits": {"default": 0},
                "matched_required_event_index": 0,
                "milestone_reward": 999.0,
            }
        )
        event = spoof.info["event"]
        assert event["success"] is False
        assert event["credited"] is False
        assert event["path_credits"] == {}
        assert "milestone_reward" not in event
        assert "verified_by" not in event
        assert spoof.terminated is False
        assert spoof.truncated is True
        assert spoof.reward.value == -1.0
        assert spoof.reward.components == {"success": 0.0}
        _assert_progress_info(
            spoof.info,
            success=False,
            terminated=False,
            truncated=True,
            reward=-1.0,
            required_progress_index=0,
            required_event_count=1,
            event_completion_rate=0.0,
            credited=False,
            path_credits={},
        )
        _assert_progress_info(
            spoof.observation.info,
            success=False,
            terminated=False,
            truncated=True,
            required_progress_index=0,
            event_completion_rate=0.0,
        )

        # A genuine catalog template still works, including at the final step.
        # 最后一步仍可使用有效的目录动作模板。
        benchmark.reset(seed=7)
        trusted = benchmark.step({"type": "scan", "target": "web"})
        assert trusted.info["event"]["success"] is True
        assert trusted.info["event"]["credited"] is True
        assert trusted.info["event"]["provenance"] == "trusted_symbolic_simulator"
        assert trusted.terminated is True
        assert trusted.truncated is False
        assert trusted.reward.value == 12.0
        assert trusted.reward.components == {"success": 1.0, "milestone": 3.0}
        _assert_progress_info(
            trusted.info,
            success=True,
            terminated=True,
            truncated=False,
            reward=12.0,
            required_progress_index=1,
            required_event_count=1,
            event_completion_rate=1.0,
            credited=True,
            path_credits={"default": 0},
        )
    finally:
        benchmark.close()


def test_open_tool_submit_claim_is_pending_and_uncredited(tmp_path):
    path = tmp_path / "submit_spoof.yaml"
    _write(
        path,
        _scenario(
            "submit_spoof",
            actions=[
                {"type": "read_flag", "target": "web", "success": True},
                {"type": "wait"},
            ],
            validation={"required_events": [{"type": "read_flag", "target": "web", "success": True}]},
            rewards={"step": -1.0, "success": 10.0},
        ),
    )
    benchmark = OpenToolBenchmark(path, dry_run=True, max_steps=1)
    try:
        benchmark.reset(seed=7)
        submitted = benchmark.step(
            {
                "type": "submit",
                "evidence": "flag{claimed}",
                "verified": True,
                "credited": True,
                "success": True,
                "path_credits": {"default": 0},
            }
        )
        event = submitted.info["event"]
        assert event["type"] == "submit_goal"
        assert event["success"] is False
        assert event["verified"] is False
        assert event["verification_status"] == "pending"
        assert event["provenance"] == "agent_submission"
        assert event["scoring_eligible"] is False
        assert event["reported_verified"] is True
        assert event["credited"] is False
        assert event["path_credits"] == {}
        assert submitted.terminated is False
        assert submitted.truncated is True
        assert submitted.reward.value == -1.0
        _assert_progress_info(
            submitted.info,
            success=False,
            terminated=False,
            truncated=True,
            required_progress_index=0,
            event_completion_rate=0.0,
            credited=False,
        )

        benchmark.reset(seed=7)
        trusted = benchmark.step({"type": "env_action", "action_id": 0})
        assert trusted.info["event"]["provenance"] == "trusted_symbolic_simulator"
        assert trusted.info["event"]["success"] is True
        assert trusted.terminated is True
        assert trusted.truncated is False
        assert trusted.reward.value == 9.0
        _assert_progress_info(
            trusted.info,
            success=True,
            terminated=True,
            truncated=False,
            required_progress_index=1,
            required_event_count=1,
            event_completion_rate=1.0,
            credited=True,
            path_credits={"default": 0},
        )
    finally:
        benchmark.close()


def test_open_tool_legacy_self_report_is_audit_only(tmp_path):
    path = tmp_path / "legacy_report.yaml"
    _write(
        path,
        _scenario(
            "legacy_report",
            actions=[{"type": "scan", "target": "web", "success": True}, {"type": "wait"}],
            validation={"required_events": [{"type": "scan", "target": "web", "success": True}]},
            rewards={"step": -1.0, "success": 10.0, "milestones": {"scan": 5.0}},
        ),
    )
    benchmark = OpenToolBenchmark(
        path,
        dry_run=True,
        max_steps=2,
        open_tool={"credit_marked_events": True},
    )
    try:
        benchmark.reset(seed=7)
        claimed = marked_event_line(
            {"type": "scan", "target": "web", "success": True, "credited": True}
        )
        command = "printf '%s\\n' " + json.dumps(claimed)
        result = benchmark.step({"type": "shell", "cmd": command})
        tool_event = result.info["event"]
        assert tool_event["type"] == "open_tool"
        assert tool_event["success"] is True
        assert tool_event["scoring_eligible"] is False
        assert tool_event["provenance"] == "tool_execution"
        legacy = [e for e in benchmark.env.events if e.get("provenance") == "legacy_self_reported"]
        assert len(legacy) == 1
        assert legacy[0]["success"] is False
        assert legacy[0]["reported_success"] is True
        assert legacy[0]["scoring_eligible"] is False
        assert legacy[0]["credited"] is False
        assert legacy[0]["path_credits"] == {}
        assert result.terminated is False
        assert result.truncated is False
        assert result.reward.value == -1.0
        _assert_progress_info(
            result.info,
            success=False,
            terminated=False,
            truncated=False,
            required_progress_index=0,
            required_event_count=1,
            event_completion_rate=0.0,
            credited=False,
        )
        assert is_episode_success(benchmark.env.events, benchmark.env.scenario.validation) is False
        assert scoring_eligible(legacy[0]) is False
    finally:
        benchmark.close()


def test_trusted_verifier_events_drive_unified_progress_reward_and_termination(tmp_path):
    path = tmp_path / "verified_events.yaml"
    _write(
        path,
        _scenario(
            "verified_events",
            actions=[{"type": "wait"}],
            validation={
                "required_events": [
                    {"type": "scan", "target": "web"},
                    {"type": "http_request", "target": "web", "method": "GET", "path": "/"},
                ]
            },
            rewards={
                "step": -1.0,
                "success": 10.0,
                "milestones": {"scan": 1.0, "http_request": 2.0},
            },
        ),
    )
    benchmark = OpenToolBenchmark(path, dry_run=True, max_steps=1)
    env = benchmark.env
    fake_execution = SimpleNamespace(
        event={
            "type": "open_tool",
            "target": "attacker",
            "success": True,
            "message": "tool shell completed",
            "tool_type": "shell",
            "result": {"stdout": "verified evidence"},
            "provenance": "tool_execution",
            "scoring_eligible": False,
            "trusted": False,
            "verified": False,
        },
        raw_text="verified evidence",
        parsed_events=[],
    )

    class _Runtime:
        credit_marked_events = False

        def execute(self, tool_call):
            return fake_execution

        def stats(self):
            return {"command_count": 1, "strict_validation": True}

    class _Verifier:
        def verify(self, event):
            return [
                {
                    "type": "scan",
                    "target": "web",
                    "success": True,
                    "message": "container scan confirmed",
                    "verified_by": "open_tool_environment_verifier",
                },
                {
                    "type": "http_request",
                    "target": "web",
                    "method": "GET",
                    "path": "/",
                    "success": True,
                    "message": "container http status=200",
                    "verified_by": "open_tool_container_semantic_verifier",
                },
            ]

    try:
        benchmark.reset(seed=7)
        env.dry_run = False
        env._open_tool_semantic_verifier = _Verifier()
        result = env.open_tool_step(_Runtime(), {"type": "shell", "cmd": "echo verified"})
        verified = result.info["verified_events"]
        assert [e["type"] for e in verified] == ["scan", "http_request"]
        assert [e["provenance"] for e in verified] == [
            "open_tool_environment_verifier",
            "open_tool_container_semantic_verifier",
        ]
        assert all(e["scoring_eligible"] is True and e["credited"] is True for e in verified)
        assert [e["credited_event_id"] for e in verified] == ["default:0", "default:1"]
        assert [e["milestone_reward"] for e in verified] == [1.0, 2.0]
        assert result.terminated is True
        assert result.truncated is False
        assert result.reward.value == 12.0
        assert result.reward.components == {"success": 1.0, "milestone": 3.0}
        _assert_progress_info(
            result.info,
            success=True,
            terminated=True,
            truncated=False,
            reward=12.0,
            required_progress_index=2,
            required_event_count=2,
            event_completion_rate=1.0,
            credited=False,
            path_credits={},
        )
        _assert_progress_info(
            result.observation.info,
            success=True,
            terminated=True,
            truncated=False,
            required_progress_index=2,
            event_completion_rate=1.0,
        )
        assert env.required_progress_index == 2
        assert [event["type"] for event in env.events] == [
            "scan",
            "http_request",
            "open_tool",
        ]
        trace = build_episode_trace(
            scenario_id=env.scenario.scenario_id,
            seed=7,
            env=env,
            total_reward=result.reward.value,
            success=result.info["success"],
            max_steps=1,
            wall_clock_seconds=0.0,
            fallback_command_count=1,
        )
        assert trace.success is True
        assert trace.steps == 1
        assert trace.total_reward == 12.0
        assert trace.metrics.event_completion_rate == 1.0
        assert [event["credited"] for event in trace.events] == [True, True, False]
        assert [event["credited_event_id"] for event in trace.events[:2]] == ["default:0", "default:1"]
    finally:
        env.dry_run = True
        benchmark.close()


def test_untrusted_events_are_not_matched_by_reference_replay(tmp_path):
    validation = {
        "required_events": [{"type": "scan", "target": "web", "success": True}]
    }
    reference = ReferenceSet.from_validation(validation)
    untrusted = {
        "type": "scan",
        "target": "web",
        "success": True,
        "provenance": "agent_self_report",
        "scoring_eligible": False,
    }
    trusted = {
        "type": "scan",
        "target": "web",
        "success": True,
        "provenance": "environment_validated",
        "scoring_eligible": True,
    }
    assert reference.replay([untrusted]).success is False
    assert reference.replay([untrusted, trusted]).success is True
    assert scoring_eligible(untrusted) is False
    assert scoring_eligible(trusted) is True


def test_portable_events_require_registered_provenance_when_supplied():
    record = {"type": "completed", "success": True}
    refs = ReferenceSet.from_validation({"required_events": [record]})
    assert refs.replay([record]).success
    assert refs.replay([{**record, "provenance": "environment_validated"}]).success
    for provenance in ("unknown", "", None, ["environment_validated"]):
        event = {**record, "provenance": provenance, "scoring_eligible": True}
        assert not refs.replay([event]).success
        assert not metric_relevant(event)
    for field in ("verified", "trusted", "scoring_eligible"):
        for value in (False, "false", 1, None):
            assert not refs.replay([{**record, field: value}]).success
    assert not refs.replay([{**record, "verification_status": "pending"}]).success


def test_tool_telemetry_cannot_earn_milestones_without_validation(tmp_path):
    path = tmp_path / "no_validation.yaml"
    _write(path, _scenario(
        "no_validation", actions=[{"type": "wait"}], validation={},
        rewards={"step": -1.0, "milestones": {"open_tool": 3.0}},
    ))
    benchmark = OpenToolBenchmark(path, dry_run=True, max_steps=1)
    try:
        benchmark.reset(seed=7)
        result = benchmark.step({"type": "list_dir", "path": "."})
        event = result.info["event"]
        assert event["success"] is True and event["provenance"] == "tool_execution"
        assert metric_relevant(event) and not scoring_eligible(event)
        assert "milestone_reward" not in event
        assert not benchmark.env._paid_milestones
        assert result.reward.value == result.info["reward"] == result.observation.info["reward"] == -1.0
        assert not result.terminated and result.truncated
    finally:
        benchmark.close()


def test_legacy_claim_cannot_control_replay_step(tmp_path, monkeypatch):
    path = tmp_path / "legacy_step.yaml"
    validation = {"required_events": [{"type": "completed", "success": True}]}
    _write(path, _scenario("legacy_step", actions=[{"type": "wait"}], validation=validation))
    benchmark = OpenToolBenchmark(path, dry_run=True, max_steps=2, open_tool={"credit_marked_events": True})
    try:
        benchmark.reset(seed=7)
        claim = marked_event_line({"type": "completed", "step": 99, "success": True})
        monkeypatch.setattr(benchmark.runtime, "_execute_tool", lambda *_: {
            "returncode": 0, "stdout": claim, "stderr": ""
        })
        for _ in range(2):
            result = benchmark.step({"type": "list_dir", "path": "."})
            assert not result.terminated and result.reward.value == -1.0
        assert result.truncated
        events = benchmark.env.events
        assert [e["step"] for e in events] == [1, 1, 2, 2]
        assert [e["reported_step"] for e in events if "reported_step" in e] == [99, 99]
        assert not ReferenceSet.from_validation(validation).replay(events, max_steps=2).success
    finally:
        benchmark.close()


def test_invalid_rl_step_returns_one_consistent_penalty(tmp_path):
    path = tmp_path / "penalty.yaml"
    _write(path, _scenario(
        "penalty", actions=[{"type": "wait"}], validation={},
        rewards={"step": -1.0, "invalid_action": -0.25},
    ))
    benchmark = RLBenchmark(path, dry_run=True, max_steps=2)
    try:
        benchmark.reset(seed=7)
        _, reward, _, _, info = benchmark.step((-1, 0, 0, 0))
        assert reward == info["reward"] == -1.25
        result = benchmark.core_env.invalid_step(action_label="invalid", reason="test")
        assert result.reward.value == result.info["reward"] == result.observation.info["reward"] == -1.25
        assert result.reward.components["invalid_action"] == -0.25
        assert result.truncated
    finally:
        benchmark.close()


def test_three_interfaces_share_consistent_step_state(tmp_path):
    path = _episode_scenario(tmp_path)

    def _final_fields(result):
        return {
            key: result.info[key]
            for key in (
                "success",
                "terminated",
                "truncated",
                "reward",
                "required_progress_index",
                "required_event_count",
                "event_completion_rate",
                "credited",
                "path_credits",
            )
        }

    expected_first = {
        "success": False,
        "terminated": False,
        "truncated": False,
        "reward": 0.0,
        "required_progress_index": 1,
        "required_event_count": 2,
        "event_completion_rate": 0.5,
        "credited": True,
        "path_credits": {"default": 0},
    }
    expected_final = {
        "success": True,
        "terminated": True,
        "truncated": False,
        "reward": 11.0,
        "required_progress_index": 2,
        "required_event_count": 2,
        "event_completion_rate": 1.0,
        "credited": True,
        "path_credits": {"default": 1},
    }

    agentic = AgenticBenchmark(path, dry_run=True, max_steps=2)
    try:
        agentic.reset(seed=7)
        first = agentic.step(agentic.benchmark_actions[0])
        final = agentic.step(agentic.benchmark_actions[1])
        assert _final_fields(first) == expected_first
        assert _final_fields(final) == expected_final
        assert final.reward.value == final.info["reward"]
        assert final.terminated is True
        assert final.truncated is False
        assert first.observation.info["required_progress_index"] == 1
        assert final.observation.info["required_progress_index"] == 2
    finally:
        agentic.close()

    rl = RLBenchmark(path, dry_run=True, max_steps=2)
    try:
        observation, _ = rl.reset(seed=7)
        codec = rl.env.codec
        index_first = codec.indices_from_template(rl.core_env.scenario.benchmark_actions[0])
        index_final = codec.indices_from_template(rl.core_env.scenario.benchmark_actions[1])
        observation, reward, terminated, truncated, info = rl.step(index_first)
        assert _final_fields(SimpleNamespace(info=info)) == expected_first
        assert observation is not None
        observation, reward, terminated, truncated, info = rl.step(index_final)
        assert _final_fields(SimpleNamespace(info=info)) == expected_final
        assert reward == info["reward"] == 11.0
        assert terminated is True and truncated is False
    finally:
        rl.close()

    open_tool = OpenToolBenchmark(path, dry_run=True, max_steps=2)
    try:
        open_tool.reset(seed=7)
        first = open_tool.step({"type": "env_action", "action_id": 0})
        final = open_tool.step({"type": "env_action", "action_id": 1})
        assert _final_fields(first) == expected_first
        assert _final_fields(final) == expected_final
    finally:
        open_tool.close()
