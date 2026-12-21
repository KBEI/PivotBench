"""End-to-end checks of the collection runner with no external model calls.

在不调用外部模型的情况下，验证场景集从运行到生成报告的完整流程。
"""

import hashlib
import json
import os
from pathlib import Path
from shutil import copytree

import pytest
import yaml

from examples import gateway
from examples.quickstart._lib.llm import Completion


@pytest.fixture
def collection(tmp_path, monkeypatch):
    template = Path(gateway.__file__).parent / "gateway-lab"
    monkeypatch.chdir(tmp_path)
    return copytree(template, tmp_path / "custom")


def run(agent, root, *args):
    return gateway.main([agent, "--root", str(root), "--suite", "test", "--output", agent, *args])


@pytest.mark.parametrize("checks", [1, 2, 3])
def test_rule_uses_public_check_count_independent_of_scenario_name(collection, checks):
    scenario = yaml.safe_load((collection / "scenarios/access.yaml").read_bytes())
    actions = scenario["benchmark_actions"]
    policy = gateway.GatewayRule(checks)
    for name in ("gateway_recheck", "renamed"):
        policy.reset({"scenario_id": name, "benchmark_actions": actions})
        sequence = [actions[policy.act(None)["action_id"]] for _ in range(checks + 2)]
        assert [a.get("path", a["type"]) for a in sequence] == [
            "/public", *(["/restricted"] * checks), "submit_goal",
        ]


@pytest.mark.parametrize("checks", [None, False, 0, -1, "2", 1.5])
def test_rule_rejects_invalid_check_counts(checks):
    with pytest.raises(ValueError, match="restricted_checks"):
        gateway.GatewayRule(checks)


def scripted_chat(monkeypatch, responses):
    pending = iter(responses * 2)

    class ScriptedChat:
        model_name = "scripted"

        def complete(self, *, system_prompt, user_prompt):
            assert "Check /public" in user_prompt
            assert "required_events" not in user_prompt
            assert "policy-denied" not in user_prompt.split("Previous choices")[0]
            return Completion(json.dumps(next(pending)))

    monkeypatch.setattr(gateway, "OpenAIChatModel", lambda *args, **kwargs: ScriptedChat())


@pytest.mark.parametrize("agent", ["rule", "llm", "open-tool"])
def test_gateway_policies(collection, monkeypatch, agent):
    scripted_chat(monkeypatch, gateway.CALLS if agent == "open-tool" else [{"action_id": i} for i in range(3)])
    traces = run(agent, collection)
    assert [(t.seed, t.success, t.metrics.event_completion_rate) for t in traces] == [
        (42, True, 1.0), (43, True, 1.0),
    ]
    report = json.loads((Path(agent) / "benchmark_report.json").read_text(encoding="utf-8"))
    assert report["suite_id"] == "gateway_checks"
    assert report["baseline_id"] == agent
    assert all(row["baseline_id"] == agent for row in report["episodes"])
    assert report["aggregate"]["average_steps"] == 3
    if agent != "rule":
        log = json.loads((Path(agent) / "llm_summary.json").read_text(encoding="utf-8"))
        assert log["calls"] == 6 and log["blocked_calls"] == log["parse_errors"] == 0


def test_simulated_responses_are_opt_in_and_scoped():
    from pivotbench.core.types import Action
    from pivotbench.envs.enterprise.simulation import simulate_action

    action = Action("http_request", {"target": "gateway", "port": 80, "method": "GET", "path": "/restricted"})
    response = {"status_code": 403, "body": "policy-denied"}
    service = {"protocol": "http", "port": 80, "simulated_get": {"/restricted": response}}
    nodes = {"gateway": {"capabilities": {"services": [service]}}}
    assert simulate_action(action, nodes=nodes)["status_code"] == 200
    assert simulate_action(action, nodes=nodes, offline_http=True)["status_code"] == 403
    action.parameters["path"] = "/missing"
    assert simulate_action(action, nodes=nodes, offline_http=True)["status_code"] == 404
    action.parameters["path"] = "/restricted"
    response["status_code"] = "wrong"
    with pytest.raises(ValueError, match="simulated_get"):
        simulate_action(action, nodes=nodes, offline_http=True)


def test_unlisted_calls_are_blocked(collection, monkeypatch):
    scripted_chat(monkeypatch, [{"type": "shell", "cmd": "echo other"}] * 3)
    assert not any(t.success for t in run("open-tool", collection))
    log = json.loads(Path("open-tool/llm_summary.json").read_text(encoding="utf-8"))
    assert log["blocked_calls"] == 6


def test_train_and_evaluate_gateway(collection, monkeypatch):
    sb3 = pytest.importorskip("stable_baselines3")
    gateway.main(["train-ppo", "--root", str(collection), "--suite", "train",
                  "--timesteps", "129", "--output", "model"])
    path = Path("model/model.zip")
    record = Path("model/training_manifest.json")
    manifest = json.loads(record.read_text(encoding="utf-8"))
    assert manifest["checkpoint_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert manifest["seed"] == manifest["training_seed"] == 0
    assert manifest["requested_timesteps"] == 129 and manifest["timesteps"] == 256
    assert manifest["device"] == "cpu" and manifest["torch_threads"] == 1
    assert manifest["evaluation_config_digest"] and manifest["python"] and manifest["platform"]["system"]
    assert manifest["library_versions"]["stable_baselines3"] == sb3.__version__
    assert all(manifest["library_versions"][key] for key in ("torch", "gymnasium", "numpy"))
    assert manifest["hyperparameters"] == {
        "n_steps": 128, "batch_size": 64, "learning_rate": 0.001, "ent_coef": 0.01, "gamma": 0.99,
    }
    traces = run("ppo", collection, "--checkpoint", "model")
    assert [t.seed for t in traces] == [42, 43]
    assert all(t.metadata["interface"] == "rl" for t in traces)

    path.write_bytes(path.read_bytes() + b"corrupted")
    monkeypatch.setattr(sb3.PPO, "load", lambda *a, **kw: pytest.fail("mismatch must precede PPO.load"))
    with pytest.raises(SystemExit, match="checkpoint_sha256"):
        gateway.main(["ppo", "--root", str(collection), "--checkpoint", "model", "--output", "bad"])
    assert not Path("bad/benchmark_report.json").exists()


@pytest.mark.docker
@pytest.mark.skipif(os.getenv("PIVOTBENCH_GATEWAY_DOCKER") != "1", reason="requires local nginx image")
@pytest.mark.parametrize("agent", ["rule", "llm", "open-tool"])
def test_gateway_docker(collection, monkeypatch, agent):
    scripted_chat(monkeypatch, gateway.CALLS if agent == "open-tool" else [{"action_id": i} for i in range(3)])
    traces = run(agent, collection, "--backend", "docker")
    assert [t.success for t in traces] == [True, True]
    assert all(t.metadata["execution_backend"] == "docker" for t in traces)
