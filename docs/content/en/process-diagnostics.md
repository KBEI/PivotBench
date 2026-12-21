# Tasks, stages and events

[简体中文](../zh/process-diagnostics.md)

Use the rule-based run of `easy_train_00` from [your first report](reports.md). All five episodes succeeded. The episode with seed 42 took ten steps to meet eight requirements. Where did the two extra steps occur?

## Task level

Find the episode by `scenario_id` and `seed` in the `episodes` array of `benchmark_report.json`. Use `selected_path_id` to look up the scored path in `path_progress`.

| Field | Seed 42 | Interpretation |
| --- | --- | --- |
| `success` | `true` | The task succeeded |
| `completed` / `required` | 8/8 | The episode met every requirement on the scored path |
| `steps` | 10 | The agent made ten decisions |

For an incomplete episode, `completed` counts the requirements met. Check the scored path and the total number of requirements before comparing episodes.

## Stage level

`stage_completion` gives the fraction completed in each stage. `first_incomplete_stage` identifies the earliest unfinished stage. Here all four stages reached 100% and the final status is `done`. The credited step numbers reveal which two stages took an extra step.

| Stage | Required events | Credited steps | Uncredited steps |
| --- | ---: | --- | --- |
| Discovery | 3 | 1, 2, 4 | 3 |
| Initial access | 3 | 5, 6, 7 | — |
| Lateral movement | 1 | 8 | — |
| Objective completion | 1 | 10 | 9 |

In the suite summary, `process_diagnostics.stage_episodes` gives the episode count for each stage. The `stop_counts` totals include completed episodes. Filter for `success=false` when studying failures alone.

## Event level

Compare `success` and `credited` in `events`. The operation at step 3 failed, leaving progress at 2/8. Step 4 earned credit and progress resumed. The operation at step 9 succeeded, but the final requirement was met only at step 10.

When `completed < required`, `required_event_ids[completed]` identifies the first unmet requirement on the scored path. Inspect the records by `step` and use [failure and recovery analysis](failure-analysis.md) to check whether an operation failed and whether progress resumed.
