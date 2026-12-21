# Validate the scenario and scoring

The [suite check](manifest.md) listed three instances. Run both instances in `test` now. Reserve the single `train` instance for PPO training.

## Verify your collection with the rule-based agent

From the source root, use the bundled runner [`examples/gateway.py`](../../../../examples/gateway.py). The `rule` agent issues both requests and submits in the prescribed order. `--root` selects the directory containing `manifest.yaml`. `--suite test` chooses `suites/test.yaml`. The default backend uses your simulated responses in `access.yaml` and requires neither Docker nor an API key.

```bash
python -m examples.gateway rule --root gateway-lab --suite test --output runs/gateway/rule
```

The terminal shows scenario ID, seed, success and event completion rate.

```text
gateway_access 42 True 1.0
gateway_access 43 True 1.0
```

In `runs/gateway/rule/benchmark_report.md`, expect `success_rate` of `1.000`, `average_steps` of `3.000` and `average_reward` of `11.000`. Each line of `episodes.jsonl` in that directory records one episode. Under `events` the `credited_event_id` values should be `public_allowed`, `restricted_denied` and `policy_confirmed` in order.

On reruns choose a fresh `--output` path or omit the option for an automatically generated directory. If the outcome differs, use the [scoring rules](scoring.md) to locate the first missing event.

## Check a failure

Keep status 403 and change only the simulated body to `other-error`. The [scoring rules](scoring.md) still require `policy-denied`. Save this as `negative.py` to create a separate copy and preserve your original.

```python
from pathlib import Path
from shutil import copytree

copytree("gateway-lab", "gateway-negative")
path = Path("gateway-negative/scenarios/access.yaml")
config = path.read_text(encoding="utf-8")
path.write_text(config.replace("body: policy-denied", "body: other-error"), encoding="utf-8")
```

```bash
python negative.py
python -m examples.gateway rule --root gateway-negative --suite test
```

Both rows should show `False 0.3333333333333333`. Only the public check earns credit. The final submission cannot replace missing evidence. If the run succeeds, check for edits to `validation.rules` and confirm that `--root` points to the negative copy.

## Compare the two diagnoses

Open `benchmark_report.json` under `runs/gateway/rule/` and in the directory printed by the negative run. Find seed 42 in `episodes`. These two runs deliberately use different responses to test the scoring rules. Hold task configuration fixed when comparing agents.

| Field | Original | Wrong body |
| --- | --- | --- |
| `success` | `true` | `false` |
| `metrics.event_completion_rate` | 1 | 1/3 |
| `stage_completion.policy_check` | 1 | 0.5 |
| `stage_completion.confirmation` | 1 | 0 |
| `first_incomplete_stage` | `done` | `policy_check` |

Both responses have the expected status codes, but the second body fails validation. The first incomplete stage points to the policy check. In `events` only `public_allowed` earned credit. The later submission could not advance the path.

Continue to [evaluate different agents](agents.md). The following check is optional for readers who also need to validate the container services.

## Verify live responses with Docker

Return to `gateway-lab`. To check the [services](../custom-resources.md), prepare an isolated Docker environment per the [safety guide](../safety.md). Confirm Compose and the cached image are available.

```bash
docker compose version
docker image inspect nginx:1.27-alpine
```

If needed, run `docker pull nginx:1.27-alpine` during connected setup. The next command manages the containers for you.

```bash
python -m examples.gateway rule --root gateway-lab --suite test --backend docker --output runs/gateway/docker-rule
```

In `runs/gateway/docker-rule/benchmark_report.json`, verify `metadata.execution_backend` is `docker` in both episodes. Check `result.status_code` and `result.body` on the first two events for 200 with the notice and 403 with the denial marker. If only simulation passes, check the Compose routes, health checks and network assignments.

Keep this report as the rule baseline for the container backend. Use the same backend within each comparison when [evaluating other agents](agents.md).
