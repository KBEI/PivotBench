---
mdx:
  format: mdx
---

# Quick Start

[简体中文](../zh/quickstart.md)

For your first evaluation, choose **Rule · PA** to run `easy_train_00` and check the task success rate in the report.

## 1. Check the task

Run the commands below from the project root in your existing virtual environment. For a first installation, go to Releases to download the latest version, extract it, and follow the [installation guide](install.md).

The example suite [`examples/quickstart/suite.yaml`](../../../examples/quickstart/suite.yaml) uses a training scenario from `enterprise-network-example`. The [topology](collections/enterprise-network-example/example.mdx) shows the hosts and their initial visibility.

## 2. Choose an evaluation regime

All four examples use simulated feedback (`execution_backend="symbolic"`) by default. A full evaluation runs one episode per seed from 42 through 46, with up to 50 steps per episode.

Both LLM examples require `OPENAI_MODEL` and `OPENAI_API_KEY`. For a custom compatible endpoint, also set `OPENAI_BASE_URL`. Model calls may incur charges. Start with a trial of up to five steps on seed 42.

<!-- settings -->
<!-- setting rule -->
### Rule · PA

The rule-based agent reads observations through Agentic and selects from the public action catalog. See [`examples/quickstart/_lib/rule_policy.py`](../../../examples/quickstart/_lib/rule_policy.py) for the policy. The installation guide includes the required `gym` extra.

```bash
python examples/quickstart/rule.py
```

The terminal prints `rule baseline: 5 episodes, … task successes` followed by the report path.

<!-- end-setting -->
<!-- setting rl -->
### RL · PA

Train a PPO model, then evaluate the saved model through the RL interface. The training seed is `--seed 0`. Evaluation still uses seeds 42–46.

```bash
python -m pip install ".[rl]"
python examples/quickstart/train_ppo.py --timesteps 200000 --seed 0
python examples/quickstart/eval_ppo.py --model runs/quickstart/ppo/model.zip
```

To evaluate the saved model again, run just the last command. Training stops if the directory already contains either `model.zip` or `training_manifest.json`. For a new run, append `--output-dir runs/quickstart/ppo-run2` to the training command and use `--model runs/quickstart/ppo-run2/model.zip` for evaluation.

Keep `model.zip` and the adjacent `training_manifest.json`. Load only trusted models. The evaluation script checks the checkpoint file, collection, training task, action catalog and observation dimensions. PPO samples complete rollouts, so the actual `timesteps` in the manifest can exceed `requested_timesteps`.

Training and evaluation both use `easy_train_00`. Choose a separate [test suite](collections/selection.md) to measure generalization.

<!-- end-setting -->
<!-- setting actions -->
### LLM · PA

The model receives public observations and the action catalog through Agentic and returns an `action_id`.

```bash
python -m pip install ".[llm]"
python examples/quickstart/llm_closed_action.py --seeds 42 --max-steps 5
```

Check the call count, parsing errors and usage in `llm_summary.json` before running the full evaluation.

```bash
python examples/quickstart/llm_closed_action.py
```

<!-- end-setting -->
<!-- setting tools -->
### LLM · CLI

The model submits tool calls through OpenTool and receives simulated feedback.

```bash
python -m pip install ".[llm]"
python examples/quickstart/llm_open_tool.py --seeds 42 --max-steps 5
```

Review `llm_summary.json` before running the full evaluation.

```bash
python examples/quickstart/llm_open_tool.py
```

This script simulates tool feedback by default, supporting `env_action` and limited literal output. Constructing `OpenToolBenchmark` directly defaults to Docker. Review [scenario resources](collections/enterprise-network-example/resources.md) and the [safety guide](safety.md) before considering `--backend docker`.

<!-- end-setting -->
<!-- end-settings -->

## 3. Check the run

Open the `benchmark_report.md` path printed in the terminal. This excerpt shows a five-episode rule-based run. An LLM trial produces a single-episode report.

```text
## Aggregate
- episodes: 5.000
- success_rate: 1.000
- event_completion_rate: 1.000

## Episodes
- easy_train_00 seed=42 success=True backend=symbolic path=default EC=1.000 steps=10
```

In this run, `success_rate=1.000` means all five episodes succeeded. The episode with seed 42 took ten steps and earned credit for every required event (`EC=1.000`).

[Read your first report](reports.md) to see which of the ten steps earned credit.
