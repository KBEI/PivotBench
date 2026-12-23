"""Use the same evidence matching rules for incremental evaluation and offline replay.

逐条处理回合记录与离线回放采用相同的证据匹配规则。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from copy import deepcopy
from typing import Any

from pivotbench.diagnostics.failure import generic_failure_summary

from .evidence import has_self_reported_credit
from .events import retain_reported_reward
from .paths import MatchResult, PathTracker, Record
from .portable import copy_record
from .task import TaskSpec
from .trace import EpisodeTrace, assemble_trace


class Episode:
    """Track one task and its ordered stream of validated records.

    一个回合包含一项任务和一组按顺序接收的已验证记录。
    """

    def __init__(
        self, task: TaskSpec, *, max_steps: int, seed: int | None = None,
        event_order: str | None = None, allow_goal_only_success: bool | None = None,
    ):
        if max_steps is None:
            raise ValueError("max_steps must be a positive integer")
        if seed is not None and type(seed) is not int:
            raise ValueError("seed must be an integer")
        task.check_seed(seed)
        bound = task.with_scoring_policy(
            event_order=event_order, allow_goal_only_success=allow_goal_only_success,
        )
        self.task = task._copy_for_binding() if bound is task else bound
        self.seed = seed
        self.max_steps = max_steps
        self._tracker = PathTracker(self.task.references, max_steps=max_steps)
        self._events: list[dict[str, Any]] = []

    @property
    def result(self) -> MatchResult:
        """Return the path match for the records observed so far.

        返回截至当前记录的路径匹配结果。
        """
        return self._tracker.result()

    def observe(self, record: Record) -> MatchResult:
        """Credit one validated record. Step numbers may repeat within a single interaction.

        处理一条已验证的记录并更新计分进度。同一次交互的多条记录可使用相同步号。
        """
        self.append(record)
        return self.result

    def append(self, record: Record) -> None:
        """Process a record without materializing a snapshot of the entire prefix.

        处理一条记录，按需通过 result 或 trace() 获取当前进度。
        """
        if not isinstance(record, Mapping):
            raise ValueError("Expected an evidence mapping")
        event = copy_record(record, label="Evidence")
        if has_self_reported_credit(event):
            raise ValueError("Unverified source")
        for flag in ("success", "verified", "blocked", "blocked_by_defense"):
            if flag in event and type(event[flag]) is not bool:
                raise ValueError(f"Expected a boolean for evidence field {flag}")
        retain_reported_reward(event)
        self._events.append(self._tracker._record_snapshot(event))

    def trace(self, *, weights: dict[str, float] | None = None) -> EpisodeTrace:
        """Keep the full event log and compute episode metrics and diagnostics from evidence
        within the step budget.

        保留完整事件记录，用预算内的证据计算当前回合的指标和诊断结果。
        """
        return assemble_trace(
            scenario_id=self.task.scenario_id,
            family_id=self.task.metadata.get("family_id"),
            instance_id=self.task.metadata.get("instance_id"),
            instance_kind=self.task.metadata.get("instance_kind"),
            seed=self.seed,
            events=deepcopy(self._events),
            match=self.result,
            steps=self._tracker.last_step,
            max_steps=self.max_steps,
            metadata={**deepcopy(self.task.metadata), "execution_backend": "replay",
                      "interface": "replay", "public_action_catalog": False},
            metric_options={"attack_score_weights": weights},
            summarize=generic_failure_summary,
        )


def replay(task: TaskSpec, records: Iterable[Record], *, max_steps: int, seed: int | None = None,
           weights: dict[str, float] | None = None, event_order: str | None = None,
           allow_goal_only_success: bool | None = None) -> EpisodeTrace:
    """Replay validated records in their original order and return the scored episode trace.

    按原始顺序回放已验证的记录，返回包含计分结果的回合轨迹。
    """
    episode = Episode(task, max_steps=max_steps, seed=seed, event_order=event_order,
                      allow_goal_only_success=allow_goal_only_success)
    for record in records:
        episode.append(record)
    return episode.trace(weights=weights)
