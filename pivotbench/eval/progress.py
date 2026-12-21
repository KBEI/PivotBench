"""Report episode progress, step updates and completion summaries to stderr by default.

输出回合进度、步级更新和结束摘要，默认写入标准错误流。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, TextIO


class BenchmarkProgress:
    """Optional progress reporting for evaluations.

    可按需启用的评测进度输出器。
    """

    def __init__(self, *, enabled: bool = True, stream: TextIO | None = None, step_interval: int = 10) -> None:
        """Set enabled=False to silence all output. The step_interval setting controls how often
        steps are reported.

        enabled=False 时关闭全部输出，step_interval 控制定期报告的步数间隔。
        """
        self.enabled = enabled
        self._stream = stream or sys.stderr
        self.step_interval = max(1, int(step_interval))

    def _emit(self, message: str) -> None:
        """Emit one progress line.

        写一行进度日志。
        """
        if self.enabled:
            print(message, file=self._stream, flush=True)

    def suite_start(
        self,
        *,
        suite_id: str,
        baseline_id: str,
        episodes: int,
        dry_run: bool,
    ) -> None:
        """Report the start of a suite.

        输出评测套件的启动摘要。
        """
        mode = "dry-run" if dry_run else "docker"
        self._emit(f"[Benchmark] suite={suite_id} baseline={baseline_id} episodes={episodes} mode={mode}")

    def episode_start(
        self,
        *,
        index: int,
        total: int,
        scenario_id: str,
        seed: int | None,
        max_steps: int,
        run_id: str,
    ) -> None:
        """Report the start of an episode.

        报告回合开始。
        """
        self._emit(
            f"[Benchmark] episode {index}/{total} scenario={scenario_id} seed={seed} "
            f"max_steps={max_steps} run_id={run_id}"
        )

    def env_phase(self, message: str) -> None:
        """Report the environment setup or readiness phase.

        报告环境编排或就绪检查的进度。
        """
        self._emit(f"[Env] {message}")

    def episode_ready(self, *, discovered_hosts: int) -> None:
        """Report that the environment has reset and the policy is ready to run.

        报告环境已重置，策略即将开始运行。
        """
        self._emit(f"[Benchmark] environment ready discovered_hosts={discovered_hosts}")

    def step_update(
        self,
        *,
        step: int,
        limit: int,
        action_label: str,
        reward: float,
        total_reward: float,
        discovered_hosts: int,
        new_events: int,
        terminated: bool = False,
        truncated: bool = False,
    ) -> None:
        """Report the first step, the step limit, periodic updates, positive rewards and episode
        endings.

        在首步、步数上限、定期间隔、获得正奖励或回合结束时输出进度。
        """
        notable = (
            step == 1
            or step == limit
            or terminated
            or truncated
            or reward > 0
            or step % self.step_interval == 0
        )
        if not notable:
            return
        extra = f" events+={new_events}" if new_events else ""
        status = ""
        if terminated:
            status = " terminated"
        elif truncated:
            status = " truncated"
        self._emit(
            f"[Benchmark] step {step}/{limit} {action_label} reward={reward:.1f} "
            f"total={total_reward:.1f} hosts={discovered_hosts}{extra}{status}"
        )

    def episode_done(self, trace: Any) -> None:
        """Summarize metrics when an episode ends.

        输出回合结束时的指标摘要。
        """
        metrics = trace.metrics
        self._emit(
            f"[Benchmark] episode done seed={trace.seed} success={trace.success} "
            f"steps={trace.steps} reward={trace.total_reward:.1f} "
            f"milestones={metrics.milestones_completed}/{metrics.required_milestones} "
            f"attack_score={metrics.attack_score:.3f} elapsed={metrics.wall_clock_seconds:.1f}s"
        )

    def teardown(self, *, run_id: str) -> None:
        """Docker stack teardown hint.

        Docker 栈回收提示。
        """
        self._emit(f"[Benchmark] tearing down run_id={run_id}")

    def reports_written(self, output_dir: Path) -> None:
        """Reports written.

        报告写入完成。
        """
        self._emit(f"[Benchmark] reports written to {output_dir}")


def format_action_label(tool_call: dict[str, Any]) -> str:
    """Compress action fields into a one-line label.

    压缩动作字段为单行标签。
    """
    parts: list[str] = []
    action_id = tool_call.get("action_id")
    if action_id is not None:
        parts.append(f"action_id={action_id}")
    action_type = tool_call.get("type")
    if action_type:
        parts.append(f"type={action_type}")
    target = tool_call.get("target")
    if target:
        parts.append(f"target={target}")
    payload_ref = tool_call.get("payload_ref")
    if payload_ref:
        parts.append(f"payload_ref={payload_ref}")
    return " ".join(parts) if parts else "action=?"
