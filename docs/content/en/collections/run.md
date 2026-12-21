# Run an evaluation suite

Once you have [selected a suite](selection.md), use a predictable control to check coverage and reporting, then substitute the policy you want to evaluate. This walkthrough runs `easy/test` from `enterprise-network-example` on the symbolic backend.

## 1. Run the full test split

Return to a terminal at the project root in your [installed environment](../install.md). Use a new output directory each time to avoid overwriting reports.

```bash
pivotbench-benchmark --scenario-set-root enterprise-network-example --suite easy/test --interface closed_action --dry-run --baseline-id wait --output-dir runs/suites/easy-test
```

Here `--dry-run` runs every episode on `symbolic`. Without a policy the CLI chooses `wait` at each step. The `--baseline-id wait` option labels the method in the report. Expect a terminal summary with `easy_test`, `closed_action`, `symbolic` and 50 episodes.

## 2. Check the report against the schedule

Open `runs/suites/easy-test/benchmark_report.md` for the summary. The following check matches scenario IDs, seeds and budgets against the schedule, catching missing or duplicated episodes. Save it as `check_run.py` and run `python check_run.py`.

```python
import json
from pathlib import Path
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

root = Path("runs/suites/easy-test")
report = json.loads((root / "benchmark_report.json").read_text(encoding="utf-8"))
collection = load_scenario_set("enterprise-network-example")
suite = load_suite("easy/test", scenario_set_root=collection)
expected = sorted((s.scenario_id, seed, limit) for s, seed, limit in suite.iter_runs())
actual = sorted((e["scenario_id"], e["seed"], e["max_steps"]) for e in report["episodes"])
assert report["scenario_set"] == collection.identity
assert report["suite_id"] == suite.suite_id and actual == expected
print(len(actual), report["execution_backend"], report["aggregate"]["success_rate"])
episode = report["episodes"][0]
print(episode["scenario_id"], episode["seed"], episode["first_incomplete_stage"])
```

```text
50 symbolic 0.0
easy_test_00 42 discovery
```

Waiting produces no task evidence. The success rate is zero and the first episode stops at discovery. This control checks coverage and reporting. Each line of `episodes.jsonl` contains one episode for event-level inspection.

## 3. Substitute your policy

Keep the collection, suite and budget fixed and choose a new output directory. [Select an interface](../interfaces.md) based on the policy's inputs and outputs.

- For a standalone program, follow [external process integration](../external-policy.md) to set `--policy-command` and the interface. Keep `--dry-run` for the symbolic backend.
- For a Python policy, follow “Switch suites” in [batch evaluation](../agent-batch.md) to load the selected tasks and generate reports.

For example, given a trusted JSONL policy named `my_policy.py`, replace `--baseline-id wait` in the first command with `--policy-command "python my_policy.py" --baseline-id my-policy`. Change the output directory to `runs/suites/my-policy` and update `root` in the check above. The sample output applies only to the waiting control.

The quick start scripts select `easy_train_00` specifically. The `examples.gateway` runner also contains task-specific policies. Check policy compatibility before switching suites. Review [input boundaries](../safety.md) and episode counts before using a paid model service.

## 4. Interpret the results

Check task outcomes in the [report](../reports.md), then [compare agents](../compare-agents.md) or [compare the same policy across task variants](enterprise-network-example/experiments.md). The agent comparison script expects the five quick start episodes. Adapt the instance and budget checks before using it with this suite.
