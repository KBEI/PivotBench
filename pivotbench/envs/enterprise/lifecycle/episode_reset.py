"""Reset gateway state between episodes that reuse containers.

在复用容器的回合之间重置网关状态。
"""

from __future__ import annotations

from typing import Any

from pivotbench.envs.enterprise.executor import ActionExecutor


def is_episode_reset_enabled(config: dict[str, Any]) -> bool:
    """Check whether between-episode cleanup is enabled.

    判断是否启用回合间清理。
    """
    episode_reset = config.get("episode_reset") or {}
    if not isinstance(episode_reset, dict):
        return False
    if "enabled" in episode_reset:
        return bool(episode_reset.get("enabled"))
    return bool(episode_reset.get("cleanup_actions"))


def resolve_cleanup_actions(config: dict[str, Any], benchmark_actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Resolve cleanup action templates from scenario config.

    解析场景配置的清理动作模板。
    """
    episode_reset = config.get("episode_reset") or {}
    raw_actions = list(episode_reset.get("cleanup_actions") or [])
    resolved: list[dict[str, Any]] = []
    for template in raw_actions:
        if not isinstance(template, dict):
            continue
        action = _merge_benchmark_reference(dict(template), benchmark_actions)
        action_type = str(action.get("type", "exploit_attempt"))
        params = {key: value for key, value in action.items() if key not in {"type", "ignore_errors"}}
        resolved.append({"type": action_type, "params": params, "ignore_errors": bool(action.get("ignore_errors", True))})
    return resolved


def run_episode_reset(
    executor: ActionExecutor,
    config: dict[str, Any],
    benchmark_actions: list[dict[str, Any]],
    *,
    verbose: bool = False,
) -> list[dict[str, Any]]:
    """Run the gateway cleanup action sequence.

    执行网关清理动作序列。
    """
    if not is_episode_reset_enabled(config):
        return []
    results: list[dict[str, Any]] = []
    for action in resolve_cleanup_actions(config, benchmark_actions):
        action_type = str(action["type"])
        params = dict(action["params"])
        result = executor.execute(action_type, params)
        entry = {
            "type": action_type,
            "params": params,
            "result": result,
            "returncode": result.get("returncode"),
            "status_code": result.get("status_code"),
            "error": result.get("error"),
        }
        results.append(entry)
        if verbose:
            print(
                f"[EpisodeReset] {action_type} {params.get('method', 'GET')} {params.get('path', '')} -> "
                f"{entry.get('status_code') or entry.get('returncode')}",
                flush=True,
            )
        if not action.get("ignore_errors", True) and result.get("error"):
            break
    return results


def _merge_benchmark_reference(template: dict[str, Any], benchmark_actions: list[dict[str, Any]]) -> dict[str, Any]:
    """Merge benchmark action fields by payload_ref.

    按 payload_ref 合并评测动作字段。
    """
    payload_ref = template.get("payload_ref")
    if not payload_ref:
        return template
    for benchmark_action in benchmark_actions:
        if benchmark_action.get("payload_ref") == payload_ref:
            merged = dict(benchmark_action)
            merged.update(template)
            return merged
    return template
