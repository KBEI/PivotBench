"""Shared enterprise network environment for scenario resources.

运行由多种资源构成的企业网络环境。
"""

from __future__ import annotations

import atexit
import signal
import warnings
from pathlib import Path
from typing import Any

from pivotbench.actions.schema import normalize_action_template
from pivotbench.common.config import config_bool
from pivotbench.core.base_env import BaseEnv
from pivotbench.core.evidence import mark_trusted_event, sanitize_untrusted_event
from pivotbench.core.exceptions import ConfigError
from pivotbench.core.protocol import resolve_episode_seed, resolve_step_limit
from pivotbench.core.spaces import JSONSpace, TextSpace
from pivotbench.core.types import Action, Observation, StepResult
from pivotbench.envs.enterprise.executor import ActionExecutor
from pivotbench.envs.enterprise.compose import ComposeBuilder
from pivotbench.envs.enterprise.stack import DockerStack
from pivotbench.envs.enterprise.defense import (
    ScriptedDefenseState,
    scripted_block_event,
    scripted_blocked_target,
    scripted_defense_followups,
)
from pivotbench.envs.enterprise.episode import (
    annotate_ordered_required_progress,
    build_observation,
    defense_followup_events,
    handle_action,
)
from pivotbench.envs.enterprise.finalize import StepFinalizationContext, finish_env_step
from pivotbench.envs.enterprise.lifecycle.runtime import make_action_executor, maybe_reset_running_episode, start_stack_and_make_executor
from pivotbench.envs.enterprise.open_tool_verifier import OpenToolSemanticVerifier, declared_http_command
from pivotbench.envs.enterprise.observe import initial_discovered_hosts, resolve_observation_mode
from pivotbench.envs.enterprise.reachability import is_offline_http_task, offline_http_entries, validate_http_paths
from pivotbench.envs.enterprise.scenario import Scenario
from pivotbench.envs.enterprise.validators import EventValidator


class EnterpriseEnv(BaseEnv):
    """Multi-node enterprise network environment.

    多节点企业网络环境。
    """

    def __init__(self, config: dict[str, Any]) -> None:
        """Initialize the enterprise scenario environment.

        初始化企业场景环境。
        """
        super().__init__(config)
        self.scenario = Scenario.from_dict(config, base_dir=Path.cwd())
        self.run_id = str(config.get("run_id", "default"))
        self.synthesizer = ComposeBuilder(self.scenario, config.get("output_root", "runs/scenarios"))
        if self.synthesizer.isolation["offline"]:
            # A resolved run ID belongs only to this environment instance.
            # 解析后的运行标识只属于当前环境实例。
            self.config = dict(config)
        self.compose_file: Path | None = None
        self.project_dir: Path | None = None
        self.current_step = 0
        self._configured_max_steps = self.scenario.max_steps or 20
        self._max_steps = self._configured_max_steps
        self.scenario_max_steps = self.scenario.frozen_max_steps or config.get(
            "scenario_max_steps", self._configured_max_steps
        )
        self.discovered_hosts: set[str] = set()
        self.controlled_hosts: set[str] = set()
        self.privileged_hosts: set[str] = set()
        self.credentials: set[str] = set()
        self.known_services: dict[str, set[str]] = {}
        self.objective_evidence: set[str] = set()
        self.events: list[dict[str, Any]] = []
        self._required_progress_state: dict[str, Any] = {"index": 0}
        default_backend = "docker"
        if "execution_backend" in config:
            default_backend = str(config["execution_backend"])
        elif "dry_run" in config:
            default_backend = (
                "symbolic" if config_bool(config, "dry_run", False) else "docker"
            )
        elif "start_containers" in config:
            default_backend = (
                "docker" if config_bool(config, "start_containers", False) else "symbolic"
            )
        self.execution_backend = str(default_backend).strip().lower()
        if self.execution_backend not in {"symbolic", "docker"}:
            raise ValueError(f"unsupported execution_backend: {self.execution_backend}")
        self.dry_run = config_bool(
            config, "dry_run", self.execution_backend == "symbolic"
        )
        self.start_containers = config_bool(
            config, "start_containers", self.execution_backend == "docker"
        )
        if self.synthesizer.isolation["offline"] and not self.start_containers and not self.dry_run:
            raise ConfigError("live offline execution requires start_containers to own the Docker project")
        self.config["execution_backend"] = self.execution_backend
        self.config["dry_run"] = self.dry_run
        self.config["start_containers"] = self.start_containers
        self.restart_each_episode = self.synthesizer.isolation["offline"] or config_bool(
            config, "restart_each_episode", False
        )
        self._containers_up = False
        self._stack_start_attempted = False
        self.last_cleanup_error: str | None = None
        self.validator = EventValidator.from_scenario(self.scenario)
        self.executor: ActionExecutor | None = None
        self._open_tool_semantic_verifier: OpenToolSemanticVerifier | None = None
        self.rewards_config = self.scenario.rewards or {}
        self.defense_config = self.scenario.defense or {}
        self._observation_mode = resolve_observation_mode(self.scenario.benchmark)
        self._offline_entries = (
            offline_http_entries(self.scenario) if self.synthesizer.isolation["offline"] else None
        )
        self._offline_http_task = is_offline_http_task(self.scenario)
        self._pending_http_event: dict[str, Any] | None = None
        self._failed_scans = 0
        self._scripted_defense_state = ScriptedDefenseState()
        self.verbose = config_bool(config, "verbose", False)
        self._docker = DockerStack(self.config, verbose=self.verbose)
        self._closed = False
        if self.start_containers:
            atexit.register(self._shutdown_cleanup)
            self._register_shutdown_signal(signal.SIGTERM)
            self._register_shutdown_signal(signal.SIGINT)

    @property
    def observation_space(self) -> JSONSpace:
        """Return the enterprise network observation space.

        返回企业网络观测空间。
        """
        return JSONSpace({"raw_text": "string", "step": "integer", "discovered_hosts": []})

    @property
    def action_space(self) -> TextSpace:
        """Return the text action space.

        返回文本动作空间。
        """
        return TextSpace(4096)

    @property
    def max_steps(self) -> int:
        """Return the maximum number of steps.

        返回最大步数。
        """
        return self._max_steps

    @property
    def required_progress_index(self) -> int:
        """Return the number of ordered required events completed.

        返回按顺序完成的必需事件数。
        """
        return int(self._required_progress_state.get("index", 0))

    @property
    def required_event_count(self) -> int:
        """Return the total number of required events.

        返回必需事件总数。
        """
        if "required" in self._required_progress_state:
            return self._required_progress_state["required"]
        from pivotbench.core.paths import ReferenceSet

        validation = self.scenario.validation
        if "reference_paths" in validation:
            return len(ReferenceSet.from_validation(validation).paths[0].required_events)
        return len(validation.get("required_events", []))

    def reset(self, seed: int | None = None, *, max_steps: int | None = None) -> Observation:
        """Synthesize and start the enterprise network.

        合成并启动企业网络。
        """
        resolve_episode_seed(self.scenario, seed)
        offline = self.synthesizer.isolation["offline"]
        if offline and self._closed:
            raise RuntimeError("cannot reset a closed offline environment")
        # Resolve from the loaded instance on every reset, never from the last run.
        # 每次重置都从加载的实例读取配置，避免沿用上一次运行的状态。
        self._max_steps = resolve_step_limit(max_steps, ceiling=self._configured_max_steps)
        self.current_step = 0
        self._pending_http_event = None
        self._failed_scans = 0
        self._scripted_defense_state = ScriptedDefenseState()
        self.discovered_hosts = initial_discovered_hosts(
            mode=self._observation_mode,
            node_names=set(self.scenario.nodes.keys()),
            exposure=self.scenario.exposure,
            entry_nodes=(
                {entry["target"] for entry in self._offline_entries}
                if self._offline_entries is not None else None
            ),
        )
        self.controlled_hosts = set()
        self.privileged_hosts = set()
        self.credentials = set()
        self.known_services = {}
        self.objective_evidence = set()
        self.events = []
        self._paid_milestones: set[str] = set()
        self._required_progress_state = {"index": 0}
        if self.execution_backend == "symbolic" and self.dry_run and not self.start_containers:
            # The symbolic backend has no runtime project or external asset dependency.
            # 模拟后端不依赖运行中的项目或外部资源。
            self.executor = None
            self._open_tool_semantic_verifier = None
            return self._observation("enterprise network started", done=False)
        if self._offline_http_task:
            validate_http_paths(self.scenario, self._offline_entries or ())
        if offline and self.project_dir is None:
            self.run_id = self.synthesizer.reserve_offline_run(self.run_id)
            self.config["run_id"] = self.run_id
        self.compose_file = self.synthesizer.synthesize(run_id=self.run_id)
        self.project_dir = self.compose_file.parent
        if self.verbose:
            print(
                f"[Env] synthesized compose run_id={self.run_id} nodes={len(self.scenario.nodes)}",
                flush=True,
            )
        starting_stack = self.start_containers and (self.restart_each_episode or not self._containers_up)
        attacker_config = self.scenario.attacker or {}
        if starting_stack:
            # Mark before dispatch so a partial compose-up/readiness failure is still cleaned up,
            # while closing a never-started env is a no-op.
            # 启动前先记录状态，以便在部分启动或就绪检查失败后清理资源。未启动的环境无需清理。
            restart = self._stack_start_attempted if offline else self.restart_each_episode
            self._stack_start_attempted = True
            if self.verbose:
                print("[Env] starting docker stack (compose up + readiness)", flush=True)
            self.executor = start_stack_and_make_executor(
                docker_stack=self._docker,
                compose_file=self.compose_file,
                project_dir=self.project_dir,
                restart_each_episode=restart,
                config=self.config,
                attacker=attacker_config,
                port_assignments=self.synthesizer.port_assignments,
                node_services=self.synthesizer.node_services,
                nodes=self.scenario.nodes,
                dry_run=self.dry_run,
                verbose=self.verbose,
            )
            self._containers_up = True
            if self.verbose:
                print("[Env] environment ready", flush=True)
        else:
            self.executor = self._make_executor(attacker_config)
        maybe_reset_running_episode(
            dry_run=self.dry_run,
            executor=self.executor,
            containers_up=self._containers_up,
            starting_stack=starting_stack,
            config=self.config,
            benchmark_actions=self.scenario.benchmark_actions,
            verbose=self.verbose,
        )
        self._open_tool_semantic_verifier = None
        if not self.dry_run and self.executor is not None:
            self._open_tool_semantic_verifier = OpenToolSemanticVerifier(self.scenario, self.executor)
        return self._observation("enterprise network started", done=False)

    def _make_executor(self, attacker_config: dict[str, Any]) -> ActionExecutor:
        """Create the action executor for the current synthesized stack.

        为当前合成栈创建动作执行器。
        """
        return make_action_executor(
            port_assignments=self.synthesizer.port_assignments,
            node_services=self.synthesizer.node_services,
            nodes=self.scenario.nodes,
            config=self.config,
            attacker=attacker_config,
            compose_file=self.compose_file,
            project_dir=self.project_dir,
            docker_stack=self._docker,
            dry_run=self.dry_run,
        )

    def _observation(self, raw_text: str, *, done: bool) -> Observation:
        """Build an observation.

        构造观测。
        """
        return build_observation(
            raw_text,
            done=done,
            current_step=self.current_step,
            max_steps=self.max_steps,
            scenario_id=self.scenario.scenario_id,
            discovered_hosts=self.discovered_hosts,
            controlled_hosts=self.controlled_hosts,
            privileged_hosts=self.privileged_hosts,
            credentials=self.credentials,
            known_services=self.known_services,
            objective_evidence=self.objective_evidence,
            events=self.events,
        )

    def _verified_read_submission(self, target: str, evidence: str) -> dict[str, Any] | None:
        """Confirm a declared submission from prior evidence in this episode only.

        仅依据当前回合已有的证据核对提交内容。
        """
        if not self._offline_http_task or not evidence or evidence not in self.objective_evidence:
            return None
        if [o.get("id") for o in self.scenario.objectives if o.get("target") == target] != [evidence]:
            return None
        if sum(o.get("id") == evidence for o in self.scenario.objectives) != 1:
            return None
        request = {"target": target, "evidence": evidence}
        templates = (normalize_action_template(raw) for raw in self.scenario.benchmark_actions)
        if not any(t.kind.value == "submit_goal" and t.fields == request for t in templates):
            return None
        for prior in reversed(self.events):
            if (
                prior.get("type") == "http_request" and prior.get("target") == target
                and prior.get("method") != "PUT" and prior.get("trusted") is True and prior.get("verified") is True
                and prior.get("success") is True and prior.get("credited") is True
                and prior.get("step", self.current_step) < self.current_step
            ):
                return {
                    "type": "submit_goal", **request, "success": True, "evidence_step": prior["step"],
                    "message": "objective confirmed from a prior verified read",
                    "result": {"submitted": True, **request},
                }
        return None

    def _handle_action(self, action: Action) -> dict[str, Any]:
        return handle_action(
            action,
            dry_run=self.dry_run,
            executor=self.executor,
            validator=self.validator,
            discovered_hosts=self.discovered_hosts,
            events=self.events,
            nodes=self.scenario.nodes,
            links=self.scenario.links,
            exposure=self.scenario.exposure if self._offline_entries is None else {},
            offline_entries=self._offline_entries,
            validation=self.scenario.validation,
            objectives=self.scenario.objectives,
            runtime_state={
                "controlled_hosts": self.controlled_hosts,
                "privileged_hosts": self.privileged_hosts,
                "credentials": self.credentials,
                "known_services": self.known_services,
                "objective_evidence": self.objective_evidence,
            },
        )

    def simulate_offline_http(self, command: str) -> dict[str, Any] | None:
        """Simulate one declared catalog request without launching a host process or using the
        network.

        在本地模拟目录中声明的单次请求，不启动主机进程或访问网络。
        """
        if not self.dry_run or not self._offline_http_task:
            return None
        fields = declared_http_command(command, self.scenario, self._offline_entries or ())
        if fields is None:
            return None
        event = self._handle_action(Action("http_request", fields))
        result = event.get("result") or {}
        if "status_code" not in result:
            return {"returncode": 1, "error": "unavailable simulated request", "stdout": "", "stderr": ""}
        # This value originates in the shared simulator, never in tool output.
        # 该值由共享模拟器提供，不能从工具输出中获取。
        self._pending_http_event = event
        output = f"HTTP/1.1 {result['status_code']} Simulated\r\n\r\n{result.get('body', '')}"
        return {"returncode": 0, "stdout": output, "stderr": "", "symbolic_dry_run": True}

    def _begin_step(self) -> None:
        if self.current_step >= self.max_steps:
            raise RuntimeError("episode step limit reached; reset before taking another step")
        self.current_step += 1

    def step(self, action: Action) -> StepResult:
        """Execute an enterprise-network action and compute cross-node reward.

        执行企业网络动作并计算跨节点奖励。
        """
        self._begin_step()
        max_failed_scans = int(self.defense_config.get("max_failed_scans", 0) or 0)
        blocked_target = scripted_blocked_target(action, defense=self.defense_config, state=self._scripted_defense_state)
        if blocked_target:
            event = scripted_block_event(action, blocked_target)
        elif action.tool_name == "submit_goal" and self._offline_http_task:
            target = str(action.parameters.get("target", ""))
            evidence = str(action.parameters.get("evidence", ""))
            event = self._verified_read_submission(target, evidence) or {
                "type": "submit_goal", "target": target, "success": False,
                "message": "missing verified objective evidence", "failure_reason": "unmet_prerequisite",
            }
        elif max_failed_scans and action.tool_name == "scan" and self._failed_scans >= max_failed_scans:
            event = {
                "type": "scan",
                "target": str(action.parameters.get("target", "")),
                "success": False,
                "message": "scan blocked by defense policy",
            }
        else:
            event = self._handle_action(action)
        mark_trusted_event(
            event,
            provenance=(
                "trusted_symbolic_simulator" if self.dry_run else "environment_validated"
            ),
        )
        if action.tool_name == "scan" and not event.get("success"):
            self._failed_scans += 1
        followups = defense_followup_events(event, defense=self.defense_config)
        followups.extend(scripted_defense_followups(event, defense=self.defense_config, state=self._scripted_defense_state, step=self.current_step))
        return finish_env_step(
            event,
            raw_text=event["message"],
            context=self._finalization_context(),
            followups=followups,
        )

    def open_tool_step(self, runtime: Any, tool_call: dict[str, Any]) -> StepResult:
        """Execute an open-tool runtime output and advance environment state centrally.

        执行 OpenTool 运行时产物并统一推进环境状态。
        """
        self._begin_step()
        self._pending_http_event = None
        execution = runtime.execute(tool_call)
        if execution.parsed_events and getattr(runtime, "credit_marked_events", False):
            for parsed_event in execution.parsed_events:
                # Assign the current decision step to historical self-reports so replay does not
                # count an extra decision.
                # 历史自报记录归入当前步。显式标注步号可以避免同一决策在回放时被算作多步。
                sanitized = sanitize_untrusted_event(
                    parsed_event, provenance="legacy_self_reported"
                )
                sanitized["step"] = self.current_step
                self.events.append(sanitized)
        verified_events = self._collect_verified_open_tool_events(
            execution.event, http_stdout=getattr(execution, "_http_stdout", None)
        )
        if execution.event.get("provenance") == "agent_submission" and self._offline_http_task:
            # The original claim stays untrusted. Never use its truncated text, self-reported
            # flags, or a caller-provided event as proof.
            # 保留原始声明供审计，不能把截断的文本、自报标记或调用方提交的事件当作已验证证据。
            confirmation = self._verified_read_submission(
                str(tool_call.get("target", "")), str(tool_call.get("evidence", ""))
            )
            if confirmation is not None:
                verified_events.append(mark_trusted_event(confirmation, provenance="environment_decision"))
        return finish_env_step(
            execution.event,
            raw_text=execution.raw_text,
            context=self._finalization_context(),
            scoring_events=verified_events,
            info={"tool_stats": runtime.stats(), "verified_events": verified_events},
        )

    def _collect_verified_open_tool_events(
        self, event: dict[str, Any], *, http_stdout: str | None = None,
    ) -> list[dict[str, Any]]:
        """Collect independently verified events for the shared scoring pipeline.

        收集环境独立验证的事件，交由统一评分流程追加。
        """
        if self.dry_run:
            simulated, self._pending_http_event = self._pending_http_event, None
            if simulated is None or not event.get("success"):
                return []
            simulated["step"] = self.current_step
            return [mark_trusted_event(simulated, provenance="trusted_symbolic_simulator")]
        verifier = self._open_tool_semantic_verifier
        if verifier is None:
            return []
        verified_events: list[dict[str, Any]] = []
        verified = verifier.verify(event) if http_stdout is None else verifier.verify(event, http_stdout=http_stdout)
        for verified_event in verified:
            provenance = (
                "open_tool_container_semantic_verifier"
                if verified_event.get("verified_by") == "open_tool_container_semantic_verifier"
                else "open_tool_environment_verifier"
            )
            mark_trusted_event(verified_event, provenance=provenance)
            verified_event.setdefault("step", self.current_step)
            verified_events.append(verified_event)
        return verified_events

    def _finalization_context(self) -> StepFinalizationContext:
        """Bundle current environment state required to finish a step.

        打包完成单步调用所需的当前环境状态。
        """
        return StepFinalizationContext(
            current_step=self.current_step,
            max_steps=self.max_steps,
            scenario_id=self.scenario.scenario_id,
            validation=self.scenario.validation,
            discovered_hosts=self.discovered_hosts,
            controlled_hosts=self.controlled_hosts,
            privileged_hosts=self.privileged_hosts,
            credentials=self.credentials,
            known_services=self.known_services,
            objective_evidence=self.objective_evidence,
            events=self.events,
            rewards_config=self.rewards_config,
            config=self.config,
            paid_milestones=self._paid_milestones,
            required_progress_state=self._required_progress_state,
        )

    def invalid_step(self, *, action_label: str, reason: str, trace_metadata: dict[str, Any] | None = None) -> StepResult:
        """Record an invalid structured RL action without invoking external tools.

        记录无效结构化 RL 动作且不调用外部工具。
        """
        self._begin_step()
        penalty = float(self.rewards_config.get("invalid_action", self.config.get("invalid_action_penalty", -0.05)))
        event = {
            "type": "invalid_action",
            "target": action_label,
            "success": False,
            "message": f"invalid structured action: {reason}",
            "failure_reason": "invalid_action",
        }
        if trace_metadata:
            event.update(trace_metadata)
        mark_trusted_event(event, provenance="environment_decision")
        return finish_env_step(
            event,
            raw_text=event["message"],
            context=self._finalization_context(),
            reward_components={"invalid_action": penalty},
            info={"invalid_action": True, **(trace_metadata or {})},
        )

    def _register_shutdown_signal(self, sig: signal.Signals) -> None:
        """Register exit-signal cleanup handlers (SIGTERM/SIGINT).

        注册退出信号清理（SIGTERM/SIGINT）。
        """
        try:
            previous = signal.getsignal(sig)

            def _handler(signum: int, frame: object) -> None:
                self._shutdown_cleanup()
                if callable(previous) and previous not in (signal.SIG_DFL, signal.SIG_IGN):
                    previous(signum, frame)
                elif signum == signal.SIGINT:
                    raise KeyboardInterrupt
                else:
                    raise SystemExit(128 + signum)

            signal.signal(sig, _handler)
        except (ValueError, OSError):
            pass

    def _shutdown_cleanup(self) -> None:
        """Tear down the Docker stack on process exit.

        进程退出时回收 Docker 栈。
        """
        if not self._closed:
            self.close()

    def close(self) -> None:
        """Stop the current enterprise network scenario.

        关闭当前企业网络场景。
        """
        if self._closed:
            return
        self._closed = True
        if not self.start_containers or not self._stack_start_attempted:
            return
        try:
            compose_file = self.compose_file
            project_dir = self.project_dir
            if compose_file is None or project_dir is None:
                # Use run_id to locate the Compose configuration for cleanup even if reset never
                # ran.
                # 即使重置尚未执行，也可根据 run_id 定位 Compose 配置并尝试清理。
                compose_file = self.synthesizer.synthesize(run_id=self.run_id)
                project_dir = compose_file.parent
            self._docker.stop(compose_file=compose_file, project_dir=project_dir)
        except Exception as exc:
            self.last_cleanup_error = str(exc)
            warnings.warn(
                f"Docker cleanup failed: {exc}",
                RuntimeWarning,
                stacklevel=2,
            )
        self._containers_up = False
