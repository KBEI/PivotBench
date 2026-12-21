# The agent interaction loop

[简体中文](../zh/agent-loop.md)

Can the agent read the initial observation, return a decision and receive feedback at step 1? Use seed 42 of `easy_train_00` for this first check.

## Who calls what

The runner drives each Agentic or OpenTool episode.

| When | Runner call | Result |
| --- | --- | --- |
| Start the environment | `benchmark.reset(seed)` | Initial observation |
| Initialize the policy | `policy.reset(metadata)` | Store the public catalog or schema and discard previous state |
| Request a decision | `policy.act(observation)` | A JSON-serializable Python `dict` describing one action or tool call |
| Execute | `benchmark.step(call)` | Next observation, reward and end flags |
| Finish | `policy.close()` and `benchmark.close()` | Free resources. The runner returns an `EpisodeTrace` |

**The two resets have different recipients.** The policy reads `scenario_id`, `seed`, `interface`, `max_steps` and interface-specific fields from `metadata`. The environment's first observation has no catalog. Subsequent policy calls read `raw_text`, `step`, `done` and filtered `info`. See [RL policies](rl.md) for the vector interface.

The runner stops on termination, truncation or budget exhaustion. Policies see public feedback. The evaluator retains the full event log, grading state and reference paths. Follow the [Python API visibility rules](api.md) in a manual loop.

## Save the shared script

Follow [Installation](install.md) with the `gym` extra. Save `agent_run.py` at the source root. Each tutorial adds one policy file. The tutorials use `make_policy()` as a factory to create a fresh policy per episode. `MODULES` lists the local modules to import. Use only trusted files.

```python
from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path

import yaml
from examples.quickstart._lib.suite import quickstart_suite
from pivotbench.eval import (
    AgenticBenchmark, RLBenchmark, OpenToolBenchmark,
    run_agentic_episode, run_rl_episode, run_open_tool_episode,
)
from pivotbench.suite import freeze_suite_instances

ROOT = Path("runs/integration")
FROZEN = ROOT / "frozen"
RUNNERS = {
    "closed_action": (AgenticBenchmark, run_agentic_episode),
    "rl": (RLBenchmark, run_rl_episode),
    "open_tool": (OpenToolBenchmark, run_open_tool_episode),
}
MODULES = ("my_rule", "my_rl", "my_actions", "my_tools")


def entries():
    manifest = (FROZEN / "manifest.yaml").read_text(encoding="utf-8")
    return yaml.safe_load(manifest)["instances"]


def run_one(agent, entry, limit=None):
    cls, run = RUNNERS[agent.interface]
    task = FROZEN / entry["path"]
    env = cls(task, execution_backend="symbolic")
    try:
        policy = agent.make_policy()
    except BaseException:
        env.close()
        raise
    steps = entry["max_steps"] if limit is None else limit
    trace = run(env, policy, seed=entry["seed"], max_steps=steps)
    for key in ("evaluation_protocol", "evaluation_config_digest"):
        if trace.metadata[key] != entry[key]:
            raise ValueError(f"Check frozen instance: {key}")
    return trace


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("name", choices=("prepare", *MODULES))
    name = parser.parse_args().name
    if name == "prepare":
        FROZEN.mkdir(parents=True, exist_ok=False)
        freeze_suite_instances(quickstart_suite(), FROZEN)
        print([(e["seed"], e["max_steps"]) for e in entries()])
    else:
        sample = next(e for e in entries() if e["seed"] == 42)
        trace = run_one(import_module(name), sample, limit=2)
        print(trace.scenario_id, trace.seed, trace.steps, trace.success)
        print(trace.metrics.event_completion_rate)
```

## Freeze five instances

Run once from the source root.

```bash
python agent_run.py prepare
```

```text
[(42, 50), (43, 50), (44, 50), (45, 50), (46, 50)]
```

Each pair gives the seed and step limit. All four tutorials share the instances listed in `runs/integration/frozen/manifest.yaml`. Preparation stops if the directory already exists. For a changed task, choose a new `ROOT` and prepare again.

In the manifest, each instance’s `max_steps` is its frozen step limit. The label in `complexity_parameters.budget_limit` uses that value. The frozen YAML keeps the original profile or perturbation parameters under `benchmark.family.difficulty_parameters` for digest verification. A shorter cap for a single run appears in the episode report as `max_steps`.

## Run your policy

Choose [Rule · PA](agentic.md), [RL · PA](rl.md), [LLM · PA](llm-actions.md) or [LLM · CLI](open-tool.md). Save the corresponding file and run the command on that page. The script explicitly selects `symbolic` and shortens the budget for this trial only. The last two lines show the scenario, seed, step count, success flag and event completion rate.

The trial returns a single trace. [Batch evaluation](agent-batch.md) reuses `run_one` with the original budgets and writes standard reports.
