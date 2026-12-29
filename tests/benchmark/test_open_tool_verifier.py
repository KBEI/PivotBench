"""Check literal HTTP evidence on the in-memory order fixture. Never run a shell."""

from contextlib import closing
from pathlib import Path
import shlex

import pytest

from pivotbench.core.paths import ReferenceSet
from pivotbench.envs.enterprise.open_tool_verifier import OpenToolSemanticVerifier, declared_http_command
from pivotbench.eval.interfaces import OpenToolBenchmark


TASK = Path(__file__).resolve().parents[1] / "fixtures/offline_orders/scenario.yaml"
URL = "http://portal:80/records/order.json"
READ = f"curl -sS -i '{URL}'"
SAVE = """curl -i -sS -X PUT -H 'Content-Type: application/json' --data-raw '{"state":"packed"}' """ + URL
BODY = '{"state":"packed"}\n'
OK = f"HTTP/1.1 200 OK\r\nContent-Length: {len(BODY)}\r\n\r\n{BODY}"
DISPLAY = " 2>&1 | head -30"


def _bounded(text):
    return shlex.join(["timeout", "-k", "5s", "60s", "sh", "-lc", text])


class Store:
    output = OK
    readback = BODY
    calls = 0

    def exec_attacker_shell(self, command, **kwargs):
        return {"command": ["sh", "-lc", command], "returncode": 0, "stdout": self.output, "stderr": ""}

    def execute(self, kind, params):
        assert (kind, params["method"], params["target"], params["path"]) == (
            "http_request", "GET", "portal", "/records/order.json",
        )
        self.calls += 1
        return {"returncode": 0, "status_code": 200, "body": self.readback}


@pytest.fixture
def orders(tmp_path):
    with closing(OpenToolBenchmark(TASK, dry_run=True, output_root=tmp_path)) as bench:
        bench.reset(seed=7)
        core = bench.env
        core.dry_run = False
        core.executor = Store()
        core._open_tool_semantic_verifier = OpenToolSemanticVerifier(core.scenario, core.executor)
        yield bench, core.executor


@pytest.mark.parametrize("read", [
    READ,
    _bounded(READ),
    READ + DISPLAY,
    _bounded(READ + DISPLAY),
    _bounded(_bounded(READ + DISPLAY)),
    _bounded(_bounded(f'curl -sS -i "{URL}" 2>&1 | head -20')),
], ids=["plain", "deadline", "display", "deadline-display", "nested", "nested-double-quotes"])
def test_equivalent_reads_advance_once_after_independent_check(orders, read):
    bench, store = orders
    store.output = "HTTP/1.1 204 No Content\r\n\r\n"
    saved = bench.step({"type": "shell", "cmd": SAVE})
    store.output = OK
    first = bench.step({"type": "shell", "cmd": read})
    again = bench.step({"type": "shell", "cmd": read})
    assert [r.info["required_progress_index"] for r in (saved, first, again)] == [1, 2, 2]
    assert [r.reward.value for r in (saved, first, again)] == [1, 1, -1]
    assert store.calls == 3
    refs = ReferenceSet.from_validation(bench.env.scenario.validation)
    replay = refs.replay(bench.env.events, max_steps=3)
    assert [bench.env.events[i]["step"] for i in replay.credited] == [1, 2]


@pytest.mark.parametrize("command", [
    "printf receipt", READ + " ; true", READ + " | cat", READ + DISPLAY + " | cat",
    READ + DISPLAY + " file", READ + " 2>file | head -30", READ + " | head -0",
    READ + " " + URL + DISPLAY, SAVE + DISPLAY, _bounded(SAVE),
    READ + " 2>&1 | head -4", READ + " | head -2", READ + DISPLAY + "\ntrue",
    _bounded(READ + DISPLAY) + " && true", _bounded(_bounded(_bounded(READ))),
    _bounded(READ).replace("60s", "60s extra"), _bounded(READ).replace("60s", "$(date)"),
    _bounded(READ).replace("60s sh", "'60s sh'"),
    _bounded(READ + " ; true"), _bounded(READ + " | head -30 ; true"),
])
def test_ambiguous_or_unapproved_command_never_triggers_readback(orders, command):
    bench, store = orders
    result = bench.step({"type": "shell", "cmd": command})
    assert result.info["verified_events"] == [] and store.calls == 0


@pytest.mark.parametrize("response", [
    "", BODY, OK.split("\r\n", 1)[1], OK[:-1], OK + "extra",
    OK.replace("200", "404"), OK.replace("200", "206"), OK.replace("packed", "absent"),
    OK.replace("Content-Length", "Missing-Length"),
    OK.replace("Content-Length", "Content-Length: 19\r\nContent-Length"),
    OK.replace("Content-Length", "Transfer-Encoding: chunked\r\nContent-Length"),
    OK.replace("Content-Length", "invalid header\r\nContent-Length"),
])
def test_display_requires_one_complete_matching_response(orders, response):
    bench, store = orders
    store.output = response
    result = bench.step({"type": "shell", "cmd": _bounded(READ + DISPLAY)})
    assert result.info["verified_events"] == [] and store.calls == 0


def test_display_cannot_substitute_for_readback_or_simulated_evidence(orders):
    bench, store = orders
    store.readback = '{"state":"changed"}'
    command = _bounded(READ + DISPLAY)
    result = bench.step({"type": "shell", "cmd": command})
    assert store.calls == 1 and result.info["verified_events"] == []
    assert declared_http_command(command, bench.env.scenario, bench.env._offline_entries) is None


def test_private_response_length_uses_bytes_before_display_truncation(orders):
    bench, store = orders
    bench.runtime.max_output_chars = 8
    store.readback = '{"state":"packed","note":"已收"}\r\n'
    size = len(store.readback.encode("utf-8"))
    store.output = f"HTTP/1.1 200 OK\r\nContent-Length: {size}\r\n\r\n{store.readback}"
    result = bench.step({"type": "shell", "cmd": _bounded(READ + DISPLAY)})
    assert len(result.info["verified_events"]) == store.calls == 1
    assert "已收" not in result.observation.raw_text


@pytest.mark.parametrize("change", ["self_report", "failed", "stderr", "returncode", "no_output"])
def test_display_rejects_missing_or_conflicting_execution_evidence(orders, change):
    bench, store = orders
    record = bench.runtime.execute({"type": "shell", "cmd": _bounded(READ + DISPLAY)})
    event = record.event
    if change == "self_report":
        event["provenance"] = "agent_self_report"
    elif change == "failed":
        event["success"] = False
    elif change == "stderr":
        event["result"]["stderr"] = "failure"
    elif change == "returncode":
        event["result"]["returncode"] = 1
    else:
        event["result"]["stdout"] = ""
    assert bench.env._open_tool_semantic_verifier.verify(event) == []
    assert store.calls == 0
