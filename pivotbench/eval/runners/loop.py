"""Decision-loop measurements and the shared text policy runner.

决策循环的计量工具和文本策略共用的回合执行器。
"""

from __future__ import annotations

import json
import time
from contextlib import ExitStack
from dataclasses import dataclass
from typing import Any

from pivotbench.core.portable import check_portable
from pivotbench.core.types import Observation
from pivotbench.eval.policy import BenchmarkPolicy
from pivotbench.eval.progress import BenchmarkProgress, format_action_label
from pivotbench.eval.visibility import policy_metadata, policy_observation


class EpisodeMonitor:
    """Measure the decision loop after reset and before releasing resources.

    从重置完成到资源释放前，统计决策循环的运行情况。
    """

    def __init__(self, env: Any, progress: BenchmarkProgress) -> None:
        self.env = env
        self.progress = progress
        self.total_reward = 0.0
        self._event_count = 0
        self._started = time.monotonic()

    def record(self, step: int, label: str, reward: float, terminated: bool, truncated: bool) -> None:
        """Accumulate reward, count new events and report progress for this step.

        累计奖励，记录本步新增事件数并更新回合进度。
        """
        current = len(self.env.events)
        self.total_reward += reward
        self.progress.step_update(
            step=step,
            limit=self.env.max_steps,
            action_label=label,
            reward=reward,
            total_reward=self.total_reward,
            discovered_hosts=len(self.env.discovered_hosts),
            new_events=current - self._event_count,
            terminated=terminated,
            truncated=truncated,
        )
        self._event_count = current

    def elapsed_seconds(self) -> float:
        """Return elapsed seconds since the decision loop began.

        返回决策循环开始后经过的秒数。
        """
        return time.monotonic() - self._started


@dataclass(frozen=True, slots=True)
class PolicyRun:
    """Summary captured before policy and benchmark teardown.

    在关闭策略和评测环境前记录的回合摘要。
    """

    success: bool
    total_reward: float
    token_cost: int
    elapsed_seconds: float


def _estimate_token_cost(observation: Observation, tool_call: dict[str, Any]) -> int:
    """Estimate per-step token cost from the observation and JSON decision.

    根据观测和 JSON 格式的决策估算每步的 token 消耗。
    """
    payload = observation.raw_text + json.dumps(tool_call, ensure_ascii=False, sort_keys=True, allow_nan=False)
    return max(1, len(payload) // 4)


def run_policy_loop(
    benchmark: Any,
    policy: BenchmarkPolicy,
    *,
    observation: Observation,
    context: dict[str, Any],
    progress: BenchmarkProgress,
) -> PolicyRun:
    """Run the shared policy loop for predefined actions and command-line interaction.

    为预定义动作和命令行交互接口运行共用的策略循环。
    """
    env = benchmark.env
    token_cost = 0
    success = False
    with ExitStack() as cleanup:
        cleanup.callback(benchmark.close)
        if getattr(env, "start_containers", False):
            cleanup.callback(progress.teardown, run_id=env.run_id)
        cleanup.callback(policy.close)
        policy.reset(policy_metadata(context))
        token_budget = env.scenario.token_budget
        monitor = EpisodeMonitor(env, progress)
        for step_index in range(1, env.max_steps + 1):
            tool_call = policy.act(policy_observation(observation))
            if not isinstance(tool_call, dict):
                raise TypeError("policy.act() must return a dict containing a JSON action or tool call")
            check_portable(tool_call, "policy.act() result")
            token_cost += _estimate_token_cost(observation, tool_call)
            if token_budget is not None and token_cost > token_budget:
                success = False
                break
            result = benchmark.step(tool_call)
            monitor.record(
                step_index, format_action_label(tool_call), float(result.reward.value),
                result.terminated, result.truncated,
            )
            success = bool(result.info.get("success"))
            observation = result.observation
            if result.terminated or result.truncated:
                break
        return PolicyRun(success, monitor.total_reward, token_cost, monitor.elapsed_seconds())
