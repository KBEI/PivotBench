"""Exercise policy input boundaries using only synthetic observations and in-memory pipes.

仅用合成观测和内存管道检查策略可见的信息范围。
"""

from io import StringIO
import json
from types import SimpleNamespace

import numpy as np
import pytest

from pivotbench.core.types import Observation
from pivotbench.eval.policy import JsonlCommandPolicy, PythonCallbackPolicy
from pivotbench.eval.renderer import render_text_observation
from pivotbench.eval.visibility import policy_info, policy_metadata, policy_observation


PRIVATE = "grader-only-marker"


def _context():
    return {
        "scenario_id": "parcel", "interface": "closed_action", "seed": 7,
        "preflight_chain": [PRIVATE], "action_generation": {"plan": PRIVATE},
        "reference_paths": [PRIVATE], "metadata": {"path_profile": PRIVATE},
        "benchmark_actions": [
            {"type": "wait", "success": True, "message": PRIVATE},
            {"type": "http_request", "parameters": {
                "target": "counter", "method": "PUT", "path": "/order",
                "body": {"state": "packed"}, "event_target": PRIVATE, "success": False,
            }},
        ],
    }


def _observation():
    event = {
        "type": "wait", "step": 1, "success": True, "result": {"debug": PRIVATE},
        "credited_event_id": PRIVATE, "path_credits": {PRIVATE: 1},
    }
    return Observation("Parcel ready", np.array([1]), step=1, info={
        "recent_events": [event], "action_attempt_summary": [event], "event_history": [event],
        "event": event, "reward": 1.0, "known_services": {"counter": ["orders"]},
        "preflight_chain": [PRIVATE], "validation": {"rules": PRIVATE},
        "path_credits": {PRIVATE: 1}, "expected_oracle_steps": 17,
        "required_progress_index": 1, "required_event_count": 5, "graded": PRIVATE,
    })


def test_projection_preserves_catalog_order_and_detaches_mutable_values():
    metadata, observation = _context(), _observation()
    context = policy_metadata(metadata)
    visible = policy_observation(observation)
    assert policy_metadata(context) == context
    assert policy_info(visible.info) == visible.info
    assert PRIVATE not in repr((context, visible))
    assert context["benchmark_actions"][0] == {"type": "wait"}
    assert context["benchmark_actions"][1]["body"] == {"state": "packed"}
    assert visible.info["event"] == {"type": "wait", "step": 1, "success": True}
    assert "required_event_count" not in visible.info
    context["benchmark_actions"][1]["body"].clear()
    visible.info["event"]["success"] = False
    visible.info["known_services"]["counter"].clear()
    visible.observation_vector[:] = 0
    assert metadata["benchmark_actions"][1]["parameters"]["body"] == {"state": "packed"}
    assert observation.info["event"]["success"] is True
    assert observation.info["known_services"]["counter"] == ["orders"]
    assert observation.observation_vector[0] == 1


def test_adapters_filter_standalone_reset_and_observation(monkeypatch):
    metadata, observation = _context(), _observation()
    received = []
    callback = PythonCallbackPolicy(lambda obs, ctx: received.extend([obs.info, ctx]), on_reset=received.append)
    callback.reset(metadata)
    callback.act(observation)
    assert received == [policy_metadata(metadata), policy_info(observation.info), policy_metadata(metadata)]

    process = SimpleNamespace(stdin=StringIO(), stdout=StringIO('{"action_id": 0}\n'))
    monkeypatch.setattr("pivotbench.eval.policy.subprocess.Popen", lambda *args, **kwargs: process)
    external = JsonlCommandPolicy(["in-memory"])
    external.reset(metadata)
    assert external.act(observation) == {"action_id": 0}
    wire = process.stdin.getvalue()
    reset, step = [json.loads(line) for line in wire.splitlines()]
    assert reset["metadata"] == received[0]
    assert step["observation"]["info"] == received[1]
    assert step["observation"]["raw_text"] == "Parcel ready"
    assert "Available actions" in step["observation"]["text"]
    assert PRIVATE not in wire
    assert "required_progress_index" not in wire
    assert "Action Selection Guidance" not in wire


def test_open_tool_schema_is_public_without_catalog_or_recommendations():
    metadata = {
        **_context(), "interface": "open_tool", "allow_env_action": False,
        "visible_entrypoints": [{"host": "counter", "ports": [80], "private": PRIVATE}],
        "open_tool_schema": [
            {"type": "submit", "fields": {"evidence": "string"}, "validation": PRIVATE},
            {"type": "env_action", "fields": {"action_id": "integer"}},
        ],
    }
    public = policy_metadata(metadata)
    text = render_text_observation(_observation(), metadata=metadata,
                                   benchmark_actions=metadata["benchmark_actions"])
    assert public["open_tool_schema"] == [{"type": "submit", "fields": {"evidence": "string"}}]
    assert "benchmark_actions" not in public
    assert PRIVATE not in repr((public, text))
    assert "counter" in text and "Available tools" in text
    assert "Available actions" not in text
    assert "Validation Priors" not in text
    assert "recommended_" not in text
    symbolic = policy_metadata({**metadata, "allow_env_action": True})
    assert symbolic["benchmark_actions"][0] == {"type": "wait"}
    assert PRIVATE not in repr(symbolic)


def test_entrypoints_must_be_observable_before_they_can_be_shared():
    from pivotbench.eval.runners.open_tool import _visible_entrypoints

    scenario = SimpleNamespace(
        exposure={"counter": {"port": 80}, "internal": {"port": 8090}},
        nodes={"counter": {"hostname": "desk"}, "internal": {"hostname": PRIVATE}},
    )
    benchmark = SimpleNamespace(env=SimpleNamespace(discovered_hosts=set(), scenario=scenario))
    assert _visible_entrypoints(benchmark) == []
    benchmark.env.discovered_hosts.add("counter")
    assert _visible_entrypoints(benchmark) == [
        {"node_id": "counter", "host": "desk", "aliases": ["counter", "desk"], "ports": [80]}
    ]


def test_native_runner_filters_unwrapped_policy_at_both_boundaries():
    from pivotbench.eval.runners.closed_action import run_agentic_episode

    class StopAfterObservation(Exception):
        pass

    received = []

    def act(observation):
        received.append(observation)
        raise StopAfterObservation

    context = _context()
    benchmark = SimpleNamespace(
        env=SimpleNamespace(
            scenario=SimpleNamespace(token_budget=None, preflight={"chain": context["preflight_chain"]}),
            discovered_hosts=set(), config=context, max_steps=2,
        ),
        scenario_id="parcel", benchmark_actions=context["benchmark_actions"],
        reset=lambda seed: _observation(), close=lambda: None,
    )
    policy = SimpleNamespace(reset=received.append, act=act, close=lambda: None)
    with pytest.raises(StopAfterObservation):
        run_agentic_episode(benchmark, policy, seed=7)
    assert received[0] == policy_metadata({**context, "max_steps": 2})
    assert received[1].info == policy_info(_observation().info)
    assert PRIVATE not in repr(received)


def test_rl_runner_passes_only_public_feedback_and_keeps_grader_state():
    from pivotbench.eval.runners.rl import select_rl_action

    observed = _observation()

    def act(vector, info):
        assert PRIVATE not in repr(info)
        assert "required_event_count" not in info
        assert info["reward"] == 1.0
        vector[:] = 0
        info["event"]["success"] = False
        return 0

    assert select_rl_action(act, observed.observation_vector, observed.info) == 0
    assert observed.observation_vector[0] == 1
    assert observed.info["event"]["success"] is True
