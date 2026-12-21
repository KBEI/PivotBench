"""External policy protocol and adapters for Python callbacks, fixed actions and JSONL
subprocesses.

外部策略协议及适配器，支持 Python 回调、固定动作和通过 JSONL 通信的子进程。
"""

from __future__ import annotations

import json
import math
import os
import subprocess
from concurrent.futures import Future, TimeoutError as FutureTimeout
from contextlib import suppress
from pathlib import Path
from threading import Thread
from typing import Any, Callable, Protocol

from pivotbench.eval.renderer import TextObservationRenderer
from pivotbench.eval.visibility import policy_metadata, policy_observation
from pivotbench.core.portable import parse_json
from pivotbench.core.types import Observation


class BenchmarkPolicy(Protocol):
    """Minimal benchmark policy protocol.

    评测策略需要实现的最小接口。
    """

    def reset(self, metadata: dict[str, Any]) -> None:
        """Receive episode metadata.

        接收回合元数据。
        """

    def act(self, observation: Observation) -> dict[str, Any]:
        """Return an action dictionary for the current observation.

        根据观测返回动作字典。
        """

    def close(self) -> None:
        """Release policy resources.

        释放策略占用的资源。
        """


class PythonCallbackPolicy:
    """Python callback policy adapter.

    使用 Python 回调的策略适配器。
    """

    def __init__(
        self,
        callback: Callable[[Observation, dict[str, Any]], dict[str, Any]],
        *,
        on_reset: Callable[[dict[str, Any]], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        """Store callback hooks.

        保存回调函数。
        """
        self.callback = callback
        self.on_reset = on_reset
        self.on_close = on_close
        self.metadata: dict[str, Any] = {}

    def reset(self, metadata: dict[str, Any]) -> None:
        """Store metadata and call the optional reset hook.

        保存元数据，并在提供重置回调时调用它。
        """
        self.metadata = policy_metadata(metadata)
        if self.on_reset is not None:
            self.on_reset(self.metadata)

    def act(self, observation: Observation) -> dict[str, Any]:
        """Invoke the Python callback.

        调用 Python 回调函数。
        """
        return self.callback(policy_observation(observation), self.metadata)

    def close(self) -> None:
        """Call the optional close hook.

        调用可选的关闭回调。
        """
        if self.on_close is not None:
            self.on_close()


class StaticPolicy:
    """Static-action policy for smoke tests and minimal CLI usage.

    用于基本运行检查和最简命令行示例的固定动作策略。
    """

    def __init__(self, action: dict[str, Any] | None = None) -> None:
        """Store the fixed action.

        保存固定动作。
        """
        self.action = action or {"type": "wait"}

    def reset(self, metadata: dict[str, Any]) -> None:
        """A fixed-action policy has no state to reset.

        固定动作策略无需重置状态。
        """
        return None

    def act(self, observation: Observation) -> dict[str, Any]:
        """Return the fixed action.

        返回固定动作。
        """
        return dict(self.action)

    def close(self) -> None:
        """A fixed-action policy holds no resources to release.

        固定动作策略无需释放资源。
        """
        return None


class JsonlCommandPolicy:
    """Exchange JSON lines with a local policy, with a deadline per message.

    与本地策略按行交换 JSON 消息，每条消息单独限时。
    """

    def __init__(
        self,
        command: list[str],
        *,
        cwd: str | Path | None = None,
        text_renderer: TextObservationRenderer | None = None,
        timeout_seconds: float = 60.0,
    ) -> None:
        """Start an external policy process.

        启动外部策略进程。
        """
        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds)
            or timeout_seconds <= 0
        ):
            raise ValueError("timeout_seconds must be a positive finite number")
        self.timeout_seconds = float(timeout_seconds)
        self.metadata: dict[str, Any] = {}
        self.text_renderer = text_renderer or TextObservationRenderer()
        self._closed = False
        self._worker: Thread | None = None
        self._log_reader: Thread | None = None
        self._stderr_tail = b""
        self.process = subprocess.Popen(
            command,
            cwd=Path(cwd).expanduser().resolve() if cwd else None,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        if getattr(self.process, "stderr", None) is not None:
            self._log_reader = Thread(target=self._drain_logs, daemon=True)
            self._log_reader.start()

    @property
    def stderr_tail(self) -> str:
        """Last 8192 bytes of policy diagnostics, kept out of reports and observations.

        保留策略诊断输出末尾的 8192 字节，报告和观测中均不包含这段内容。
        """
        return self._stderr_tail.decode("utf-8", errors="replace")

    def _drain_logs(self) -> None:
        # Read bytes in chunks so long lines or malformed text cannot stall the policy.
        # 分块读取字节，避免超长行或格式错误的文本阻塞策略进程。
        with self.process.stderr as logs:
            while chunk := logs.buffer.read1(8192):
                self._stderr_tail = (self._stderr_tail + chunk)[-8192:]

    def reset(self, metadata: dict[str, Any]) -> None:
        """Send a reset event to the external process.

        向外部进程发送重置事件。
        """
        self.metadata = policy_metadata(metadata)
        self._exchange({"type": "reset", "metadata": self.metadata})

    def act(self, observation: Observation) -> dict[str, Any]:
        """Send an observation and read a JSON tool call.

        发送观测并读取 JSON 格式的工具调用。
        """
        observation = policy_observation(observation)
        line = self._exchange(
            {
                "type": "observation",
                "observation": {
                    "raw_text": observation.raw_text,
                    "step": observation.step,
                    "done": observation.done,
                    "info": observation.info,
                    "text": self.text_renderer.render(
                        observation,
                        benchmark_actions=self.metadata.get("benchmark_actions"),
                        metadata={key: value for key, value in self.metadata.items() if key != "benchmark_actions"},
                    ),
                },
            }
        )
        if not line:
            raise RuntimeError("JSONL policy exited without producing an action")
        data = parse_json(line)
        if not isinstance(data, dict):
            raise RuntimeError("JSONL policy action must be a JSON object")
        return data

    def close(self) -> None:
        """Give the policy a bounded opportunity to process close, then reap it.

        限时等待策略处理关闭请求，随后回收进程。
        """
        if self._closed:
            return
        try:
            if self.process.poll() is None:
                with suppress(OSError, subprocess.TimeoutExpired):
                    self._exchange({"type": "close"})
                    self.process.wait(timeout=min(2.0, self.timeout_seconds))
        finally:
            self._stop()

    def _stop(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        if self._log_reader is not None:
            self._log_reader.join(timeout=1)
        if self._worker is not None:
            self._worker.join(timeout=1)
            if self._worker.is_alive():
                # A descendant may still hold a pipe. Let the worker close it.
                # 子孙进程可能仍持有管道，由工作线程负责关闭。
                return
        self._close_pipes()

    def _close_pipes(self) -> None:
        for stream in (self.process.stdin, self.process.stdout):
            with suppress(OSError):
                stream.close()

    def _exchange(self, payload: dict[str, Any]) -> str | None:
        """Use one deadline for writing a JSONL message and waiting for its reply.

        发送一条 JSONL 消息，写入和等待回复共用同一个超时期限。
        """
        if self._closed:
            raise RuntimeError("JSONL policy is closed")
        kind = payload["type"]
        message = json.dumps(payload, ensure_ascii=False) + "\n"
        response: Future[str | None] = Future()

        # Windows pipes cannot be polled with select(). Bound both the write (the child may stop
        # reading) and the reply with one deadline.
        # Windows 管道不支持 select() 轮询。子进程可能停止读取，因此写入和等待回复共用同一截止时间。
        def transfer() -> None:
            try:
                self.process.stdin.write(message)
                self.process.stdin.flush()
                if kind == "close":
                    self.process.stdin.close()
                response.set_result(self.process.stdout.readline() if kind == "observation" else None)
            except Exception as error:
                response.set_exception(error)
            finally:
                if self._closed:
                    self._close_pipes()

        self._worker = Thread(target=transfer, daemon=True)
        self._worker.start()
        timeout = min(2.0, self.timeout_seconds) if kind == "close" else self.timeout_seconds
        try:
            return response.result(timeout=timeout)
        except FutureTimeout as error:
            self._stop()
            raise TimeoutError(f"JSONL policy {kind} timed out after {timeout:g}s") from error
        except BaseException:
            self._stop()
            raise


CommandPolicy = JsonlCommandPolicy
