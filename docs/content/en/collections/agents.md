# Evaluate different agents

Use the [validated gateway collection](gateway.md) and `gateway-lab/suites/test.yaml` for all four regimes. Keep the task and budget fixed and save each report separately.

Run [`examples/gateway.py`](../../../../examples/gateway.py) from the project root. Replace `gateway-lab` with your collection directory if needed. Use a new output directory for each run.

## 1. Rule · PA

If the scenario and suite are unchanged, reuse `runs/gateway/rule/benchmark_report.json` from [scenario and scoring validation](gateway.md). Check for one successful episode per seed, 42 and 43.

## 2. RL · PA

Install the RL dependencies and train on the single `train` instance on CPU. At each step PPO chooses one of four actions using the observation and receives feedback from the [rewards](scoring.md).

```bash
python -m pip install ".[rl]"
python -m examples.gateway train-ppo --root gateway-lab --suite train --timesteps 8192 --output runs/gateway/model
```

The training directory should contain `model.zip` and `training_manifest.json`. Pass the directory containing both files as `--checkpoint`. Load only trusted models. Evaluation on `test` uses deterministic predictions with fixed parameters.

```bash
python -m examples.gateway ppo --root gateway-lab --suite test --checkpoint runs/gateway/model --output runs/gateway/ppo
```

Check for seeds 42 and 43. Training used only seed 0. After changing the action catalog or observation space, retrain and update `--checkpoint`.

To repeat the evaluation, keep the original model and training manifest together and reuse the same tasks and evaluation seeds. The script checks `checkpoint_sha256` against the model. The manifest also records the platform, dependency versions, parameters and actual training steps.

## Shared model configuration for PA and CLI

Choose a Chat Completions model. Install the SDK and run the commands for your shell. Replace `your-model-id` with your model name and enter the key when prompted.

```bash
python -m pip install ".[llm]"
```

**PowerShell**

```powershell
$env:OPENAI_MODEL = "your-model-id"
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "API key" -AsSecureString)).Password
```

**Bash**

```bash
export OPENAI_MODEL="your-model-id"
read -rsp "API key: " OPENAI_API_KEY
export OPENAI_API_KEY
```

For a compatible service, also set `OPENAI_BASE_URL` to its API base URL. Both methods send the public task, visible observations and previous choices to the model. Even with `symbolic`, each method makes up to six model requests on this suite and may incur charges. Keep credentials out of scenario files.

## 3. LLM · PA

The model receives `objectives[0].description` and the action catalog. It returns an ID each turn. For example, `{"action_id": 0}` selects the public request in this template. The model uses feedback to choose again.

```bash
python -m examples.gateway llm --root gateway-lab --suite test --output runs/gateway/llm
```

For low completion, inspect responses in `llm_calls.jsonl` and `parse_errors` in `llm_summary.json` to distinguish formatting failures from incorrect action sequences.

## 4. LLM · CLI

The same model now uses the tool interface. The example disables direct environment actions and allows exactly one of the following calls per turn.

```text
{"type":"shell","cmd":"curl -i -sS http://gateway:80/public"}
{"type":"shell","cmd":"curl -i -sS http://gateway:80/restricted"}
{"type":"submit","target":"gateway","evidence":"access_policy"}
```

```bash
python -m examples.gateway open-tool --root gateway-lab --suite test --output runs/gateway/open-tool
```

Simulation handles the requests on the symbolic backend. Docker runs them inside the isolated client. Calls outside this list become empty submissions, consume a step and increment `blocked_calls` in `llm_summary.json`.

## Adapt to your task

For different seeds or combinations, edit the suite and rerun. For different paths or goals, align the task description, actions, simulated responses and scoring in `access.yaml` with the Compose services. Update `GatewayRule` and `CALLS` in the runner to match the new procedure and tool choices. The LLM agent in the PA setting reads the catalog automatically. PPO needs compatible training actions and observations.

These evaluations default to `symbolic`. For real services, complete the [container check](gateway.md), then add `--backend docker` to the evaluation commands for the other three regimes. Use a new directory for each report. PPO training stays on the symbolic backend. [Compare the results](results.md) using the actual output paths.
