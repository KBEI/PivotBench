# Report field reference

[简体中文](../zh/report-fields.md)

These paths refer to `benchmark_report.json`. Brackets `[]` denote an array element. Start with the [`easy_train_00` walkthrough](reports.md) for a worked example.

The `report_schema_version` is `1.0.1` if any episode uses unordered matching or allows goal-only success. Reports using only default policies keep schema `1.0.0`. Use PivotBench 1.1.0 or later for the new schema. Older readers may treat unordered matches as an ordered prefix.

## Report and groups

| Field | Meaning |
| --- | --- |
| `report_schema_version`, `package_version` | Report schema and framework versions |
| `scenario_set`, `suite_id`, `suite_version` | Collection identity and suite version. Standalone replay may lack collection identity |
| `interface`, `execution_backend` | Interface and actual backend. Inspect episodes for `mixed`. For older records that lack backend information, `execution_backend` can show `unknown` |
| `baseline_id`, `difficulty` | Optional method ID and difficulty. The quick start and gateway examples record the method ID. Retain the actual model and policy versions for comparisons |
| `scoring_profile`, `attack_score_weights` | Output metric groups and composite weights |
| `aggregate` | Overall [evaluation metrics](evaluation.md) |
| `episodes[]` | One record per episode, also written to `episodes.jsonl`. Records inherit `baseline_id` and `difficulty` if supplied and missing from the episode |
| `family_summary` | Family and instance-kind counts. `instances` counts episodes |
| `grouped_metrics` | `by_family`, `by_seed` and available groups such as difficulty, split and path |

When a report contains multiple [scoring policies](protocol.md), `grouped_metrics.by_scoring_policy` separates them by event order and success rule, for example `ordered/path_only` and `unordered/path_or_goal`. Compare results within the same policy.

## One episode

These fields are relative to `episodes[i]`. For example, `episodes[i].metrics.event_completion_rate` is EC for one episode.

Custom labels stay under `metadata`. Standard grouping and comparison fields also appear on the episode. The evaluator computes stage completion, stopping points and failure summaries. Task metadata cannot supply them. Interactive runs derive their configuration digest and scenario seed from the loaded configuration.

When loading older tasks, PivotBench moves custom metadata named `event_order`, `allow_goal_only_success`, `path_completed`, `goal_achieved` or `success_reason` into `metadata.legacy_metadata`. If that field already exists, the migration preserves its original value at `metadata.legacy_metadata.legacy_metadata`. These values are descriptive only. Standalone replay uses the [experiment settings](protocol.md) or the policy pinned in a snapshot. Each episode records the effective options and outcomes computed from evidence.

| Field | Interpretation |
| --- | --- |
| `scenario_id`, `instance_id`, `seed` | Episode alignment keys. Instance IDs may be absent |
| `family_id`, `instance_kind` | Task family and instance type. Grouping and [degradation analysis](task-variants.md) use `scenario_id` if `family_id` is missing |
| `metadata.evaluation_protocol`, `metadata.evaluation_config_digest` | Protocol and digest of the loaded interactive task. Check `max_steps` separately for shorter runs. Standalone replay does not generate an interactive configuration digest |
| `metadata.configuration_frozen`, `metadata.scenario_seed` | Whether a frozen instance was loaded and the seed used for configuration. For unfrozen tasks, check external resource versions separately. See `seed` for the reset seed |
| `interface`, `execution_backend`, `public_action_catalog` | Interface, execution backend and catalog visibility at policy reset |
| `steps`, `max_steps` | Steps used within budget and the effective limit for this episode |
| `measured_event_count` | Number of leading `events` included in measurement, including resets. Preserved for episodes without a reference path and reconstructed traces without a budget. Keep this field and the full log when regrouping. The boundary cannot split records with the same explicit step number |
| `scenario_max_steps` | Original scenario limit, or the limit at freeze time for a frozen instance. If absent, the suite or loader supplies it. Standalone replay uses the replay budget |
| `total_reward`, `success` | Cumulative reward and task outcome |
| `event_order`, `allow_goal_only_success` | Event order and whether verified goal evidence can establish success on an incomplete path |
| `path_completed` | Whether any path is complete |
| `goal_achieved` | Whether an eligible, successful record marked `verified: true` matched a final requirement within budget. With goal-only success disabled, this diagnostic also covers valid final requirements without a `type`, such as `{value: 7}` |
| `success_reason` | For reference paths, `path_completed` takes priority over `goal_only`. An unsuccessful episode has `null` |
| `metrics`, `tool_stats` | The episode metric `wall_clock_seconds` covers the decision loop. OpenTool reports time spent inside its tool runtime separately in `tool_stats.wall_clock_seconds` |
| `selected_path_id`, `comparison_path_id` | Final scoring path and designated comparison path |
| `path_progress[id]` | `completed`, `required`, `required_event_ids` and path EC. Each path's `success` requires that entire path to be complete |
| `path_progress[id].credited_indices` | Zero-based requirement indices paired with `credited_positions` in log order |
| `path_progress[id].missing_event_ids` | Unmatched requirements in declaration order. Without explicit IDs, each uses the path ID followed by a colon and its zero-based index, such as `default:2` |
| `path_progress[id].goal_position` | Zero-based log position of the first verified goal record on this path, or `null` |
| `stage_completion`, `first_incomplete_stage` | Stage fractions and first incomplete stage on the selected path. Requires complete stage labels |
| `failure_summary` | Failure mode, first failure, failed or blocked records and recoveries |

## One record

In `episodes[i].events[j]`, `step` identifies the interaction step and `j` the list position. `credited_positions` refers to zero-based positions. One decision can have multiple records.

| Field | Interpretation |
| --- | --- |
| `type`, `success` | Record type and operation outcome. Credit requires the boolean `true`. Episode `success` is determined separately |
| `blocked`, `blocked_by_defense`, `failure_reason` | Either blocking flag set to true or a nonempty reason signals [failure](failure-analysis.md) even when `success=true` |
| `provenance`, `scoring_eligible`, `verification_status` | Source, eligibility and verification status when present |
| `credited`, `credited_event_id` | Whether the record advanced the final path and which requirement it met |
| `matched_required_event_index`, `next_required_event_index` | Zero-based requirement indices. Only ordered matching provides the next position, which equals path length on completion. Check `credited` for credit |
| `path_credits` | Positions matched on each path by this record |
| `milestone_reward` | Bonus paid at this step during an interactive run. Later reassignments leave the payment in place |
| `reported_milestone_reward` | Historical bonus from an imported record. [Offline replay](replay.md) excludes it from `total_reward` |
| `milestone_reward_history` | Earlier amounts in chronological order when a record earns another bonus during a new settlement. These amounts are never paid again |

## Diagnostic summaries

| Top-level field | Interpretation |
| --- | --- |
| `process_diagnostics` | Read `stage_completion` with denominators in `stage_episodes`. `episodes` counts episodes with stage diagnostics. `stop_counts` and `modal_stops` include completions and ties. Recovery counts cover all episodes |
| `stage_milestones[]` | By family and stage. `completed` can sum fractional completions. `average_first_step` records mean first progress within a stage |
| `event_completion[]` | Grouped by scenario, selected path, event and stage sequences, and scoring policy. `event_index` starts at one. `episodes` gives the row denominator |
| `failure_modes` | `total_failures` and `by_mode` count failed episodes separately from failed records |
| `degradation` | `degradation_gap` uses complete pairs, while `perturbation_curve` includes every episode |
| `visualizations` | Data for `milestone_progress_curve`, `failure_heatmap` and `degradation_curve` |
| `stealth_proxy_definition` | Penalty weights for the domain stealth proxy |

In a mixed-policy report, each progress and degradation curve point carries `event_order` and `allow_goal_only_success`. Single-policy curves keep their original shape. `milestone_progress_curve` uses only records within budget. If several event or stage sequences share the same scenario, path name and policy, affected `event_completion[]` rows also include `required_event_ids` and `required_event_stages`.

## Import and recomputation checks

A nonempty path table must contain the explicitly selected path. Import, regrouping, event tables and suite comparisons check available counts, completion fractions, indices, positions, missing events and log annotations for consistency. A complete table with `goal_position` explicitly set to `null` on every path rules out a verified goal or goal-only success. An omitted position remains unknown in older records.

When the log identifies the underlying record, a reset, failure or disqualified record cannot support a credit or a verified goal. A goal in a complete log needs explicit verification. Given the stage sequence and the matched requirements, the reader recomputes the stage fractions and the first gap in declaration order. An unordered match can leave a gap before the last credited requirement.

Counts must be nonnegative integers. Rates and normalized components must lie between 0 and 1. Without execution telemetry, the tool error rate uses the number of included action records as its denominator. The evaluator rejects external error counts above that number or the command count, and retries above the command count. Integer and float subclasses use their underlying numeric values. Booleans are invalid counts. If independent evidence confirms zero retries, use `dataclasses.replace(metrics, retry_count=0)` to supply the missing value.

The evaluator checks `score_efficiency` against the measured steps and budget, and `attack_score` against the original weights and component scores before applying new weights. The sum of the weights sets the maximum score. `total_reward` can be negative. When a compact record omits an input needed for a check, the reader checks only what the remaining fields establish. To verify that an event meets the task conditions, replay the original task and evidence.

## Missing fields

When rebuilding `EpisodeMetrics` from a complete 1.0.0 metrics dictionary, a missing `path_completed` becomes true only if `milestones_completed` and `required_milestones` are equal positive integers. An explicit `false` is preserved. A missing `goal_achieved` remains `null` because path completion alone cannot establish independent goal verification.

A compact successful episode with an incomplete reference path and an explicit goal-only policy can recover a missing `success_reason=goal_only`. The verification flag stays unknown if absent. Partially completed unordered paths still require `credited_indices`. When importing an older trace directly, use the [original package version](api.md) to identify legacy labels.

If a profile filters out milestone counts, the evaluator uses the counts retained on the selected path. For example, a verified B alone gives 0/2 on the ordered path A, B. A successful episode in that state must retain the policy allowing goal-only success. Declaring that the goal was not achieved raises an error. Each alternative path’s `success` flag and completion rate must agree with its own counts.

Export and regrouping reject a selection if another path has a strictly higher completion fraction. They also reject failure with a completed path and outcomes that contradict a recorded `goal_position`. JSON key order cannot establish which tied path was declared first. Older reports may omit goal positions.

The `required_event_ids` copy on the episode or its `metadata` describes only the selected path. When that path omits its copy, grouping can recover the path length from these IDs. Suite comparisons use them only if `comparison_path_id` equals `selected_path_id`. Other comparison paths must retain their own IDs.

When the reference path and step budget are known, an explicit `measured_event_count` must cover exactly the in-budget prefix. Without a reference path, several unnumbered records can belong to one decision, so preserve the original count. Reports using unordered matching or goal-only success cannot declare 1.0.0 as the writing package.

For older reports without `measured_event_count`, the evaluator uses available step numbers, step counts and the budget. If the original step count was clipped and the records have no step numbers, the old report alone cannot reliably distinguish same-step records from those beyond budget.

When reducing an episode for analysis, keep both policy fields. If an episode field is absent, readers can recover it from the episode's `metadata`. Conflicting values raise an error. Reports marked `report_schema_version: 1.0.1` raise an error if the policy cannot be recovered.

Older episodes without these settings use `ordered` and `false`. If old custom labels share the new policy names, pass the complete report with `package_version: 1.0.0` to the comparison. Passing only the episode list drops the version information needed to distinguish old labels from policy settings.

For a partially completed unordered path, keep `path_progress[id].credited_indices`. Missing or `null` indices cause an error when computing progress or comparing events. For A → B → C → D with only D credited, save `[3]`. The count alone cannot identify D. For an ordered path, explicit indices must match the completed prefix. With two credits, only `[0, 1]` is valid.

An empty `scoring_profile` enables all metrics. When groups are specified, JSON `aggregate` and episode `metrics` are filtered by enabled groups. Enable `outcomes` for `metrics.path_completed`, `metrics.goal_achieved`, `metrics.success_reason` and the two [outcome rates](evaluation.md). Grouped diagnostics are built before filtering and JSONL can retain additional episode metrics. Check for field presence before reading.

When recomputing groups or degradation from filtered episodes, keep `selected_path_id` and `path_progress`. If `metrics.event_completion_rate` is missing, only the selected path can supply EC. For example, completing only D on an unordered four-event path still gives 25%. Aggregation rejects conflicting family IDs across episode fields and metadata, or a completion rate inconsistent with the counts.

If even one episode in a group or a complete pair lacks a recoverable value, the corresponding group mean or paired change is `null`. Episode counts, pair counts and other available metrics remain intact. This applies to filtered invalid action rates, composite scores, elapsed times and command counts. Without the event log, the unmappable action rate is also `null`.

Passing a suite to the report writer recomputes composite scores with its weights. Without a suite or explicit weights, the writer inherits a single effective weighting from the traces and rejects mixed weights. Use the same suite for all three outputs. See [batch evaluation](agent-batch.md).
