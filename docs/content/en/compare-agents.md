# Comparing paradigms and interaction settings

[简体中文](../zh/compare-agents.md)

Use the same `easy_train_00` instances to compare agents under one interaction setting or the same model across settings. To compare one policy across tasks, see [task variant analysis](task-variants.md).

## Prepare four reports

Run each evaluation regime in [batch evaluation](agent-batch.md) or use complete [quick start](quickstart.md) reports. Each report must cover seeds 42–46 with a 50-step limit per episode and include success rate and EC. Record the policy, training or model seed, checkpoint, prompts and inference settings.

Check `interface` and `public_action_catalog` in each report's `episodes`. The first identifies the [interface](interfaces.md). The second records whether the runner shared an action catalog with the policy.

| Agent paradigm | Interaction setting | `interface` | Additional checks |
| --- | --- | --- | --- |
| Rule | PA | `closed_action` | Record the rule version and action catalog order. |
| RL | PA | `rl` | The runner supplies no catalog at reset. Record the PPO checkpoint and action mapping wrapper separately. |
| LLM | PA | `closed_action` | The interface is shared with Rule. Identify the policy by its model and prompt records. |
| LLM | CLI | `open_tool` | This simulation supplies a catalog. Docker does not. Record available tools and the call budget. |

## Align instances and calculate results

Save as `compare_agents.py` and run `python compare_agents.py`. At each prompt, enter one report path for that regime, choosing either Markdown or JSON.

For repeated training runs, generate a separate report for each training seed. Within each report, `align_agent_reports` checks that all `model_seed` values recorded at the report level, in episodes or in episode metadata are the same integer. Different policies can use different training seeds. Check model provenance separately for episodes without a recorded training seed.

The script uses `baseline_id` to distinguish rule and LLM policies that share an interface. Each pair of method IDs covers the quick start and the custom integration tutorial. For a different policy, verify its source and update the corresponding IDs in `regimes`. Regenerate reports that lack a method ID.

```python
from statistics import mean
from pivotbench.report import align_agent_reports, load_agent_reports

regimes = {
    "Rule · PA": ("closed_action", ("rule", "my_rule")),
    "RL · PA": ("rl", ("ppo", "my_rl")),
    "LLM · PA": ("closed_action", ("llm_closed_action", "my_actions")),
    "LLM · CLI": ("open_tool", ("llm_open_tool", "my_tools")),
}
paths = {label: input(f"{label} benchmark_report.md > ") for label in regimes}
reports = load_agent_reports(paths)
for label, report in reports.items():
    interface, methods = regimes[label]
    if report.get("baseline_id") not in methods:
        raise ValueError(f"{label}: expected baseline_id in {methods}, check the report path")
    if report.get("interface") != interface or report.get("suite_id") != "quickstart":
        raise ValueError(f"{label}: check interface and suite")

for label, rows in align_agent_reports(reports).items():
    runs = sorted((e["scenario_id"], e["seed"], e["max_steps"]) for e in rows)
    if runs != [("easy_train_00", k, 50) for k in range(42, 47)]:
        raise ValueError(f"{label}: expected five full quick start episodes")
    print(label, reports[label]["baseline_id"], paths[label], mean(e["success"] for e in rows),
          mean(e["metrics"]["event_completion_rate"] for e in rows),
          mean(e["steps"] for e in rows),
          sorted({e["public_action_catalog"] for e in rows}))
```

Each row shows the regime, method ID, report path, success rate, mean EC, mean steps and catalog visibility. The script aligns scenario, instance and reset seed. It checks configuration seeds, freeze status, digests, protocols, backends, budgets and scoring. Use frozen instances for all four runs or use unfrozen configurations throughout. Check prompts, model identity and training data separately. A two-step trial fails the budget check even if its digest matches.

With the tutorials’ wait policies and fixed replies unchanged, the success rate and EC are both zero across all four regimes. In your results table, leave unmeasured regimes blank to distinguish them from measured zeros.

## Interpret differences

1. **Outcomes.** Give success counts and denominators. Equal success rates can hide different sets of successful instances.
2. **Progress.** Align failed episodes, inspect `first_incomplete_stage` and [locate the first difference in credit](process-diagnostics.md). Review the inputs available at that point.
3. **Efficiency and cost.** Compare steps on instances where both succeeded. Report model requests, tool executions and elapsed time separately. Tool calls and predefined actions may involve different amounts of work.

- **Across paradigms**, hold PA fixed and compare Rule, RL and LLM on the same instances. Record differences in observations and action representations.
- **Across interaction settings**, hold the model and sampling parameters fixed. Record differences between PA and CLI in tools, catalog visibility, action granularity and evidence checks. Specify whether feedback was simulated or came from the actual environment.

When both dimensions change, report the difference between regimes without attributing it to the model alone. Five seeds of a training scenario check the procedure. Use [independent test tasks](collections/selection.md) to study generalization.

Use `compare_suites` for task comparisons within a method. If both reports lack method labels, verify that both runs used the same method before pairing them.
