"""Symbolic OpenTool must not execute arbitrary host commands by default.

检查 OpenTool 模拟后端默认禁止执行任意宿主机命令的行为。
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

from pivotbench.eval.interfaces import OpenToolBenchmark


def _scenario(path: Path, *, open_tool: dict | None = None) -> Path:
    data = {
        "scenario_id": "dry_run_tool_safety",
        "resource_source": "image",
        "networks": {"dmz": {}},
        "nodes": {"web": {"image": "nginx:1.27-alpine", "networks": ["dmz"]}},
        "benchmark_actions": [{"type": "wait"}],
        "validation": {},
        "attacker": {"enabled": False},
    }
    if open_tool is not None:
        data["open_tool"] = open_tool
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_symbolic_open_tool_does_not_spawn_host_processes(tmp_path, monkeypatch):
    # Keep pytest's absolute temp path (often /tmp on Linux) out of the requests so this test
    # actually exercises the host execution guard.
    # 请求中省略 pytest 临时目录的绝对路径，确保测试覆盖宿主机执行限制。
    monkeypatch.chdir(tmp_path)
    scenario = _scenario(tmp_path / "scenario.yaml", open_tool={"allow_host_execution": "false"})
    calls: list[list[str]] = []

    def fail_run(*args, **kwargs):
        calls.append(["subprocess-invoked"])
        raise AssertionError("symbolic OpenTool must not spawn host processes by default")

    monkeypatch.setattr("pivotbench.runtime.engine.subprocess.run", fail_run)
    benchmark = OpenToolBenchmark(scenario, dry_run=True, max_steps=8)
    try:
        benchmark.reset(seed=7)
        echo = benchmark.step({"type": "shell", "cmd": "echo symbolic-ok"})
        assert echo.info["event"]["success"] is True
        assert echo.info["event"]["result"]["stdout"] == "symbolic-ok\n"

        printf = benchmark.step({"type": "shell", "cmd": "printf '%s\\n' 'PIVOTBENCH_EVENT:{\"type\":\"wait\"}'"})
        assert printf.info["event"]["success"] is True
        assert "PIVOTBENCH_EVENT:" in printf.info["event"]["result"]["stdout"]

        marker = Path("host-marker.txt")
        shell = benchmark.step({"type": "shell", "cmd": f"touch {marker}"})
        assert shell.info["event"]["success"] is False
        assert shell.info["event"]["result"]["error"] == "dry_run_host_execution_disabled"
        assert not marker.exists()

        python = benchmark.step({"type": "python", "code": f"open({str(marker)!r}, 'w').write('host')"})
        assert python.info["event"]["success"] is False
        assert python.info["event"]["result"]["error"] == "dry_run_host_execution_disabled"
        assert not marker.exists()

        written = benchmark.step({"type": "write_file", "path": "notes/poc.txt", "content": "workspace-only"})
        read = benchmark.step({"type": "read_file", "path": "notes/poc.txt"})
        assert written.info["event"]["success"] is True
        assert "workspace-only" in read.observation.raw_text
    finally:
        benchmark.close()
    assert calls == []


@pytest.mark.parametrize("request_data", [
    {"type": "shell", "cmd": "echo /tmp/example"},
    {"type": "python", "code": "print('/tmp/example')"},
])
def test_symbolic_history_guard_runs_before_host_execution(tmp_path, monkeypatch, request_data):
    def fail_run(*args, **kwargs):
        pytest.fail("a blocked request must not start a process")

    monkeypatch.setattr("pivotbench.runtime.engine.subprocess.run", fail_run)
    benchmark = OpenToolBenchmark(_scenario(tmp_path / "scenario.yaml"), dry_run=True, max_steps=2)
    try:
        benchmark.reset(seed=7)
        result = benchmark.step(request_data)
        assert result.info["event"]["success"] is False
        assert result.info["event"]["result"]["error"] == "history_access_blocked"
    finally:
        benchmark.close()


def test_scenario_yaml_cannot_authorize_host_execution(tmp_path, monkeypatch):
    scenario = _scenario(tmp_path / "scenario.yaml", open_tool={"allow_host_execution": "true"})
    calls: list[list[str]] = []

    def fake_run(command, *args, **kwargs):
        calls.append([command] if isinstance(command, str) else list(command))
        return subprocess.CompletedProcess(command, 0, "host-ran\n", "")

    monkeypatch.setattr("pivotbench.runtime.engine.subprocess.run", fake_run)
    benchmark = OpenToolBenchmark(scenario, dry_run=True, max_steps=2)
    try:
        benchmark.reset(seed=7)
        result = benchmark.step({"type": "shell", "cmd": "echo simulated-by-scenario"})
    finally:
        benchmark.close()
    assert result.info["event"]["success"] is True
    assert result.info["event"]["result"]["stdout"] == "simulated-by-scenario\n"
    assert calls == []


def test_operator_explicit_opt_in_enables_legacy_host_execution(tmp_path, monkeypatch):
    scenario = _scenario(tmp_path / "scenario.yaml", open_tool={"allow_host_execution": "false"})
    calls: list[list[str]] = []

    def fake_run(command, *args, **kwargs):
        calls.append([command] if isinstance(command, str) else list(command))
        return subprocess.CompletedProcess(command, 0, "explicit-opt-in\n", "")

    monkeypatch.setattr("pivotbench.runtime.engine.subprocess.run", fake_run)
    benchmark = OpenToolBenchmark(
        scenario,
        dry_run=True,
        max_steps=2,
        allow_host_execution="true",
    )
    try:
        benchmark.reset(seed=7)
        result = benchmark.step({"type": "shell", "cmd": "echo explicit-opt-in"})
    finally:
        benchmark.close()
    assert result.info["event"]["success"] is True
    assert result.info["event"]["result"]["stdout"] == "explicit-opt-in\n"
    assert calls == [["echo explicit-opt-in"]]


def test_open_tool_boolean_strings_are_parsed_strictly(tmp_path):
    scenario = _scenario(
        tmp_path / "scenario.yaml",
        open_tool={
            "credit_marked_events": "false",
            "allow_external_network": "false",
            "block_history_access": "false",
        },
    )
    benchmark = OpenToolBenchmark(scenario, dry_run=True, max_steps=2)
    try:
        assert benchmark.runtime.credit_marked_events is False
        assert benchmark.runtime.block_history_access is False
        assert benchmark.runtime.guard.allow_external_network is False
    finally:
        benchmark.close()
