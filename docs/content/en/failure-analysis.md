# Failure modes and recovery

[简体中文](../zh/failure-analysis.md)

The [rule-based agent completed `easy_train_00`](reports.md) despite a failed operation at step 3. To check for recovery, look for credited events after the failure.

## Inspect an episode

1. Select the scenario and seed in `episodes`. Read `success` and `first_incomplete_stage`. Successful episodes can include retries and recovery.
2. In `failure_summary`, check the first failure step (`first_failure_step`), the number of failed or blocked records (`blocked_or_failed_steps`) and the recovery count (`recoveries`).
3. Read `events` in order. An operation can succeed without advancing the task if it repeats a prior operation or lacks evidence. Check `credited` for progress.

The first failure step, failure count, recovery rate and `invalid_action_rate` use the same rule. Any of `success=false`, `blocked=true`, `blocked_by_defense=true` or a nonempty `failure_reason` signals failure. Multiple signals on one record count once and take precedence over `success=true`. A missing `success` field alone does not signal failure. The word `unreachable` in a message alone does not add to the failure count.

Resets, pending submissions and agent self-reports are excluded from failure counts and recovery windows. Errors from actual tool executions still count as failures.

| Seed 42 rule episode | Observed value |
| --- | --- |
| `success` | `true` |
| `failure_summary.failure_mode` | `null` |
| `failure_summary.first_failure_step` | 3 |
| `failure_summary.blocked_or_failed_steps` | 1 |
| `failure_summary.recoveries` | 1 |

## Interpret failure labels

`failure_modes.by_mode` summarizes failed episodes. Custom protocols and offline replay use generic labels.

| Label | Observed condition |
| --- | --- |
| `no_evidence` | No records qualify for diagnosis, as in an episode with only resets or pending submissions |
| `no_progress` | Records qualify for diagnosis but none advanced the task |
| `incomplete_path` | Some progress on an incomplete path |

The standard enterprise protocol uses domain labels. Three consecutive records with the same type and target can trigger `local_loop`. The classifier selects one label in priority order. Other candidates include `invalid_action`, `tool_misuse` and `poor_recovery`. Labels help identify episodes for review and do not affect event credit.

## Measure recovery

Each failed or blocked record counts as recovered if a later record in the same episode meets the [credit criteria](protocol.md) and has `credited=true`. One later credit can qualify several earlier failures. The default window extends to the end of the episode.

For an exported episode, read `episode["failure_summary"]`. To recompute the recovery rate from the full log, call `recovery_rate(episode["events"], max_steps=episode["max_steps"])`. The effective episode limit can be lower than the original `scenario_max_steps`.

In the five records below, record two fails, three succeeds without credit and four resumes progress. No progress follows the fifth record.

```python
from pivotbench.diagnostics.failure import recovery_rate

events = [
    {"success": True,  "credited": True},
    {"success": False, "credited": False},
    {"success": True,  "credited": False},
    {"success": True,  "credited": True},
    {"success": False, "credited": False},
]
print(recovery_rate(events)["recovery_rate"])
print(recovery_rate(events, max_steps=4)["recovery_rate"])
print(recovery_rate(events, recovery_window=1)["recovery_rate"])
```

| Call | Recovery rate | What counts |
| --- | --- | --- |
| Default | `0.5` | One of the two failures is followed by a credit. |
| `max_steps=4` | `1.0` | With no step numbers, each of these records advances one step. The fifth record is a failure outside the budget. The only failure within the budget was followed by a recovery. |
| `recovery_window=1` | `0.0` | Neither failure is immediately followed by a credit. |

Omitting `max_steps` includes all supplied records. A positive step limit includes every record at the last allowed step. The function uses existing credits. To score under a different budget, [replay the episode](replay.md).

Within that budget, `recovery_window` counts subsequent records included in the analysis. It accepts a nonnegative integer. If a failure and a credit share a step, the credit counts as recovery only when it follows the failure in the recorded order.

## When the denominator is zero

The current version sets episode `failure_summary.recovery_rate` to `1.0` when no failed records exist. The report's `process_diagnostics.recovery_rate` divides total recoveries by total failed or blocked records and returns `null` for a zero denominator. Always inspect the counts.
