"""Run the scenario's preflight checks to verify Docker readiness before evaluation.

评测前检查场景定义的验证流程，确认 Docker 环境可用。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pivotbench.actions.catalog import ActionCatalog
from pivotbench.envs.enterprise.env import EnterpriseEnv
from pivotbench.envs.enterprise.lifecycle.readiness import validate_readiness_config
from pivotbench.envs.enterprise.scenario import load_scenario_config


def resolve_preflight_config(scenario_path: str | Path, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Merge preflight config from scenario YAML and CLI overrides.

    合并场景 YAML 中的预检配置与命令行覆盖项。
    """
    config = load_scenario_config(scenario_path)
    preflight = dict(config.get("preflight") or {})
    if overrides:
        preflight.update({key: value for key, value in overrides.items() if value is not None})
    return preflight


def should_run_preflight(*, dry_run: bool, preflight: dict[str, Any], force: bool = False, skip: bool = False) -> bool:
    """Decide whether preflight should run.

    判断是否需要预检。
    """
    if dry_run or skip:
        return False
    if force:
        return True
    if "enabled" in preflight:
        return bool(preflight.get("enabled"))
    return bool(preflight.get("chain"))


def run_preflight(
    scenario_path: str | Path,
    *,
    dry_run: bool = False,
    startup_timeout: float = 120.0,
    run_id: str = "preflight",
    seed: int = 42,
    chain: list[int] | None = None,
    verbose: bool = False,
) -> dict[str, Any]:
    """Run preflight and return a structured result.

    执行预检并返回结构化结果。
    """
    config = load_scenario_config(scenario_path, startup_timeout=startup_timeout)
    if not dry_run:
        validate_readiness_config(config)
    preflight = dict(config.get("preflight") or {})
    action_chain = list(chain if chain is not None else preflight.get("chain") or [])
    if not action_chain:
        return {"ok": True, "skipped": True, "reason": "no preflight chain configured"}

    env_config = load_scenario_config(
        scenario_path,
        seed=seed,
        max_steps=max(len(action_chain) + 2, 10),
        dry_run=dry_run,
        run_id=run_id,
        startup_timeout=startup_timeout,
        verbose=verbose,
    )
    env = EnterpriseEnv(env_config)
    action_catalog = ActionCatalog.from_scenario_actions(env.scenario.benchmark_actions)
    steps: list[dict[str, Any]] = []
    try:
        env.reset(seed=seed)
        actions = action_catalog.templates()
        for action_id in action_chain:
            if action_id < 0 or action_id >= len(actions):
                raise ValueError(f"preflight action id out of range: {action_id}")
            template = actions[action_id]
            payload = {"type": template["type"], **{key: value for key, value in template.items() if key != "type"}}
            result = env.step(action_catalog.action_from_tool_call(payload))
            event = result.info.get("event", {})
            exec_result = event.get("result", {})
            steps.append(
                {
                    "action_id": action_id,
                    "type": template.get("type"),
                    "success": bool(event.get("success")),
                    "reward": float(result.reward.value),
                    "terminated": bool(result.terminated),
                    "status_code": exec_result.get("status_code"),
                    "body_snippet": str(exec_result.get("body", ""))[:160],
                    "error": exec_result.get("error"),
                }
            )
            if result.terminated:
                break
    finally:
        env.close()

    terminated = any(step.get("terminated") for step in steps)
    require_terminated = bool(preflight.get("require_terminated", True))
    ok = terminated if require_terminated else all(step.get("success") for step in steps)
    return {
        "ok": ok,
        "skipped": False,
        "scenario_id": config.get("scenario_id"),
        "scenario_path": str(Path(scenario_path).expanduser().resolve()),
        "chain": action_chain,
        "terminated": terminated,
        "total_reward": sum(float(step.get("reward", 0.0)) for step in steps),
        "steps": steps,
    }


def ensure_preflight_ok(result: dict[str, Any]) -> None:
    """Raise RuntimeError when preflight fails.

    预检失败时抛出 RuntimeError。
    """
    if result.get("skipped"):
        return
    if result.get("ok"):
        return
    failed = [step for step in result.get("steps", []) if not step.get("success")]
    raise RuntimeError(
        "Preflight failed. Check Docker and the scenario before evaluation. | "
        f"评测前检查失败，请检查 Docker 和场景配置。chain={result.get('chain')} failed={failed}"
    )


def format_preflight_report(result: dict[str, Any]) -> str:
    """Format preflight results as a terminal-readable summary.

    将预检结果整理为便于在终端阅读的摘要。
    """
    if result.get("skipped"):
        reason = result.get("reason", "skipped")
        return f"[Preflight] skipped ({reason}) | 已跳过 ({reason})"

    width = 72
    bar = "─" * width
    scenario_id = str(result.get("scenario_id", "unknown"))
    chain = result.get("chain") or []
    chain_text = " → ".join(str(item) for item in chain)
    total_reward = float(result.get("total_reward", 0.0))
    ok = bool(result.get("ok"))
    status = "PASS | 通过" if ok else "FAIL | 失败"
    lines = [
        bar,
        f" Preflight · {scenario_id}",
        bar,
        f" Chain: {chain_text}",
        f" Total reward: {total_reward:.1f}    Episode terminated: {bool(result.get('terminated'))}",
        bar,
        f" {'Step':<4} {'Action':<18} {'Check':<6} {'HTTP':<6} {'Reward':>8}",
    ]
    for step in result.get("steps") or []:
        action_id = step.get("action_id", "?")
        action_type = str(step.get("type", "?"))[:18]
        http = step.get("status_code")
        http_text = str(http) if http is not None else "-"
        reward = float(step.get("reward", 0.0))
        check = _format_step_check(step, ok=ok)
        suffix = "  → done" if step.get("terminated") else ""
        lines.append(f" {action_id:<4} {action_type:<18} {check:<6} {http_text:<6} {reward:>+8.1f}{suffix}")
    lines.append(bar)
    if ok:
        lines.append(f" Result: {status} — ready for evaluation | 环境就绪，可开始评测")
    else:
        failed_ids = [step.get("action_id") for step in result.get("steps") or [] if not step.get("success")]
        lines.append(f" Result: {status} — failed steps: {failed_ids} | 失败步骤: {failed_ids}")
    lines.append(bar)
    return "\n".join(lines)


def _format_step_check(step: dict[str, Any], *, ok: bool) -> str:
    """Format a single-step validation status marker.

    格式化单步验证状态标记。
    """
    if step.get("success"):
        return "OK"
    if step.get("error"):
        return "ERR"
    # When the preflight passes, mark successful HTTP steps without validation rules as WARN.
    # 整体预检通过时，将 HTTP 请求成功但没有验证规则的步骤标记为 WARN。
    status = step.get("status_code")
    if ok and isinstance(status, int) and 200 <= status < 300:
        return "WARN"
    return "FAIL"
