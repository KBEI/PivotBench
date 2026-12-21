# Report field reference

[简体中文](../zh/report-fields.md)

These paths refer to `benchmark_report.json` with `report_schema_version = "1.0.0"`. Brackets `[]` denote an array element. Start with the [`easy_train_00` walkthrough](reports.md) for a worked example.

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

## One episode

These fields are relative to `episodes[i]`. For example, `episodes[i].metrics.event_completion_rate` is EC for one episode.

Custom labels stay under `metadata`. Standard grouping and comparison fields also appear on the episode. The evaluator computes stage completion, stopping points and failure summaries. Task metadata cannot supply them. Interactive runs derive their configuration digest and scenario seed from the loaded configuration.

| Field | Interpretation |
| --- | --- |
| `scenario_id`, `instance_id`, `seed` | Episode alignment keys. Instance IDs may be absent |
| `family_id`, `instance_kind` | Task family and instance type for grouping and degradation |
| `metadata.evaluation_protocol`, `metadata.evaluation_config_digest` | Protocol and digest of the loaded interactive task. Check `max_steps` separately for shorter runs. Standalone replay does not generate an interactive configuration digest |
| `metadata.configuration_frozen`, `metadata.scenario_seed` | Whether a frozen instance was loaded and the seed used for configuration. For unfrozen tasks, check external resource versions separately. See `seed` for the reset seed |
| `interface`, `execution_backend`, `public_action_catalog` | Interface, execution backend and catalog visibility at policy reset |
| `steps`, `max_steps` | Steps used within budget and the effective limit for this episode |
| `scenario_max_steps` | Original scenario limit, or the limit at freeze time for a frozen instance. If absent, the suite or loader supplies it. Standalone replay uses the replay budget |
| `total_reward`, `success` | Cumulative reward and task outcome |
| `metrics`, `tool_stats` | The episode metric `wall_clock_seconds` covers the decision loop. OpenTool reports time spent inside its tool runtime separately in `tool_stats.wall_clock_seconds` |
| `selected_path_id`, `comparison_path_id` | Final scoring path and designated comparison path |
| `path_progress[id]` | `completed`, `required`, `required_event_ids`, `credited_positions` and path EC |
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
| `matched_required_event_index`, `next_required_event_index` | Zero-based matched and next positions. On completion the next position equals path length. Check `credited` for credit. A match index alone is insufficient |
| `path_credits` | Positions matched on each path by this record |

## Diagnostic summaries

| Top-level field | Interpretation |
| --- | --- |
| `process_diagnostics` | Read `stage_completion` with denominators in `stage_episodes`. `episodes` counts episodes with stage diagnostics. `stop_counts` and `modal_stops` include completions and ties. Recovery counts cover all episodes |
| `stage_milestones[]` | By family and stage. `completed` can sum fractional completions. `average_first_step` records mean first progress within a stage |
| `event_completion[]` | Grouped by scenario, selected path, event and stage sequences. `event_index` starts at one. `episodes` gives the row denominator |
| `failure_modes` | `total_failures` and `by_mode` count failed episodes separately from failed records |
| `degradation` | `degradation_gap` uses complete pairs, while `perturbation_curve` includes every episode |
| `visualizations` | Data for `milestone_progress_curve`, `failure_heatmap` and `degradation_curve` |
| `stealth_proxy_definition` | Penalty weights for the domain stealth proxy |

## Missing fields

An empty `scoring_profile` enables all metrics. When groups are specified, JSON `aggregate` and episode `metrics` are filtered by enabled groups. For example, the quick start omits `token_cost`. Grouped diagnostics are built before filtering and JSONL can retain additional episode metrics. Check for field presence before reading.

Passing a suite to the report writer recomputes composite scores with its weights. Without a suite or explicit weights, the writer inherits a single effective weighting from the traces and rejects mixed weights. Use the same suite for all three outputs. See [batch evaluation](agent-batch.md).
