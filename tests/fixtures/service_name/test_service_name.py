"""Service-name fixture. Mock the model transport only, never the grader.

服务名测试只模拟模型通信，使用真实的计分逻辑。
"""

import json
import os
from pathlib import Path

import numpy as np
import pytest

from . import llm, ppo, run


TASK = Path(__file__).with_name("scenario.yaml")


def fake_model(monkeypatch, replies):
    requests = []
    answers = iter(replies)

    class LocalServer:
        status = 200

        def __init__(self, host, port, timeout):
            assert host == "127.0.0.1" and port == 1234 and timeout > 0

        def request(self, method, path, body, headers):
            assert (method, path) == ("POST", "/v1/chat/completions")
            request = json.loads(body)
            assert request["model"] == "fixture"
            requests.append(request["messages"][0]["content"])

        def getresponse(self):
            return self

        def read(self, limit):
            return json.dumps({"choices": [{"message": {"content": next(answers)}}]}).encode()

        def close(self):
            pass

    monkeypatch.setattr(llm, "HTTPConnection", LocalServer)
    return requests


def check_interfaces(tmp_path, monkeypatch, backend):
    checkpoint = tmp_path / "ppo.npz"
    ppo.train(TASK, 3, checkpoint)
    with np.load(checkpoint, allow_pickle=False) as saved:
        assert saved["logits"].shape == (3, 3)
        assert np.all(saved["logits"].std(axis=1) > 0)
    calls = fake_model(monkeypatch, [
        "2", "0", "1", "curl -i -sS http://portal:80/expected",
        "curl -i -sS http://portal:80/active", "submit config",
    ])
    digests = set()
    for mode, label in [("ppo", "rl"), ("actions", "closed_action"), ("cli", "open_tool")]:
        folder = run.evaluate(mode, tmp_path, backend=backend, model="fixture")
        assert (folder / "benchmark_report.md").is_file()
        report = json.loads((folder / "benchmark_report.json").read_bytes())
        assert report["execution_backend"] == backend
        [episode] = report["episodes"]
        assert episode["metadata"]["interface"] == label
        assert episode["scenario_id"] == "service_name" and episode["seed"] == 7
        assert episode["steps"] == 3 and episode["success"]
        assert report["aggregate"]["event_completion_rate"] == 1
        assert (folder / "episodes.jsonl").is_file()
        digests.add(episode["metadata"]["evaluation_config_digest"])
    assert len(digests) == 1
    assert len(calls) == 6
    assert '"history": []' in calls[0] and '"history": []' in calls[3]
    assert '"path": "/expected"' in calls[1]
    assert "pivotbench route service" in calls[4]
    assert all("required_events" not in c and "event_completion_rate" not in c for c in calls)


def test_interactive_service_name(tmp_path, monkeypatch):
    check_interfaces(tmp_path, monkeypatch, "symbolic")


@pytest.mark.docker
@pytest.mark.skipif(os.environ.get("PIVOTBENCH_RUN_DOCKER_TESTS") != "1", reason="Requires local nginx:1.27-alpine")
def test_docker_service_name(tmp_path, monkeypatch):
    check_interfaces(tmp_path, monkeypatch, "docker")


def test_wrong_order_is_scored_and_reports_are_preserved(tmp_path, monkeypatch):
    fake_model(monkeypatch, ["0", "2", "1"] * 2)
    folders = [run.evaluate("actions", tmp_path, backend="symbolic", model="fixture") for _ in range(2)]
    assert folders[0] != folders[1]
    for folder in folders:
        report = json.loads((folder / "benchmark_report.json").read_bytes())
        assert not report["episodes"][0]["success"]
        assert report["aggregate"]["event_completion_rate"] < 1


@pytest.mark.parametrize("mode,answer", [
    ("actions", "-1"), ("cli", "curl -i -sS http://portal:80/active && echo extra"),
])
def test_unknown_choice_cannot_reach_environment(tmp_path, monkeypatch, mode, answer):
    calls = fake_model(monkeypatch, [answer])
    cls = run.INTERFACES[mode][0]
    monkeypatch.setattr(cls, "step", lambda *args: pytest.fail("invalid choice executed"))
    with pytest.raises(ValueError, match="outside the menu"):
        run.evaluate(mode, tmp_path, backend="symbolic", model="fixture")
    assert len(calls) == 1
    assert not list(tmp_path.rglob("benchmark_report.json"))


def test_ppo_requires_a_matching_checkpoint(tmp_path):
    with pytest.raises(ValueError, match="Missing PPO checkpoint"):
        run.evaluate("ppo", tmp_path, backend="symbolic")
    np.savez(tmp_path / "ppo.npz", logits=np.zeros((3, 3)), actions=np.zeros((3, 4)))
    with pytest.raises(ValueError, match="Incompatible"):
        run.evaluate("ppo", tmp_path, backend="symbolic")
