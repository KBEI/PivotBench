"""Check scoring overrides with synthetic letters across the offline CLIs.

用合成字母记录检查各离线命令行入口的计分覆盖和冻结回放。
"""

import json
from pathlib import Path

import pytest
import yaml

from pivotbench.cli.main import main as benchmark
from pivotbench.cli.replay import main as replay
from pivotbench.cli.stream import main as stream


@pytest.fixture
def letters(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    task = {"scenario_id": "letters", "validation": {
        "required_events": [{"type": label, "event_id": label} for label in "ABCD"],
    }}
    Path("letters.yaml").write_text(yaml.safe_dump(task), encoding="utf-8")
    key = {"scenario_id": "letters", "seed": 7}
    events = [{"type": label, "success": True, "verified": True} for label in "ACBD"]
    Path("episodes.jsonl").write_text(json.dumps({**key, "events": events}), encoding="utf-8")
    messages = [{**key, "kind": "event", "event": event} for event in events]
    messages.append({**key, "kind": "end"})
    Path("stream.jsonl").write_text("\n".join(map(json.dumps, messages)), encoding="utf-8")


def write_suite(allow):
    suite = {"suite_id": "demo", "interface": "replay", "scenarios": ["letters.yaml"],
             "seeds": [7], "max_steps": 4, "validation": {"event_order": "unordered", "allow_goal_only_success": allow}}
    Path("suite.yaml").write_text(yaml.safe_dump(suite), encoding="utf-8")


def episode(directory):
    report = json.loads((Path(directory) / "benchmark_report.json").read_bytes())
    [row] = report["episodes"]
    return row


@pytest.mark.parametrize("main,inputs", [
    (replay, ["--episodes", "episodes.jsonl"]),
    (benchmark, ["replay", "--episodes", "episodes.jsonl"]),
    (stream, ["--input", "stream.jsonl"]),
], ids=["replay", "benchmark-replay", "stream"])
@pytest.mark.parametrize("flags,order,allow,reason", [
    ([], "unordered", True, "path_completed"),
    (["--event-order", "ordered"], "ordered", True, "goal_only"),
    (["--no-allow-goal-only-success"], "unordered", False, "path_completed"),
    (["--event-order", "ordered", "--no-allow-goal-only-success"], "ordered", False, None),
])
def test_cli_effective_policy_and_log(letters, main, inputs, flags, order, allow, reason):
    write_suite(True)
    main([*inputs, "--suite", "suite.yaml", "--output-dir", "out", *flags])
    row = episode("out")
    assert row["event_order"] == order and row["allow_goal_only_success"] is allow
    assert row["success_reason"] == reason and row["success"] is (reason is not None)
    assert row["metrics"]["event_completion_rate"] == (1.0 if order == "unordered" else 0.5)
    assert [event["type"] for event in row["events"]] == list("ACBD")


def test_freeze_pins_effective_cli_policy(letters):
    write_suite(False)
    flags = ["--event-order", "ordered", "--allow-goal-only-success"]
    benchmark(["--freeze-instances", "--suite", "suite.yaml", "--output-dir", "frozen", *flags])
    [entry] = yaml.safe_load(Path("frozen/manifest.yaml").read_bytes())["instances"]
    assert entry["event_order"] == "ordered" and entry["allow_goal_only_success"] is True
    inputs = ["--episodes", "episodes.jsonl", "--suite"]
    replay([*inputs, "suite.yaml", "--output-dir", "direct", *flags])
    replay([*inputs, "frozen/suite.yaml", "--output-dir", "restored"])
    assert episode("direct") == episode("restored")
    assert episode("restored")["success_reason"] == "goal_only"
    for conflict in (["--event-order", "unordered"], ["--no-allow-goal-only-success"]):
        with pytest.raises(SystemExit) as error:
            replay([*inputs, "frozen/suite.yaml", "--output-dir", "conflict", *conflict])
        assert error.value.code == 2
        assert not Path("conflict/benchmark_report.json").exists()


@pytest.mark.parametrize("flags", [
    ["--event-order", "random"],
    ["--allow-goal-only-success", "--no-allow-goal-only-success"],
])
def test_invalid_cli_policy_exits_without_a_report(letters, flags):
    write_suite(True)
    with pytest.raises(SystemExit) as error:
        replay(["--episodes", "episodes.jsonl", "--suite", "suite.yaml", "--output-dir", "out", *flags])
    assert error.value.code == 2
    assert not Path("out/benchmark_report.json").exists()
