"""Train or evaluate an agent on a local gateway collection. Run python -m examples.gateway --help
for options.

在本地网关场景集上训练或评测智能体。运行 python -m examples.gateway --help 查看参数。
"""

import argparse
from contextlib import closing
from dataclasses import replace
from itertools import chain, repeat
import json
import os
from pathlib import Path
from tempfile import mkdtemp

from pivotbench.eval import (
    AgenticBenchmark, OpenToolBenchmark, RLBenchmark, make_gym_env,
    run_agentic_episode, run_open_tool_episode, run_rl_episode,
)
from pivotbench.report.files import write_suite_reports
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import freeze_suite_instances, load_suite

from .quickstart._lib.llm import (
    LlmCallLog, LlmClosedActionPolicy, LlmOpenToolPolicy, OpenAIChatModel, endpoint_host,
)


class GatewayRule:
    """Reference procedure for the documented access and recheck tasks.

    为文档中的访问检查和复查任务提供参考流程。
    """

    def __init__(self, restricted_checks):
        if type(restricted_checks) is not int or restricted_checks < 1:
            raise ValueError("The gateway objective requires a positive integer restricted_checks")
        self.restricted_checks = restricted_checks

    def reset(self, metadata):
        """Build a plan from the public action catalog and the required number of checks.

        按本回合的公开动作目录和复查次数生成检查计划。
        """
        actions = metadata["benchmark_actions"]
        reads = {a["path"]: i for i, a in enumerate(actions)
                 if a["type"] == "http_request" and a["target"] == "gateway" and a["method"] == "GET"}
        submit = next(i for i, a in enumerate(actions) if a["type"] == "submit_goal"
                      and a["target"] == "gateway" and a.get("evidence") == "access_policy")
        self.plan = chain([reads["/public"]], repeat(reads["/restricted"], self.restricted_checks), [submit])

    def act(self, observation):
        """Return the next planned action or wait when the plan is complete.

        返回计划中的下一个动作，计划结束后返回等待动作。
        """
        action = next(self.plan, None)
        return {"action_id": action} if action is not None else {"type": "wait"}

    def close(self):
        """End the episode. The rule policy holds no resources.

        结束回合。规则策略没有需要释放的资源。
        """
        pass


# Limit the tool policy to predefined calls and the final submission. Never forward arbitrary model
# text or extra fields to a shell.
# 工具策略只接受预先声明的请求和最终提交，禁止向命令解释器传入模型生成的任意命令或附加字段。
CALLS = [
    {"type": "shell", "cmd": "curl -i -sS http://gateway:80/public"},
    {"type": "shell", "cmd": "curl -i -sS http://gateway:80/restricted"},
    {"type": "submit", "target": "gateway", "evidence": "access_policy"},
]


class GatewayChat:
    """Expose the public objective and the policy's own history, never the scoring rules.

    向模型提供公开目标和策略自身的决策记录，保留评测端的计分规则。
    """

    def __init__(self, model, log, objective, tools):
        self.tools = tools
        self.prompt = objective
        if tools:
            self.prompt += "\nChoose exactly one of these calls per turn: " + json.dumps(CALLS)
        adapter = LlmOpenToolPolicy if tools else LlmClosedActionPolicy
        self.policy = adapter(model, call_log=log)
        self.blocked = 0

    def reset(self, metadata):
        """Clear the decision history and initialize the policy for the selected interface.

        清空历史记录，按当前接口初始化策略。
        """
        self.history = []
        if self.tools:
            metadata = dict(metadata, allow_env_action=False)
            metadata["open_tool_schema"] = [
                tool for tool in metadata["open_tool_schema"] if tool["type"] in {"shell", "submit"}
            ]
        self.policy.reset(metadata)

    def act(self, observation):
        """Request the next action using the objective and decision history, then record the
        selected call.

        结合目标和决策历史请求下一步动作，记录实际返回的选择。
        """
        text = f"{self.prompt}\nPrevious choices: {json.dumps(self.history)}\n{observation.raw_text}"
        call = self.policy.act(replace(observation, raw_text=text))
        if self.tools and call not in CALLS:
            self.blocked += 1
            call = {"type": "submit", "evidence": ""}
        self.history.append(call)
        return call

    def close(self):
        """Close the model policy for this episode.

        关闭本回合使用的模型策略。
        """
        self.policy.close()


def train(task, entry, output, timesteps):
    """Train PPO on the symbolic backend and save the checkpoint and training manifest.

    在模拟后端训练 PPO 模型，保存检查点和训练清单。
    """
    from .quickstart._lib.ppo import load_ppo, save_checkpoint

    PPO = load_ppo()
    import torch
    from .quickstart._lib.training_env import SemanticActionEnv

    torch.set_num_threads(1)
    params = dict(n_steps=128, batch_size=64, learning_rate=0.001, ent_coef=0.01)
    with closing(SemanticActionEnv(make_gym_env(task, execution_backend="symbolic"))) as env:
        model = PPO("MlpPolicy", env, seed=entry["seed"], device="cpu", **params)
        model.learn(total_timesteps=timesteps)
        save_checkpoint(output, model, {
            "scenario_id": entry["scenario_id"], "seed": entry["seed"],
            "execution_backend": "symbolic", "evaluation_config_digest": entry["evaluation_config_digest"],
            "catalog": env.catalog, "actions": env.unwrapped.benchmark_actions,
            "requested_timesteps": timesteps, "hyperparameters": {**params, "gamma": model.gamma},
            "torch_threads": torch.get_num_threads(),
        })
    print(output / "model.zip")


def evaluate(agent, suite, entries, output, backend, *, checkpoint=None, model=None):
    """Evaluate the frozen instances on the selected backend and write standard reports.

    按指定后端评测各个冻结实例，生成标准报告。
    """
    interface, benchmark_type, runner = {
        "rule": ("closed_action", AgenticBenchmark, run_agentic_episode),
        "ppo": ("rl", RLBenchmark, run_rl_episode),
        "llm": ("closed_action", AgenticBenchmark, run_agentic_episode),
        "open-tool": ("open_tool", OpenToolBenchmark, run_open_tool_episode),
    }[agent]
    if agent == "ppo":
        from .quickstart._lib.ppo import (
            SemanticModelPolicy, check_training_run, load_ppo, read_checkpoint, semantic_action_catalog,
        )
        PPO = load_ppo()
        path = checkpoint / "model.zip"
        try:
            info = read_checkpoint(path, {"execution_backend": "symbolic"})
            if not info.get("catalog") or not info.get("actions") or info.get("seed") != info.get("training_seed"):
                raise ValueError("Inconsistent gateway training manifest")
        except (OSError, ValueError) as exc:
            raise SystemExit(f"{exc}. Use a matching model and manifest from gateway train-ppo.") from exc
        model = PPO.load(path, device="cpu")
        check_training_run(model, info)
    chat = agent in {"llm", "open-tool"}
    if chat:
        log = LlmCallLog(output)
        blocked = 0
    traces = []
    tasks = [output / "frozen" / entry["path"] for entry in entries]
    for index, (task, entry) in enumerate(zip(tasks, entries)):
        with closing(benchmark_type(task, execution_backend=backend, allow_host_execution=False,
                                    output_root=output / "projects", run_id=f"{agent}_{index}")) as benchmark:
            if agent == "rule":
                objective = benchmark.env.scenario.objectives[0]
                policy = GatewayRule(objective.get("restricted_checks"))
            elif agent == "ppo":
                catalog = semantic_action_catalog(benchmark.env)
                if (catalog != info["catalog"] or benchmark.env.benchmark_actions != info["actions"]
                        or model.observation_space != benchmark.env.observation_space
                        or model.action_space.n != len(catalog)):
                    raise ValueError("PPO action catalog or observation space changed. Retrain the model.")
                policy = SemanticModelPolicy(model, [item["coordinates"] for item in catalog])
            else:
                objective = benchmark.env.scenario.objectives[0]["description"]
                policy = GatewayChat(model, log, objective, agent == "open-tool")
            trace = runner(benchmark, policy, seed=entry["seed"], max_steps=entry["max_steps"])
        if trace.metadata["execution_backend"] != backend or any(
            trace.metadata[key] != entry[key] for key in ("evaluation_protocol", "evaluation_config_digest")
        ):
            raise ValueError("Episode did not use the requested backend and frozen task")
        if chat:
            blocked += policy.blocked
        print(trace.scenario_id, trace.seed, trace.success, trace.metrics.event_completion_rate)
        traces.append(trace)
    if chat:
        log.write_summary({"model": model.model_name, "host": endpoint_host(getattr(model, "base_url", None)),
                           "blocked_calls": blocked})
    write_suite_reports(output, traces, replace(suite, interface=interface), input_files=tasks,
                        baseline_id=agent)
    print(output / "benchmark_report.md")
    return traces


def main(argv=None):
    """Load the gateway suite, freeze its instances and start training or evaluation.

    读取网关套件，冻结实例并启动训练或评测。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", choices=["rule", "train-ppo", "ppo", "llm", "open-tool"])
    parser.add_argument("--root", type=Path, required=True, help="Local collection directory or manifest")
    parser.add_argument("--suite", default="test", help="Logical suite name in this collection")
    parser.add_argument("--backend", choices=["symbolic", "docker"], default="symbolic")
    parser.add_argument("--output", type=Path, help="New output directory (default: unique run under runs/gateway)")
    parser.add_argument("--checkpoint", type=Path, help="Directory with model.zip and training_manifest.json")
    parser.add_argument("--timesteps", type=int, default=8192)
    args = parser.parse_args(argv)
    collection = load_scenario_set(args.root.resolve())
    suite = load_suite(collection.suite_path(args.suite), scenario_set_root=collection)
    if args.agent == "train-ppo":
        if args.backend != "symbolic" or args.timesteps < 1 or len(suite.iter_runs()) != 1:
            parser.error("Use one training instance, a positive step count and the symbolic backend.")
    if args.agent == "ppo" and not args.checkpoint:
        parser.error("Pass the trusted training directory with --checkpoint.")
    model = None
    if args.agent in {"llm", "open-tool"}:
        model = OpenAIChatModel(os.environ.get("OPENAI_MODEL", ""), max_retries=0)
    output = args.output
    if output is None:
        parent = Path("runs/gateway")
        parent.mkdir(parents=True, exist_ok=True)
        output = Path(mkdtemp(prefix=f"{args.agent}-{args.backend}-", dir=parent))
    elif output.exists():
        parser.error(f"Choose a new --output directory to preserve {output}.")
    else:
        output.mkdir(parents=True)
    print(collection.identity, suite.suite_id, args.agent, args.backend, output)
    frozen = output / "frozen"
    entries = freeze_suite_instances(suite, frozen, pin_local_images=args.backend == "docker")["instances"]
    if args.agent == "train-ppo":
        train(frozen / entries[0]["path"], entries[0], output, args.timesteps)
    else:
        return evaluate(args.agent, suite, entries, output, args.backend, checkpoint=args.checkpoint, model=model)


if __name__ == "__main__":
    main()
