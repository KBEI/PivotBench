"""Offline checks for the rule, PPO and LLM quickstart examples.

Optional dependencies are skipped when not installed. Real network calls and
real Docker execution are never part of the default test run.

离线检查规则、PPO 和 LLM 快速开始示例。缺少可选依赖时跳过相关测试，默认不访问网络或执行 Docker 任务。
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import threading

import pytest

from examples.quickstart import llm_closed_action, llm_open_tool, rule
from examples.quickstart._lib.llm import (
    Completion,
    LlmCallLog,
    LlmClosedActionPolicy,
    LlmOpenToolPolicy,
)
from pivotbench.core.types import Observation


SOLVED_ACTION_IDS = [0, 10, 11, 15, 11, 21, 12, 18, 24]


class ScriptedModel:
    """A local chat model stand-in with scripted replies and no network transport.

    使用本地预设回复模拟对话模型，无需网络通信。
    """

    model_name = "scripted-model"

    def __init__(self, replies):
        self.replies = iter(replies)
        self.prompts: list[tuple[str, str]] = []

    def complete(self, *, system_prompt: str, user_prompt: str) -> Completion:
        self.prompts.append((system_prompt, user_prompt))
        text = next(self.replies)
        return Completion(
            text=text,
            prompt_tokens=11,
            completion_tokens=3,
            model="scripted-model",
            response_id=f"response-{len(self.prompts)}",
        )


def _only_run(output: Path) -> Path:
    [run] = output.glob("run-*")
    return run


def test_rule_baseline_solves_quickstart_without_training(tmp_path):
    destination = rule.evaluate(tmp_path)
    assert destination.parent.parent == tmp_path.resolve()
    report = json.loads((destination / "benchmark_report.json").read_text(encoding="utf-8"))
    assert report["interface"] == "closed_action"
    assert report["baseline_id"] == "rule"
    assert report["execution_backend"] == "symbolic"
    assert report["aggregate"]["success_rate"] == 1.0
    assert [episode["seed"] for episode in report["episodes"]] == [42, 43, 44, 45, 46]
    assert all(episode["success"] and episode["steps"] == 10 for episode in report["episodes"])
    for episode in report["episodes"]:
        summary = episode["failure_summary"]
        assert summary["first_failure_step"] == 3
        assert summary["blocked_or_failed_steps"] == summary["recoveries"] == 1
        assert [e["step"] for e in episode["events"] if e["credited"]] == [1, 2, 4, 5, 6, 7, 8, 10]
    assert (destination / "benchmark_report.md").is_file()
    assert (destination / "episodes.jsonl").is_file()


def test_llm_closed_action_script_with_scripted_model(tmp_path, monkeypatch):
    replies = [json.dumps({"action_id": action_id}) for action_id in SOLVED_ACTION_IDS]
    model = ScriptedModel(replies)
    monkeypatch.setattr(llm_closed_action, "OpenAIChatModel", lambda *args, **kwargs: model)
    args = llm_closed_action.build_parser().parse_args(
        ["--model", "scripted-model", "--seeds", "42", "--output-dir", str(tmp_path)]
    )
    destination = llm_closed_action.evaluate(args)
    assert destination.name == "closed_action"
    report = json.loads((destination / "benchmark_report.json").read_text(encoding="utf-8"))
    assert report["interface"] == "closed_action"
    assert report["baseline_id"] == "llm_closed_action"
    assert report["execution_backend"] == "symbolic"
    [episode] = report["episodes"]
    assert episode["seed"] == 42 and episode["success"] and episode["steps"] == 9
    summary = json.loads((destination / "llm_summary.json").read_text(encoding="utf-8"))
    assert summary["model"] == "scripted-model"
    assert summary["calls"] == summary["ok"] == 9
    assert summary["parse_errors"] == 0
    assert summary["prompt_tokens"] == 9 * 11
    records = [json.loads(line) for line in (destination / "llm_calls.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(records) == 9 and all(record["status"] == "ok" for record in records)
    assert "Available actions" in model.prompts[0][1]
    assert "required_events" not in model.prompts[0][1]


def test_llm_open_tool_run_details_match_report(tmp_path, monkeypatch, capsys):
    replies = [json.dumps({"type": "env_action", "action_id": action_id}) for action_id in SOLVED_ACTION_IDS]
    model = ScriptedModel(replies)
    monkeypatch.setattr(llm_open_tool, "OpenAIChatModel", lambda *args, **kwargs: model)
    args = llm_open_tool.build_parser().parse_args(
        ["--model", "scripted-model", "--seeds", "42", "--output-dir", str(tmp_path)]
    )
    destination = llm_open_tool.evaluate(args)
    assert destination.name == "open_tool"
    output = capsys.readouterr().out.splitlines()
    report = json.loads((destination / "benchmark_report.json").read_text(encoding="utf-8"))
    assert report["interface"] == "open_tool"
    assert report["baseline_id"] == "llm_open_tool"
    assert report["execution_backend"] == "symbolic"
    [episode] = report["episodes"]
    assert episode["scenario_id"] == "easy_train_00"
    assert f"Scenario: {episode['scenario_id']}" in output
    assert "Interface: OpenTool" in output
    assert f"Execution backend: {report['execution_backend']}" in output
    assert episode["seed"] == 42 and episode["success"] and episode["steps"] == 9
    summary = json.loads((destination / "llm_summary.json").read_text(encoding="utf-8"))
    assert summary["interface"] == "open_tool"
    assert summary["execution_backend"] == "symbolic"
    assert summary["calls"] == 9
    assert "Available tools" in model.prompts[0][1]


def test_usage_totals_require_complete_coverage_for_each_field(tmp_path):
    log = LlmCallLog(tmp_path)
    assert log.summary()["prompt_tokens"] is None
    for i in range(250):
        completion = Completion("{}", 11, 3) if i == 0 else Completion("{}")
        log.record(episode="trial", step=i + 1, status="ok", prompt_sha256="", completion=completion)
    result = json.loads(log.write_summary().read_bytes())
    assert (result["calls"], result["usage_calls"]) == (250, 1)
    assert result["prompt_tokens"] is result["completion_tokens"] is None
    assert (result["known_prompt_tokens"], result["known_completion_tokens"]) == (11, 3)
    log = LlmCallLog()
    for i, values in enumerate(((0, 2), (1, None), (0, -1), (0, False))):
        log.record(episode="trial", step=i + 1, status="parse_error", prompt_sha256="",
                   completion=Completion("", *values))
    result = log.summary()
    assert result["prompt_tokens"] == 1 and result["prompt_usage_calls"] == 4
    assert result["known_completion_tokens"] == 2 and result["completion_usage_calls"] == 1
    assert result["completion_tokens"] is None


@pytest.mark.parametrize("policy_type", [LlmClosedActionPolicy, LlmOpenToolPolicy])
def test_provider_error_message_is_not_persisted(policy_type, tmp_path):
    class Unavailable:
        def complete(self, **kwargs):
            raise RuntimeError("private request text")

    policy = policy_type(Unavailable(), call_log=LlmCallLog(tmp_path))
    policy.reset({"scenario_id": "demo", "seed": 1, "benchmark_actions": [{"type": "wait"}]})
    with pytest.raises(RuntimeError, match="private request text"):
        policy.act(Observation(raw_text="obs", step=0, info={}))
    line = (tmp_path / "llm_calls.jsonl").read_text(encoding="utf-8")
    assert "private request text" not in line and json.loads(line)["error"] == "RuntimeError"


def test_llm_parse_errors_become_safe_fallbacks():
    closed = LlmClosedActionPolicy(ScriptedModel(["not json"]), call_log=LlmCallLog())
    closed.reset(
        {
            "scenario_id": "demo",
            "seed": 1,
            "interface": "closed_action",
            "benchmark_actions": [{"type": "wait"}],
        }
    )
    assert closed.act(Observation(raw_text="obs", step=0, info={})) == {"type": "wait"}
    assert closed.call_log.summary()["parse_errors"] == 1

    out_of_range = LlmClosedActionPolicy(ScriptedModel(['{"action_id": 99}']), call_log=LlmCallLog())
    out_of_range.reset(
        {
            "scenario_id": "demo",
            "seed": 1,
            "interface": "closed_action",
            "benchmark_actions": [{"type": "wait"}],
        }
    )
    assert out_of_range.act(Observation(raw_text="obs", step=0, info={})) == {"type": "wait"}

    tool = LlmOpenToolPolicy(ScriptedModel(['{"type": "shell", "cmd": "id"}']), call_log=LlmCallLog())
    tool.reset(
        {
            "scenario_id": "demo",
            "seed": 1,
            "interface": "open_tool",
            "allow_env_action": False,
            "open_tool_schema": [{"type": "submit", "fields": {"evidence": "string"}}],
        }
    )
    assert tool.act(Observation(raw_text="obs", step=0, info={})) == {"type": "submit", "evidence": ""}


@pytest.mark.skipif(importlib.util.find_spec("openai") is None, reason="requires the optional llm dependencies")
def test_openai_compatible_transport(monkeypatch):
    from examples.quickstart._lib.llm import OpenAIChatModel

    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length))
            requests.append((self.path, self.headers.get("Authorization"), body))
            payload = {
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 0,
                "model": "test-model",
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": '{"action_id": 3}'}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 11, "completion_tokens": 2, "total_tokens": 13},
            }
            data = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_args):
            return None

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
        monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
        monkeypatch.setenv("PIVOTBENCH_TEST_OPENAI_KEY", "test-key")
        model = OpenAIChatModel(
            "test-model",
            base_url=f"http://127.0.0.1:{server.server_address[1]}/v1",
            api_key_env="PIVOTBENCH_TEST_OPENAI_KEY",
            max_tokens=16,
            timeout=10,
            max_retries=0,
        )
        completion = model.complete(system_prompt="system", user_prompt="user")
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)

    assert completion.text == '{"action_id": 3}'
    assert completion.prompt_tokens == 11 and completion.completion_tokens == 2
    [request] = requests
    assert request[0] == "/v1/chat/completions"
    assert request[1] == "Bearer test-key"
    assert request[2]["model"] == "test-model"
    assert request[2]["messages"][0] == {"role": "system", "content": "system"}
    assert request[2]["messages"][1] == {"role": "user", "content": "user"}
    assert request[2]["max_tokens"] == 16


def test_rl_entrypoints_load_without_optional_dependencies():
    # A clean interpreter avoids relying on packages already loaded by other tests.
    # 使用新的解释器，避免依赖其他测试已加载的包。
    script = """
import sys
sys.modules["gymnasium"] = sys.modules["stable_baselines3"] = None
from examples.quickstart import eval_ppo, train_ppo
for entry in (eval_ppo, train_ppo):
    assert entry.build_parser().format_help()
    try:
        entry.load_ppo()
    except SystemExit as exc:
        assert "stable_baselines3" in str(exc) and ".[rl]" in str(exc)
    else:
        raise AssertionError("expected missing RL dependencies")
"""
    subprocess.run([sys.executable, "-B", "-c", script], cwd=Path(__file__).resolve().parents[1], check=True)


@pytest.mark.parametrize("existing", [
    ("model.zip",), ("training_manifest.json",), ("model.zip", "training_manifest.json"),
])
def test_training_rejects_existing_files_before_loading_ppo(tmp_path, monkeypatch, existing):
    from examples.quickstart import train_ppo

    monkeypatch.chdir(tmp_path)
    args = train_ppo.build_parser().parse_args([])
    args.output_dir.mkdir(parents=True)
    for name in existing:
        (args.output_dir / name).write_bytes(b"original")
    monkeypatch.setattr(train_ppo, "load_ppo", lambda: pytest.fail("training must not start"))
    with pytest.raises(SystemExit, match="--output-dir"):
        train_ppo.train(args)
    assert {p.name: p.read_bytes() for p in args.output_dir.iterdir()} == {name: b"original" for name in existing}


@pytest.mark.parametrize("conflict", ["model.zip", "training_manifest.json"])
def test_checkpoint_late_conflict_keeps_other_writer(tmp_path, conflict):
    pytest.importorskip("stable_baselines3")
    from examples.quickstart._lib.ppo import save_checkpoint

    class LateWriter:
        seed, num_timesteps, device = 0, 32, "cpu"

        def save(self, path):
            Path(path).write_bytes(b"new")
            (tmp_path / conflict).write_bytes(b"other writer")

    with pytest.raises(FileExistsError):
        save_checkpoint(tmp_path, LateWriter(), {})
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == {conflict: b"other writer"}


def test_checkpoint_save_failure_preserves_existing_directory(tmp_path):
    from examples.quickstart._lib.ppo import save_checkpoint

    class BrokenWriter:
        def save(self, path):
            Path(path).write_bytes(b"partial")
            raise OSError("interrupted")

    (tmp_path / "notes").write_bytes(b"keep")
    with pytest.raises(OSError, match="interrupted"):
        save_checkpoint(tmp_path, BrokenWriter(), {})
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == {"notes": b"keep"}


def test_ppo_train_and_evaluate_smoke(tmp_path):
    pytest.importorskip("stable_baselines3")
    pytest.importorskip("torch")
    from examples.quickstart import eval_ppo, train_ppo

    checkpoint_dir = tmp_path / "测试 ppo"
    checkpoint_dir.mkdir()
    args = train_ppo.build_parser().parse_args(
        [
            "--output-dir", str(checkpoint_dir),
            "--timesteps", "17", "--n-steps", "16", "--batch-size", "8",
        ]
    )
    checkpoint, manifest_path = train_ppo.train(args)
    assert checkpoint.is_file() and manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["algorithm"] == "PPO"
    assert manifest["requested_timesteps"] == 17 and manifest["timesteps"] == 32
    assert manifest["scenario_id"] == "easy_train_00"
    assert manifest["observation_size"] == 201
    assert manifest["raw_action_nvec"] == [11, 26, 26, 13]
    assert len(manifest["action_catalog"]) == 31

    eval_args = eval_ppo.build_parser().parse_args(
        ["--model", str(checkpoint), "--output-dir", str(tmp_path / "eval"), "--seeds", "42", "--max-steps", "3"]
    )
    for field in ("scenario_id", "suite_id", "scenario_set", "suite_version",
                  "training_config_digest", "checkpoint_sha256"):
        manifest_path.write_text(json.dumps({**manifest, field: "wrong"}), encoding="utf-8")
        with pytest.raises(SystemExit, match=field):
            eval_ppo.evaluate(eval_args)
    manifest_path.write_text(json.dumps({**manifest, "timesteps": 17}), encoding="utf-8")
    with pytest.raises(SystemExit, match="training steps"):
        eval_ppo.evaluate(eval_args)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    destination = eval_ppo.evaluate(eval_args)
    report = json.loads((destination / "benchmark_report.json").read_text(encoding="utf-8"))
    assert report["interface"] == "rl"
    assert report["baseline_id"] == "ppo"
    assert report["execution_backend"] == "symbolic"
    [episode] = report["episodes"]
    assert episode["seed"] == 42 and episode["steps"] == 3


@pytest.mark.skipif(os.environ.get("PIVOTBENCH_RUN_RL_QUICKSTART_TEST") != "1", reason="slow optional PPO learning regression")
def test_ppo_default_training_learns_quickstart(tmp_path):
    pytest.importorskip("stable_baselines3")
    pytest.importorskip("torch")
    from examples.quickstart import eval_ppo, train_ppo

    checkpoint, _manifest = train_ppo.train(
        train_ppo.build_parser().parse_args(
            ["--output-dir", str(tmp_path / "ppo"), "--timesteps", "200000", "--seed", "0"]
        )
    )
    destination = eval_ppo.evaluate(
        eval_ppo.build_parser().parse_args(
            ["--model", str(checkpoint), "--output-dir", str(tmp_path / "eval")]
        )
    )
    report = json.loads((destination / "benchmark_report.json").read_text(encoding="utf-8"))
    assert report["interface"] == "rl"
    assert report["baseline_id"] == "ppo"
    assert report["execution_backend"] == "symbolic"
    assert report["aggregate"]["success_rate"] == 1.0
    assert report["aggregate"]["event_completion_rate"] == 1.0
    assert [episode["seed"] for episode in report["episodes"]] == [42, 43, 44, 45, 46]
    # Independently trained CPU policies can solve the same task in different step counts. Check
    # the required progress and the suite's actual budget.
    # 独立训练的 CPU 策略可能用不同步数完成同一任务，应核对必需进度和套件实际预算。
    for episode in report["episodes"]:
        assert episode["success"] and episode["metrics"]["event_completion_rate"] == 1.0
        required = episode["required_event_ids"]
        assert len(required) == 8
        assert [event["credited_event_id"] for event in episode["events"] if event["credited"]] == required
        assert len(required) <= episode["steps"] <= episode["max_steps"] == 50
