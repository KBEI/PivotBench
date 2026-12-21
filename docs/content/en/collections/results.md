# Compare evaluation results

The [four evaluation regimes](agents.md) write symbolic reports to `rule/`, `ppo/`, `llm/` and `open-tool/` under `runs/gateway/`. Exclude `model/`, which contains training artifacts. For container runs, substitute the actual output directories for that backend in the script, including `docker-rule/` for the rule baseline.

## Verify evaluation inputs

Check the [conditions for comparing evaluation regimes](../compare-agents.md). For the gateway, also compare resource digests in each `frozen/manifest.yaml` and image IDs for Docker runs. Compare configuration digests only across episodes with the same seed.

Save this script as `compare_gateway.py` at the project root. It targets the gateway suite and compares only the regimes you ran. Adjust `path` if you changed output locations. The script stops on mismatched suite IDs, instances, seeds, scoring options, budgets, backends or configuration digests.

The method ID stays the same when you change the output directory. The script rejects duplicate files, an unexpected `baseline_id` or a mismatched interface.

```python
from pathlib import Path
from statistics import mean
from pivotbench.report import align_agent_reports, load_agent_reports

interfaces = {"rule": "closed_action", "ppo": "rl", "llm": "closed_action", "open-tool": "open_tool"}
paths = {}
for agent in interfaces:
    path = Path("runs/gateway") / agent / "benchmark_report.json"
    if not path.exists():
        print(agent, "missing", path)
        continue
    paths[agent] = path

reports = load_agent_reports(paths)
for agent, report in reports.items():
    if report.get("baseline_id") != agent or report.get("interface") != interfaces[agent]:
        raise ValueError(f"{agent}: check baseline_id and interface")

for agent, rows in align_agent_reports(reports).items():
    runs = sorted((r["scenario_id"], r["seed"], r["max_steps"]) for r in rows)
    if runs != [("gateway_access", 42, 3), ("gateway_access", 43, 3)]:
        raise ValueError(f"{agent}: expected two full gateway episodes")
    print(agent, mean(float(r["success"]) for r in rows),
          mean(r["metrics"]["event_completion_rate"] for r in rows),
          mean(float(r["steps"]) for r in rows))
```

```bash
python compare_gateway.py
```

Each row shows the regime’s output directory, success rate, mean event completion and mean steps. Expect this row for the original rule-based agent.

```text
rule 1.0 1.0 3.0
```

One failure in two episodes drops success to 0.5. Evaluating generalization requires tasks unseen during training.

## Locate the first difference

Compare `first_incomplete_stage` and `stage_completion`. In the original three-step task, a `policy_check` fraction of 0.5 means the second check is still pending. If it is 1 and `confirmation` is 0, inspect the submission.

In `benchmark_report.json`, match episodes by `scenario_id` and `seed` and compare their `events`. Alternatively, read one episode per line from `episodes.jsonl`.

| Symptom | First check |
| --- | --- |
| Rule-based agent fails too | Compare responses and credited events with the [verification cases](gateway.md) |
| Completion is 1/3 | Check that the second request used `/restricted` and returned 403 with the expected denial marker |
| Completion is 2/3 | Check the submission target, evidence and remaining budget |
| Unexpected PPO results | Check the model digest in `training_manifest.json` first, then compare the training seed, actual steps, action catalog and dependency versions |
| LLM response skipped | Match `raw_output` in `llm_calls.jsonl` to the episode and step, then check parse errors and blocked calls |

See the [report guide](../reports.md) for more fields.
