# Choose a suite

A suite selects scenarios, seeds and episode budgets. With `enterprise-network-example` from the [previous page](../scenarios.md), choose according to your research question.

| Purpose | Suite | Episodes |
| --- | --- | ---: |
| Check one training scenario | `quickstart` (standalone) | 1 × 5 = 5 |
| Refine a policy on development tasks | `easy/dev` | 5 × 5 = 25 |
| Evaluate held-out tasks | `easy/test` | 10 × 5 = 50 |

Splits are collection-specific. For another collection, inspect `collection.names("suites")` and keep test tasks out of training and tuning. For changes to surface information or network structure, see [paired enterprise scenarios](enterprise-network-example/pairs.md).

## Expand the schedule

Continue in the same Python session.

```python
from pivotbench.suite import load_suite

suite = load_suite("easy/test", scenario_set_root=collection)
runs = suite.iter_runs()
print(suite.suite_id, len(runs))
for scenario, seed, budget in runs[:2]:
    print(scenario.scenario_id, seed, budget)
```

```text
easy_test 50
easy_test_00 42 50
easy_test_00 43 50
```

The logical name `easy/test` selects the suite. Reports use `easy_test` as its ID. The first test scenario is `easy_test_00`. The last column gives the 50-step limit per episode, for at most 2,500 steps overall. Calling `iter_runs()` only lists the schedule.

Continue to [run a suite](run.md). For versioned experiments, [check integrity](integrity.md) first. See the [suite reference](suite-reference.md) for path resolution.
