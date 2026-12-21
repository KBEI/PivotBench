# Run a paired experiment

Check the pairing of `easy/test` with `easy/perturb`. Reuse the waiting control in `runs/suites/easy-test/benchmark_report.json` from [Run an evaluation suite](../run.md). Produce the other report under the same conditions.

## 1. Generate the variant report

```bash
pivotbench-benchmark --scenario-set-root enterprise-network-example --suite easy/perturb --interface closed_action --dry-run --baseline-id wait --output-dir runs/suites/easy-perturb
```

The `--dry-run` flag selects simulation. Each group contains 50 episodes.

## 2. Verify pairing

Run this Python code at the project root. Strict matching is the default. Check the original reports for missing or duplicate keys or a lack of shared events.

```python
import json
from pathlib import Path
from pivotbench.diagnostics.comparison import compare_suites

def read(name):
    path = Path("runs/suites") / name / "benchmark_report.json"
    return json.loads(path.read_text(encoding="utf-8"))

a, b = read("easy-test"), read("easy-perturb")
assert a["suite_id"] == "easy_test" and b["suite_id"] == "easy_perturb_test"
for field in ("scenario_set", "interface", "execution_backend", "baseline_id"):
    assert a[field] == b[field], field
result = compare_suites(a, b)
print(result["n_pairs"], result["delta_common_completion"])
first = result["pairs"][0]
print(first["pair_id"], first["seed"], first["n_common_events"])
```

```text
50 0.0
easy_test_00 42 8
```

Expect 50 matched pairs and a mean delta of zero on the first line. The waiting policy earns no credit in either group. The second line lists the first pair’s ID, seed and number of common events.

## 3. Analyze your policy

Replace the policy and output directories on both sides and load the new reports with the same analysis. Hold the policy version, model parameters and additional prompts fixed. The delta is variant minus standard, so a negative value indicates lower common-event completion.

Use `pair_id` and `seed` to examine stage and event records for large changes. To study structure, select a standard suite and one [structural variant](suites.md) at the same level. Update the directories and suite ID checks together. Retain experimental conditions and pair counts following [Reporting and Reproducibility](../../reporting.md).
