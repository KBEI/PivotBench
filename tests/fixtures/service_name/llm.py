"""Local Chat Completions policy for the service-name fixture only.

仅供服务名测试夹具使用的本地 Chat Completions 策略。
"""

from __future__ import annotations

from contextlib import closing
from http.client import HTTPConnection
import json
import os

from pivotbench.eval.policy import PythonCallbackPolicy


# The shell receives only these literals, never model-generated text.
# 只向命令解释器传递预设内容，禁止传入模型生成的文本。
COMMANDS = {
    "curl -i -sS http://portal:80/active": {"type": "shell", "cmd": "curl -i -sS http://portal:80/active"},
    "submit config": {"type": "submit", "target": "portal", "evidence": "config"},
    "curl -i -sS http://portal:80/expected": {"type": "shell", "cmd": "curl -i -sS http://portal:80/expected"},
}
TASK = (
    "Check a local service configuration in three turns. Read the expected name first. "
    "Then read the active name. Submit config only after both checks succeed. "
    "Choose just the NEXT operation. No explanation, markup or quotes."
)


def ask(model, port, prompt):
    headers = {"Content-Type": "application/json"}
    token = os.getenv("SERVICE_NAME_TEST_API_KEY")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = {"model": model, "temperature": 0, "max_tokens": 96,
               "messages": [{"role": "user", "content": prompt}]}
    # Direct loopback connection. No redirects, environment proxies or external hosts.
    # 仅直连本机回环地址，禁用重定向、环境代理和外部主机。
    with closing(HTTPConnection("127.0.0.1", port, timeout=120)) as client:
        client.request("POST", "/v1/chat/completions", json.dumps(request), headers)
        response = client.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Local model returned HTTP {response.status}. Check model ID and credentials.")
        try:
            answer = json.loads(response.read(65536))["choices"][0]["message"]["content"]
            if isinstance(answer, str) and answer.strip():
                return answer.strip()
        except (ValueError, KeyError, TypeError, IndexError):
            pass
        raise RuntimeError("Expected a nonempty Chat Completions text response.")


def policy(mode, model, port):
    def decide(observation, metadata):
        if mode == "cli":
            choices = COMMANDS
            instruction = "Reply with one exact line from this menu:\n" + "\n".join(choices)
        else:
            catalog = dict(enumerate(metadata["benchmark_actions"]))
            choices = {str(i): {"action_id": i} for i in catalog}
            instruction = "Reply with the numeric action ID alone. Actions: " + json.dumps(catalog)
        feedback = {"history": observation.info.get("event_history", []),
                    "latest": observation.raw_text, "turn": observation.step + 1}
        prompt = f"{TASK}\n{instruction}\nCurrent observation: {json.dumps(feedback)}"
        answer = ask(model, port, prompt)
        if answer not in choices:
            raise ValueError("Model response outside the menu. No action executed for this turn.")
        print(f"Turn {observation.step + 1}: {answer}", flush=True)
        return dict(choices[answer])

    return PythonCallbackPolicy(decide)
