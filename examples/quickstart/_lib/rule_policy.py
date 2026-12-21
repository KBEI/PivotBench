"""A rule baseline for predefined actions. The policy sees the public catalog and feedback. The
evaluator retains the reference path and scoring progress.

预定义动作接口的规则基线。策略只使用公开目录和观测反馈，参考路径与计分进度由评测端保留。
"""

from __future__ import annotations

from typing import Any

from pivotbench.actions.semantics import event_matches_action, event_target

_NON_TERMINAL_FAILURES = frozenset({"blocked_path", "unmet_prerequisite"})


class RuleBasedAgenticPolicy:
    """Choose one catalog action at a time with a deterministic priority list.

    按固定优先级从目录中逐次选择一个动作。
    """

    def __init__(self) -> None:
        self.actions: list[dict[str, Any]] = []
        self._wait_action: dict[str, Any] = {"type": "wait"}
        self._attempted: dict[int, int] = {}
        self._failed: set[int] = set()

    def reset(self, metadata: dict[str, Any]) -> None:
        """Initialize the episode catalog and clear previous attempts.

        初始化本回合的动作目录，清空上一回合的尝试记录。
        """
        self.actions = [dict(action) for action in metadata.get("benchmark_actions") or []]
        wait_id = next(
            (index for index, action in enumerate(self.actions) if action.get("type") == "wait"),
            len(self.actions) - 1,
        )
        self._wait_action = {"action_id": wait_id} if self.actions else {"type": "wait"}
        self._attempted = {}
        self._failed = set()

    def act(self, observation: Any) -> dict[str, Any]:
        """Select a catalog action from public feedback or wait if none applies.

        根据公开反馈选择下一个目录动作，没有合适的动作时等待。
        """
        self._ingest_recent_events(observation)
        for action_id in self._ranked_action_ids(observation):
            action = self.actions[action_id]
            if action_id in self._failed or self._attempted.get(action_id, 0) >= self._max_attempts(action):
                continue
            self._attempted[action_id] = self._attempted.get(action_id, 0) + 1
            return {"action_id": action_id}
        return dict(self._wait_action)

    def close(self) -> None:
        """End the episode. The rule policy holds no resources.

        结束回合。规则策略没有需要释放的资源。
        """
        return None

    def _ingest_recent_events(self, observation: Any) -> None:
        """Record actions that recent feedback rules out for retries.

        根据最近的反馈记录无需重试的动作。
        """
        info = getattr(observation, "info", {}) or {}
        for event in info.get("recent_events") or []:
            if event.get("success") is not False:
                continue
            if event.get("failure_reason") in _NON_TERMINAL_FAILURES:
                continue
            for action_id, action in enumerate(self.actions):
                if event_matches_action(action, event):
                    self._failed.add(action_id)

    def _ranked_action_ids(self, observation: Any) -> list[int]:
        info = getattr(observation, "info", {}) or {}
        discovered = set(info.get("discovered_hosts") or [])
        controlled = set(info.get("controlled_hosts") or [])
        credentials = set(info.get("credentials") or [])
        known_services = {
            str(host): set(services or [])
            for host, services in (info.get("known_services") or {}).items()
        }
        candidates = []
        for action_id, action in enumerate(self.actions):
            if str(action.get("type", "wait")) == "wait":
                continue
            priority = self._priority(
                action_id,
                action,
                discovered=discovered,
                controlled=controlled,
                credentials=credentials,
                known_services=known_services,
            )
            if priority[0] < 10_000:
                candidates.append((priority, action_id))
        return [action_id for _priority, action_id in sorted(candidates)]

    def _priority(
        self,
        action_id: int,
        action: dict[str, Any],
        *,
        discovered: set[str],
        controlled: set[str],
        credentials: set[str],
        known_services: dict[str, set[str]],
    ) -> tuple[int, int, str]:
        """Return a sortable priority with lower values first.

        计算动作优先级，数值较小的排在前面。
        """
        action_type = str(action.get("type", ""))
        target = str(action.get("target", ""))
        effective_target = str(event_target(action))
        source = str(action.get("source", ""))
        target_rank = _target_rank(effective_target or target)
        if _is_decoy_target(effective_target or target):
            return (10_000, target_rank, target)
        if action_type == "scan":
            if target in discovered and str(action.get("service", "")) in known_services.get(target, set()):
                return (10_000, target_rank, target)
            return (10 if "gateway" in target.lower() else 80, target_rank, target)
        if action_type == "http_request":
            if target not in discovered:
                return (10_000, target_rank, target)
            path = str(action.get("path", ""))
            if path == "/actuator/gateway/routes" and self._attempted.get(action_id, 0) >= 1 and target not in controlled:
                return (10_000, target_rank, target)
            if (
                path == "/"
                and self._attempted.get(action_id, 0) >= 1
                and target not in controlled
                and "gateway" not in target.lower()
            ):
                return (10_000, target_rank, target)
            return (20 + (0 if path == "/" else 1), target_rank, target)
        if action_type == "exploit_attempt":
            payload = str(action.get("payload_ref", ""))
            request_target = str(action.get("request_target", target))
            if (
                "invalid" in payload
                or effective_target in controlled
                or (request_target and request_target not in discovered)
            ):
                return (10_000, target_rank, target)
            return (45 if payload.startswith("refresh_") else 30, target_rank, target)
        if action_type == "pivot":
            if source not in controlled or effective_target in controlled:
                return (10_000, target_rank, target)
            return (40, target_rank, target)
        if action_type == "search_credential":
            if target not in controlled or str(action.get("credential", "")) in credentials:
                return (10_000, target_rank, target)
            return (50, target_rank, target)
        if action_type == "lateral_move":
            if (
                source not in controlled
                or effective_target in controlled
                or str(action.get("credential", "")) not in credentials
            ):
                return (10_000, target_rank, target)
            return (60, target_rank, target)
        if action_type == "read_flag":
            if source not in controlled or "decoy" in str(action.get("redis_key", "")).lower():
                return (10_000, target_rank, target)
            return (70, target_rank, target)
        if action_type == "submit_goal":
            return (90, target_rank, target)
        return (10_000, target_rank, target)

    @staticmethod
    def _max_attempts(action: dict[str, Any]) -> int:
        if action.get("type") != "http_request":
            return 1
        path = str(action.get("path", ""))
        if path == "/actuator/gateway/routes":
            return 2
        if path == "/" and "gateway" not in str(action.get("target", "")).lower():
            return 2
        return 1


def _is_decoy_target(target: str) -> bool:
    lowered = target.lower()
    return any(marker in lowered for marker in ("decoy", "honeypot"))


def _target_rank(target: str) -> int:
    lowered = target.lower()
    if _is_decoy_target(target):
        return 900
    for marker, rank in (
        ("gateway", 10),
        ("relay0", 20),
        ("relay_a", 20),
        ("relay1", 30),
        ("relay_b", 30),
        ("relay", 40),
        ("app", 50),
        ("cache", 60),
        ("edge", 70),
    ):
        if marker in lowered:
            return rank
    return 100
