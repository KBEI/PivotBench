"""One-way scoring of validated observations, in suite order or interleaved.

按套件顺序或交错顺序接收已验证的记录并逐条计分。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace

from pivotbench.core.episode import Episode
from pivotbench.core.paths import Record
from pivotbench.core.trace import EpisodeTrace
from pivotbench.suite.core import BenchmarkScenario, BenchmarkSuite
from pivotbench.suite.tasks import TaskLoader, iter_tasks

_Key = tuple[str, int]


@dataclass
class _Run:
    scenario: BenchmarkScenario
    episode: Episode

    def finish(self, weights: dict[str, float]) -> EpisodeTrace:
        return replace(
            self.episode.trace(weights=weights),
            family_id=self.scenario.family_id,
            instance_id=self.scenario.instance_id,
            instance_kind=self.scenario.instance_kind,
        )


def _prepare(suite: BenchmarkSuite, loader: TaskLoader | None) -> dict[_Key, _Run]:
    if suite.interface not in (None, "replay"):
        raise ValueError("Offline evidence requires a standalone replay suite")
    # Resolve all tasks before reading a potentially non-rewindable source.
    # 先解析所有任务，再读取可能无法回退的输入流。
    return {
        (task.scenario_id, seed): _Run(item, Episode(task, seed=seed, max_steps=limit))
        for item, seed, limit, task in iter_tasks(suite, loader)
    }


def evaluate_suite(
    suite: BenchmarkSuite,
    evidence: Callable[[str, int], Iterable[Record]],
    *,
    task_loader: TaskLoader | None = None,
    event_order: str | None = None,
    allow_goal_only_success: bool | None = None,
) -> list[EpisodeTrace]:
    """Evaluate an ordered collection of already validated episodes.

    按套件顺序对已验证的回合记录进行评测。
    """
    suite = suite.with_scoring_policy(event_order=event_order, allow_goal_only_success=allow_goal_only_success)
    runs = _prepare(suite, task_loader)
    weights = dict(suite.attack_score_weights)
    traces = []
    for key in tuple(runs):
        run = runs.pop(key)
        for event in evidence(*key):
            run.episode.append(event)
        traces.append(run.finish(weights))
    return traces


def _unpack(message: Record) -> tuple[_Key, Record | None]:
    if not isinstance(message, Mapping):
        raise ValueError("Expected an event or end object")
    scenario, seed = message.get("scenario_id"), message.get("seed")
    if not isinstance(scenario, str) or not scenario.strip() or type(seed) is not int:
        raise ValueError("Expected a scenario_id string and integer seed")
    fields = {"kind", "scenario_id", "seed"}
    if message.get("kind") == "end" and message.keys() == fields:
        return (scenario, seed), None
    if message.get("kind") == "event" and message.keys() == fields | {"event"}:
        event = message["event"]
        if isinstance(event, Mapping):
            return (scenario, seed), event
    raise ValueError("Expected kind=event with one event object or kind=end without an event")


def evaluate_stream(
    suite: BenchmarkSuite,
    messages: Iterable[Record],
    *,
    task_loader: TaskLoader | None = None,
    event_order: str | None = None,
    allow_goal_only_success: bool | None = None,
) -> list[EpisodeTrace]:
    """Consume interleaved event/end messages. Return final traces in suite order at EOF.

    Each expected (scenario_id, seed) needs exactly one end, including empty episodes.
    The producer owns evidence validation. This consumer never drives the source.

    接收交错的 event 和 end 消息，在输入结束后按套件顺序返回回合轨迹。
    每个预期的场景标识和种子组合都必须恰好有一条 end 消息，空回合也不例外。数据提供方负责验证证据，评测端只读取记录。
    """
    suite = suite.with_scoring_policy(event_order=event_order, allow_goal_only_success=allow_goal_only_success)
    pending = _prepare(suite, task_loader)
    order = tuple(pending)
    weights = dict(suite.attack_score_weights)
    completed = {}
    for number, message in enumerate(messages, 1):
        try:
            key, event = _unpack(message)
            if key in completed:
                raise ValueError(f"Episode already ended: {key}")
            if key not in pending:
                raise ValueError(f"Unexpected episode: {key}")
            if event is None:
                completed[key] = pending.pop(key).finish(weights)
            else:
                pending[key].episode.append(event)
        except ValueError as exc:
            raise ValueError(f"Record {number}: {exc}") from exc
    if pending:
        raise ValueError(f"Missing end for {len(pending)} episode(s), first: {next(iter(pending))}")
    return [completed[key] for key in order]
