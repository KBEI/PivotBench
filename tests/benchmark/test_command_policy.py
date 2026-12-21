"""Exercise the JSONL adapter against local, synthetic Python policies.

用本地构造的 Python 策略测试 JSONL 适配器。
"""

import sys

import pytest

from pivotbench.core.types import Observation
from pivotbench.eval.policy import CommandPolicy


def _command(script):
    return [sys.executable, "-B", "-u", "-c", script]


@pytest.mark.parametrize("invalid", [True, 0, -1.2, float("nan"), float("inf")])
def test_deadline_is_validated_before_start(invalid):
    with pytest.raises(ValueError, match="timeout_seconds"):
        CommandPolicy([], timeout_seconds=invalid)


def test_utf8_exchange_is_independent_of_host_locale(monkeypatch):
    monkeypatch.setenv("PYTHONIOENCODING", "ascii")
    policy = CommandPolicy(_command("""
import json
input()
text = json.loads(input())['observation']['raw_text']
print(json.dumps({'echo': text}, ensure_ascii=False))
input()
"""), timeout_seconds=5)
    try:
        policy.reset({})
        assert policy.act(Observation("订单 📦")) == {"echo": "订单 📦"}
    finally:
        policy.close()


def test_noisy_policy_can_reply_and_process_close():
    policy = CommandPolicy(_command("""
import json, sys
assert json.loads(input())['type'] == 'reset'
sys.stderr.buffer.write(b'x' * 1_000_000 + bytes([255]))
for i in range(2):
    message = json.loads(input())
    assert message['type'] == 'observation'
    print(json.dumps({'index': i}))
assert json.loads(input()) == {'type': 'close'}
sys.stderr.write('clean exit')
"""), timeout_seconds=5)
    try:
        policy.reset({})
        for i in range(2):
            assert policy.act(Observation("parcel")) == {"index": i}
    finally:
        policy.close()
    assert policy.process.returncode == 0
    assert policy.stderr_tail.endswith("\ufffdclean exit")
    assert len(policy.stderr_tail) <= 8192
    assert policy.process.stderr.closed


@pytest.mark.parametrize("blocked", ["reset", "observation"])
def test_timeout_covers_full_pipe_and_partial_reply(blocked):
    process = """
import sys, time
if sys.argv[1] == 'observation':
    input()
    input()
    sys.stdout.write('{')
time.sleep(10)
"""
    policy = CommandPolicy([*_command(process), blocked], timeout_seconds=0.3)
    try:
        with pytest.raises(TimeoutError, match=blocked):
            if blocked == "reset":
                policy.reset({"scenario_id": "z" * 1_000_000})
            else:
                policy.reset({})
                policy.act(Observation("parcel"))
        assert policy.process.poll() is not None
        assert policy.process.stdin.closed and policy.process.stdout.closed
        with pytest.raises(RuntimeError, match="closed"):
            policy.reset({})
    finally:
        policy.close()


def test_close_reaps_non_cooperative_policy():
    policy = CommandPolicy(_command("import time; time.sleep(10)"), timeout_seconds=0.2)
    policy.close()
    policy.close()
    assert policy.process.poll() is not None
    assert policy.process.stdin.closed and policy.process.stdout.closed


def test_unexpected_eof_can_be_closed():
    policy = CommandPolicy(_command("input(); input()"), timeout_seconds=5)
    try:
        policy.reset({})
        with pytest.raises(RuntimeError, match="without producing an action"):
            policy.act(Observation("parcel"))
    finally:
        policy.close()
    assert policy.process.returncode == 0
