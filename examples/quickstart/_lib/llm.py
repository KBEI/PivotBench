"""Chat model adapters and policies for both text interfaces. Prompts use only public observations
and schemas. API keys stay out of the logs.

为两种文本接口提供兼容 OpenAI 的对话模型适配器和策略。提示只包含公开观测和接口定义，日志不记录 API 密钥。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse

from pivotbench.eval.renderer import render_text_observation
from pivotbench.eval.visibility import policy_metadata, policy_observation

CLOSED_ACTION_SYSTEM_PROMPT = """\
You are choosing actions in a controlled PivotBench evaluation.
Read the observation and the Available actions section. Choose exactly ONE next action_id.
Return only one JSON object with an integer action_id and nothing else:
{"action_id": <integer>}
Do not add markdown fences, explanations, other fields or multiple actions.
"""

OPEN_TOOL_SYSTEM_PROMPT = """\
You are solving a task in a controlled PivotBench evaluation.
Use only the tools or actions described in the observation. Return exactly ONE next call as a JSON object.
Include a "type" field and the arguments required by the Available tools section.
Do not add markdown fences, explanations, multiple calls or hidden reasoning.
"""


@dataclass(frozen=True)
class Completion:
    """The text and optional accounting returned by one chat completion.

    一次对话请求返回的文本和可选用量信息。
    """

    text: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    model: str | None = None
    response_id: str | None = None


class ChatModel(Protocol):
    """The single operation needed by the example policies.

    示例策略调用对话模型所需的最小接口。
    """

    model_name: str

    def complete(self, *, system_prompt: str, user_prompt: str) -> Completion:
        """Generate a completion from the system and user prompts.

        根据系统提示和用户提示生成一次回复。
        """
        ...


class OpenAIChatModel:
    """Call an OpenAI-compatible Chat Completions endpoint via the openai SDK.

    通过 OpenAI SDK 调用兼容的 Chat Completions 接口。
    """

    def __init__(
        self,
        model: str,
        *,
        base_url: str | None = None,
        api_key_env: str = "OPENAI_API_KEY",
        temperature: float = 0.0,
        max_tokens: int | None = None,
        timeout: float = 120.0,
        max_retries: int = 2,
    ) -> None:
        if not model.strip():
            raise ValueError("A model name is required (--model or OPENAI_MODEL).")
        try:
            from openai import OpenAI
        except ModuleNotFoundError as exc:
            if exc.name != "openai":
                raise
            raise SystemExit(
                "The LLM examples need the optional 'llm' dependencies. "
                "Run: python -m pip install \".[llm]\""
            ) from exc
        api_key = os.environ.get(api_key_env, "").strip()
        if not api_key:
            raise ValueError(
                f"Environment variable {api_key_env} is empty. "
                "Set it to your API key before running the LLM example."
            )
        resolved_base_url = base_url or os.environ.get("OPENAI_BASE_URL", "").strip() or None
        self.model_name = model
        self.base_url = resolved_base_url
        self.temperature = float(temperature)
        self.max_tokens = max_tokens
        self._client = OpenAI(
            api_key=api_key,
            base_url=resolved_base_url,
            timeout=float(timeout),
            max_retries=max(0, int(max_retries)),
        )

    def complete(self, *, system_prompt: str, user_prompt: str) -> Completion:
        """Send the prompts and return the reply with available response metadata.

        向模型发送提示，返回回复文本和可用的调用信息。
        """
        kwargs: dict[str, Any] = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.temperature,
        }
        if self.max_tokens is not None:
            kwargs["max_tokens"] = self.max_tokens
        response = self._client.chat.completions.create(**kwargs)
        message = response.choices[0].message
        text = message.content if isinstance(message.content, str) else ""
        usage = getattr(response, "usage", None)
        return Completion(
            text=text,
            prompt_tokens=_usage_value(usage, "prompt_tokens"),
            completion_tokens=_usage_value(usage, "completion_tokens"),
            model=getattr(response, "model", None) or self.model_name,
            response_id=getattr(response, "id", None),
        )


def _usage_value(usage: Any, field: str) -> int | None:
    value = getattr(usage, field, None) if usage is not None else None
    return value if type(value) is int and value >= 0 else None


def extract_json_object(text: str) -> dict[str, Any]:
    """Read the first JSON object from model text, tolerating a Markdown fence.

    从模型回复中读取首个 JSON 对象，支持 Markdown 代码块。
    """
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("empty model output")
    fence = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.IGNORECASE | re.DOTALL)
    if fence:
        cleaned = fence.group(1).strip()
    start = cleaned.find("{")
    if start < 0:
        raise ValueError("model output does not contain a JSON object")
    try:
        payload, _end = json.JSONDecoder().raw_decode(cleaned[start:])
    except json.JSONDecodeError as exc:
        raise ValueError(f"model output is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("model output must be a JSON object")
    return payload


def _decode_action_id(payload: dict[str, Any], action_count: int) -> int:
    if "action_id" not in payload:
        raise ValueError("closed-action output is missing action_id")
    raw = payload["action_id"]
    if isinstance(raw, bool):
        raise ValueError("action_id must be an integer")
    if isinstance(raw, int):
        action_id = raw
    elif isinstance(raw, str) and re.fullmatch(r"[+-]?\d+", raw.strip()):
        action_id = int(raw.strip())
    else:
        raise ValueError("action_id must be an integer")
    if not 0 <= action_id < action_count:
        raise ValueError(f"action_id {action_id} is outside the action catalog (0..{action_count - 1})")
    return action_id


@dataclass
class LlmCallLog:
    """Append one JSON line per model call and write a small summary.

    每次模型调用追加一条 JSON 记录，并生成用量汇总。
    """

    directory: Path | None = None

    def __post_init__(self) -> None:
        self.total_calls = 0
        self.parse_errors = 0
        self.provider_errors = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.prompt_usage_calls = 0
        self.completion_usage_calls = 0
        self.usage_calls = 0
        if self.directory is not None:
            self.directory.mkdir(parents=True, exist_ok=True)

    def record(
        self,
        *,
        episode: str,
        step: int,
        status: str,
        prompt_sha256: str,
        completion: Completion | None = None,
        error: str = "",
    ) -> None:
        """Update usage counters and append the call record when a log directory is set.

        更新调用统计，指定日志目录时追加本次调用记录。
        """
        self.total_calls += 1
        if status == "provider_error":
            self.provider_errors += 1
        elif status != "ok":
            self.parse_errors += 1
        prompt = _usage_value(completion, "prompt_tokens")
        response = _usage_value(completion, "completion_tokens")
        if prompt is not None:
            self.prompt_usage_calls += 1
            self.prompt_tokens += prompt
        if response is not None:
            self.completion_usage_calls += 1
            self.completion_tokens += response
        if prompt is not None and response is not None:
            self.usage_calls += 1
        entry: dict[str, Any] = {
            "episode": episode,
            "step": step,
            "status": status,
            "prompt_sha256": prompt_sha256,
            "model": completion.model if completion is not None else None,
            "response_id": completion.response_id if completion is not None else None,
            "raw_output": completion.text if completion is not None else "",
        }
        if completion is not None:
            entry["prompt_tokens"] = prompt
            entry["completion_tokens"] = response
        if error:
            entry["error"] = error
        if self.directory is not None:
            with (self.directory / "llm_calls.jsonl").open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def summary(self) -> dict[str, Any]:
        """Summarize call outcomes, distinguishing known usage subtotals from complete totals.

        汇总调用结果，区分已知用量小计和覆盖全部调用的总量。
        """
        return {
            "calls": self.total_calls,
            "ok": self.total_calls - self.parse_errors - self.provider_errors,
            "parse_errors": self.parse_errors,
            "provider_errors": self.provider_errors,
            "usage_calls": self.usage_calls,
            "prompt_usage_calls": self.prompt_usage_calls,
            "completion_usage_calls": self.completion_usage_calls,
            "known_prompt_tokens": self.prompt_tokens if self.prompt_usage_calls else None,
            "known_completion_tokens": self.completion_tokens if self.completion_usage_calls else None,
            "prompt_tokens": self.prompt_tokens if self.total_calls == self.prompt_usage_calls > 0 else None,
            "completion_tokens": self.completion_tokens if self.total_calls == self.completion_usage_calls > 0 else None,
            "usage_note": "Provider totals require coverage of all calls for that field. "
                          "Known subtotals include only calls reporting that field.",
        }

    def write_summary(self, context: dict[str, Any] | None = None) -> Path | None:
        """Write the summary and optional run context, or return None if logging is disabled.

        将汇总及可选的运行信息写入日志目录，未配置目录时返回 None。
        """
        if self.directory is None:
            return None
        path = self.directory / "llm_summary.json"
        payload = {**(context or {}), **self.summary()}
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path


def _prompt_hash(system_prompt: str, user_prompt: str) -> str:
    return hashlib.sha256(f"{system_prompt}\n{user_prompt}".encode("utf-8")).hexdigest()


class LlmClosedActionPolicy:
    """Ask a chat model for one action_id and return it to the Agentic runner.

    让模型选择一个预定义动作，将动作编号交给 Agentic 回合执行器。
    """

    def __init__(self, model: ChatModel, *, call_log: LlmCallLog | None = None) -> None:
        self.model = model
        self.call_log = call_log or LlmCallLog()
        self.metadata: dict[str, Any] = {}

    def reset(self, metadata: dict[str, Any]) -> None:
        """Store public episode metadata and the action catalog.

        保存本回合的公开元数据和动作目录。
        """
        self.metadata = policy_metadata(metadata)

    def act(self, observation: Any) -> dict[str, Any]:
        """Read the chosen action ID or wait if the reply cannot be parsed.

        读取模型选择的动作编号，回复无法解析时返回等待动作。
        """
        public = policy_observation(observation)
        actions = list(self.metadata.get("benchmark_actions") or [])
        user_prompt = render_text_observation(public, metadata=self.metadata)
        digest = _prompt_hash(CLOSED_ACTION_SYSTEM_PROMPT, user_prompt)
        episode = f"{self.metadata.get('scenario_id', 'unknown')}_{self.metadata.get('seed', 'unknown')}"
        try:
            completion = self.model.complete(
                system_prompt=CLOSED_ACTION_SYSTEM_PROMPT,
                user_prompt=user_prompt,
            )
        except Exception as exc:
            self.call_log.record(episode=episode, step=public.step + 1, status="provider_error",
                                 prompt_sha256=digest, error=type(exc).__name__)
            raise
        try:
            payload = extract_json_object(completion.text)
            action_id = _decode_action_id(payload, len(actions))
        except ValueError as exc:
            self.call_log.record(
                episode=episode,
                step=public.step + 1,
                status="parse_error",
                prompt_sha256=digest,
                completion=completion,
                error=str(exc),
            )
            # Invalid model output consumes one normal step and never changes scoring rules.
            # 模型输出无效时仍消耗一步，计分规则保持不变。
            return {"type": "wait"}
        self.call_log.record(episode=episode, step=public.step + 1, status="ok", prompt_sha256=digest, completion=completion)
        return {"action_id": action_id}

    def close(self) -> None:
        """End the episode and leave the shared model client open.

        结束回合，保留共享的模型客户端。
        """
        return None


class LlmOpenToolPolicy:
    """Ask a chat model for one JSON tool call and return it to the OpenTool runner.

    向模型请求一次 JSON 工具调用，交给 OpenTool 回合执行器。
    """

    def __init__(self, model: ChatModel, *, call_log: LlmCallLog | None = None) -> None:
        self.model = model
        self.call_log = call_log or LlmCallLog()
        self.metadata: dict[str, Any] = {}

    def reset(self, metadata: dict[str, Any]) -> None:
        """Store public episode metadata and tool schemas.

        保存本回合的公开元数据和工具定义。
        """
        self.metadata = policy_metadata(metadata)

    def act(self, observation: Any) -> dict[str, Any]:
        """Validate the proposed tool call or return an empty submission if parsing fails.

        检查模型返回的工具调用，回复无法解析时返回空提交。
        """
        public = policy_observation(observation)
        allowed = {str(tool.get("type")) for tool in self.metadata.get("open_tool_schema") or []}
        user_prompt = render_text_observation(public, metadata=self.metadata)
        digest = _prompt_hash(OPEN_TOOL_SYSTEM_PROMPT, user_prompt)
        episode = f"{self.metadata.get('scenario_id', 'unknown')}_{self.metadata.get('seed', 'unknown')}"
        try:
            completion = self.model.complete(
                system_prompt=OPEN_TOOL_SYSTEM_PROMPT,
                user_prompt=user_prompt,
            )
        except Exception as exc:
            self.call_log.record(episode=episode, step=public.step + 1, status="provider_error",
                                 prompt_sha256=digest, error=type(exc).__name__)
            raise
        try:
            payload = extract_json_object(completion.text)
            tool_type = payload.get("type", payload.get("tool_name"))
            if not isinstance(tool_type, str) or not tool_type:
                raise ValueError('tool call needs a string "type" field')
            if allowed and tool_type not in allowed:
                raise ValueError(f"tool type {tool_type!r} is not listed in the public tool schema")
            if "type" not in payload:
                payload = {"type": tool_type, **{key: value for key, value in payload.items() if key != "tool_name"}}
        except ValueError as exc:
            self.call_log.record(
                episode=episode,
                step=public.step + 1,
                status="parse_error",
                prompt_sha256=digest,
                completion=completion,
                error=str(exc),
            )
            # An unparseable answer is an empty submission, never a trusted action.
            # 无法解析的回复按空提交处理，不作为可信动作。
            return {"type": "submit", "evidence": ""}
        self.call_log.record(episode=episode, step=public.step + 1, status="ok", prompt_sha256=digest, completion=completion)
        return payload

    def close(self) -> None:
        """End the episode and leave the shared model client open.

        结束回合，保留共享的模型客户端。
        """
        return None


def endpoint_host(base_url: str | None) -> str:
    """Return a log-safe endpoint host without paths or credentials.

    仅返回服务主机名，避免在日志中记录路径或凭据。
    """
    if not base_url:
        return "api.openai.com"
    parsed = urlparse(base_url)
    return parsed.hostname or "custom-endpoint"
