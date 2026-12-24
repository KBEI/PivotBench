# Offline replay

[简体中文](../zh/replay.md)

Standalone tasks define reference paths and evidence requirements. Each experiment chooses the event order and success rule. Batch and streaming inputs use the same [scoring rules](protocol.md). Reports follow the episode order in the suite.

## Try the two scoring options

This standalone example uses synthetic evidence for a path A → B → C → D. D represents an independently verified result. For real logs, the producer must verify the outcome before marking a record as verified.

```python
from pivotbench.benchmark import TaskSpec, replay

task = TaskSpec.from_dict({
    "scenario_id": "letters",
    "validation": {
        "required_events": [{"type": key, "event_id": key} for key in "ABCD"],
    },
})
for sequence in ("ACBD", "AD", "ABC"):
    records = [{"type": key, "success": True, "verified": True} for key in sequence]
    episode = replay(
        task, records, max_steps=4, event_order="unordered", allow_goal_only_success=True,
    ).to_dict()
    path = episode["path_progress"][episode["selected_path_id"]]
    print(sequence, episode["success"], episode["success_reason"],
          episode["metrics"]["event_completion_rate"], path["missing_event_ids"])
```

```text
ACBD True path_completed 1.0 []
AD True goal_only 0.5 ['B', 'C']
ABC False None 0.75 ['D']
```

In the first episode, `events` keeps A → C → B → D. The corresponding `credited_indices` are `[0, 2, 1, 3]`. In the second episode, D proves the goal while B and C remain missing. Change `event_order` to `"ordered"` or `allow_goal_only_success` to `False` and compare the results with the [four scoring combinations](protocol.md).

## Choose scoring options on the command line

The following options work with `pivotbench-replay` (also available as `pivotbench-benchmark replay`), `pivotbench-stream` and `pivotbench-benchmark --freeze-instances` for standalone replay suites.

| Option | Effect for this run |
| --- | --- |
| `--event-order ordered` or `--event-order unordered` | Match events in sequence or in any order |
| `--allow-goal-only-success` | Accept an independently verified goal on an incomplete path |
| `--no-allow-goal-only-success` | Require a complete path |

The last two flags are mutually exclusive. Omitted options follow [scoring precedence](protocol.md). This command allows any event order and requires a complete path.

```bash
pivotbench-replay --suite suite.yaml --episodes episodes.jsonl --output-dir reports/unordered --event-order unordered --no-allow-goal-only-success
```

Check `event_order` and `allow_goal_only_success` in each report entry under `episodes[]`. Newly frozen standalone tasks store both effective values and set `validation.scoring_frozen: true`. Replay rejects overrides that differ from those values. To change the policy, freeze the original suite again in a new directory.

Older snapshots may lack the freeze marker. Keep their original layout and replay via `suite.yaml`. The evaluator uses the instance paths to locate `manifest.yaml` and checks tasks, seeds, files and scoring policies. Copying or renaming the entry file to `replay.yaml` still leaves the saved instances bound to the manifest. Supplying a replacement `task_loader` raises an error. An older task file copied on its own carries no indication that it was frozen.

## Migrate older tasks and exchange them across versions

The loader rejects scoring options at the task root or inside a named path. All reference paths in an episode share the experiment’s scoring policy. Set `interface: replay` explicitly on the suite when standalone tasks carry extra top-level descriptions.

The loader asks you to migrate handwritten standalone tasks that specify `unordered` or enable goal-only success under `validation`. Move `event_order` and `allow_goal_only_success` out of the task and into the top-level `validation` mapping of the [suite file](collections/suite-reference.md), or pass the options in Python or on the command line. Keep `required_events` or `reference_paths` and their evidence conditions in the task. Explicit defaults (`ordered` and `false`) remain compatible.

`TaskSpec.to_dict()` omits both options for ordinary, unfrozen tasks that use the defaults. If your script creates a copy with a nondefault policy, for example with `task.with_scoring_policy(event_order="unordered")`, exporting that copy preserves both effective values and writes `validation.reference_paths` as `{schema_version: '1.0.1', paths: [...]}`. Version 1.0.0 rejects this format.

Use **PivotBench 1.1.0 or later** to replay nondefault policies and analyze their [reports](report-fields.md). Standalone freeze manifests use version `1.0.1` if any task uses a nondefault policy. With only default policies, the path list and manifest version `1.0.0` are preserved.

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

Replay moves each input `milestone_reward` to `reported_milestone_reward` for reference only. This field cannot serve as a matching condition and contributes nothing to `total_reward`. Replay rejects a record if both fields are present with different values. Interactive runs keep the original `milestone_reward` on the step that paid it.

Suppose record A originally earned 3 points. After replay, it earns 1 point in a new episode. The 3 moves into `milestone_reward_history` and the current `milestone_reward` is 1. Replaying again keeps the list `[3]` and sets `reported_milestone_reward` to 1. The history list is reserved and cannot be a matching condition. All amounts must be finite numbers.

With no reference path, settlement reuses the validated log prefix. An unpaid follow-up keeps an imported amount in `reported_milestone_reward`. If follow-up B carries a previous bonus of 7, the step pays no additional 7 points and the log identifies that amount as historical.

Without a reference path, step settlement deduplicates milestones by event type and target. Omitting the scoring options, spelling out both defaults or including only unrelated labels gives the same result. Imported `credited_event_id` values do not affect these payments. Two A records for the same target with different old IDs earn 2 then 0 for a bonus of 2. With the original A → A path, both positions can earn a bonus. String targets are distinct from numbers and null. Numeric targets `1` and `1.0` are equal.

Ordinary paths can alternate between omitted and explicit defaults within an episode. The effective policy must stay fixed. Versioned path exports still require both settings. For nonempty array targets, retries, attempt summaries and pathless payments compare elements by value. Python tuples match the corresponding JSON arrays. Booleans remain distinct from numbers.

Decision steps start at 1. A reset may use 0. Keep records in nondecreasing `step` order and assign the same number to all records from one decision. PivotBench infers missing steps from record order.

`replay`, `evaluate_suite` and `evaluate_stream` validate and match each record, then build one full snapshot at the end of each episode. For occasional progress checks on a long log, call `Episode.append` for each record and read `episode.result` when needed. See the [Python API](api.md).

Reports retain events beyond the budget. Only records within the effective budget contribute to progress, scores and [failure and recovery statistics](failure-analysis.md). Use the original task definition, scoring options, budget and weights when checking a result.
