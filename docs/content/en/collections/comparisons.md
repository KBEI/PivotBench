# Design a paired evaluation

The second gateway scenario adds a repeat check. Can the same policy still complete the original checks when one extra confirmation is required?

## Define the change

| Condition | Original | Recheck |
| --- | --- | --- |
| Scenario | `gateway_access` | `gateway_recheck` |
| Seeds | 42, 43 | 42, 43 |
| Events and budget | 3 events, 3 steps | 4 events, 4 steps |
| Added event | None | `restricted_rechecked` |

This example changes both the repeat requirement and the step budget. To isolate the repeat requirement, allow four steps on both sides, check the scenario limits and keep the services, observations, policy and backend fixed.

## Identify the episode pairs

Inspect `episodes` in the [comparison suite](suites.md) report, `runs/gateway/compare/benchmark_report.json`. Expect one `gateway_access` episode and one `gateway_recheck` episode for each seed, 42 and 43.

The scenario IDs differ. Assign the two tasks a shared `pair_id` during analysis, then pair episodes by seed.

Keep the three original event IDs stable across tasks. The extra check is outside the common-event count, but failing it can prevent the final confirmation from earning credit. Use this report to [calculate the common-event delta](../task-variants.md) and inspect progress in each pair.

## Extend the experiment

- For surface changes, preserve the goal and meaning of evidence. For structural changes, document which events appeared or disappeared.
- Split training, development and testing by task. Varying the seed on the same task measures stability.
- Compare each variant separately with its original. Check pair counts and [unmatched records](../task-variants.md). For different policies use [same-task comparisons](results.md).
