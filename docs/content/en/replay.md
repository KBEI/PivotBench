# Offline replay

[简体中文](../zh/replay.md)

Offline replay rescores verified events against the task definition. Batch and streaming inputs use the same [scoring rules](protocol.md). Reports follow the episode order in the suite.

## Input formats

Both commands use `--suite` for the replay suite and `--output-dir` for the report directory. Input is UTF-8 JSONL.

| Command | Input | One line contains |
| --- | --- | --- |
| `pivotbench-replay` | `--episodes` | A complete episode with `scenario_id`, `seed` and an `events` array |
| `pivotbench-stream` | `--input`, or standard input if omitted | A message with `scenario_id`, `seed` and `kind` |

The string `scenario_id` and integer `seed` identify an episode in the suite.

- **Batch input** — Supply one row per episode with events in their original order.
- **Streaming input** — A message with `kind` set to `event` carries one record in its `event` field. Messages from different episodes may interleave. Preserve the order within each episode and send exactly one `end` message per episode, including empty episodes.

## Scoring and budgets

Replay matches the boolean `success` field and event evidence against the task requirements. Only records with `success=true` are eligible for credit. Replay ignores previous `credited` flags and match indices. It rejects truthy `self_reported_events_credit` or `tool_stats.self_reported_events_credit` values on episodes and events in batch mode and on events in streaming mode.

Decision steps start at 1. A reset may use 0. Keep records in nondecreasing `step` order and assign the same number to all records from one decision. PivotBench infers missing steps from record order.

Reports retain events beyond the budget. Only records within the effective budget contribute to progress, scores and [failure and recovery statistics](failure-analysis.md). Use the original task definition, budget and weights when checking a result.
