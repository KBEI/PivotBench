# Evaluation metrics

[简体中文](../zh/evaluation.md)

Start with success rate and mean event completion. Add efficiency, stability or domain measures that address the research question. The five seeds of `easy_train_00` cover a single training scenario. Report task count, episode count and budget with each rate.

## Task and progress

| Measure | Calculation | Report location |
| --- | --- | --- |
| Success rate | Successful episodes divided by all episodes | `aggregate.success_rate` |
| Path completion rate | Episodes completing at least one full reference path divided by all episodes | `aggregate.path_completion_rate` |
| Goal-only success rate | Episodes that succeeded on verified goal evidence without completing a path divided by all episodes | `aggregate.goal_only_success_rate` |
| Mean event completion (EC) | For each episode, divide the number of credited requirements by the number of required events on the selected path. Average these fractions with equal episode weights | `aggregate.event_completion_rate` |
| Stage completion | For each episode, divide the number of credited requirements in the stage by the total requirements in that stage, including those never reached. Average over episodes containing the stage | `process_diagnostics.stage_completion` |
| Individual event completion | Fraction reaching that requirement among episodes sharing the scenario, selected path, event sequence and stage sequence | `event_completion[].completion_rate` |
| First incomplete stage | Stage of the first unmet requirement on the selected path, or `done` on completion | `episodes[].first_incomplete_stage` |

Rates range from 0 to 1. Episodes with 1/2 and 6/8 have mean EC of 62.5%. Pooling events gives 7/10 and weights the longer path more heavily. Without a reference path, episode EC falls back to the success flag. For incomplete stage labels use [path progress](report-fields.md).

For tasks with reference paths, a successful episode counts either toward path completion or toward goal-only success. An incomplete path keeps its actual EC and its first incomplete stage. When filtering metrics, enable `scoring_profile.outcomes` for the two rates and `scoring_profile.success` for overall success. See [scoring options](protocol.md).

## Efficiency and cost

The following `aggregate` values average across episodes, including failures. Early failure can shorten a run. For efficiency comparisons, also report the subset where both agents succeeded and its size.

| Field | Interpretation |
| --- | --- |
| `average_steps`, `average_reward` | Decisions and cumulative environment reward. Reward configuration affects the latter |
| `average_wall_clock_seconds` | Mean duration of the decision loop, including policy inference and environment interaction. Setup and cleanup are excluded. Offline replay is untimed |
| `average_token_cost` | Estimate based on character counts of raw observations and action JSON. It excludes other prompt content. Use provider usage for billing |
| `average_command_count` | Mean number of command executions. One execution can generate several verification records |
| `average_retry_count` | Mean retry count. When estimated from execution records, each consecutive repeat of the same action type and target counts once, even if the previous action succeeded. Check request logs separately for model API retries |
| `invalid_action_rate` | Fraction of included records that [failed or were blocked](failure-analysis.md). The calculation uses structured fields and ignores message text |
| `tool_error_rate` | Tool errors divided by command count when tool execution or verifier records exist, otherwise by the included action record count. The denominator is at least one |

For seed 42 of the [rule baseline](reports.md), 10 steps produced 11 included records with one failure. The `invalid_action_rate` is 1/11, about 9.09%. A later record earned credit, so the recovery rate is 1/1.

## Units of stability measures

With `perturbation_robustness` enabled, the report computes a success rate for each evaluation seed across its scenarios. These rates match `grouped_metrics.by_seed`.

- `cross_seed_success_std` measures variation across evaluation seeds. It is the population standard deviation of the seed-level success rates.
- `worst_seed_success_rate` is the lowest of these rates.
- `perturbation_robustness_score` equals mean EC multiplied by (1 − that standard deviation).

If both seeds succeed on one of two scenarios, the minimum is 50% and the standard deviation is zero. Mean EC still uses all episodes. The report omits these three measures if any evaluation seed is missing. When calling `aggregate_metrics` directly with episode metrics, supply `seeds` in episode order. Use [paired analysis](task-variants.md) to study task changes.

## Domain measures and weights

For penetration testing, `average_attack_score` combines success, EC, efficiency, a stealth proxy and cost with default weights of 67, 13, 10, 7 and 3. Efficiency is `max(0, 1 − steps / max_steps)`. See `stealth_proxy_definition` for penalty weights. The cost score uses estimated consumption relative to a budget, defaulting to 128 times the step limit without a positive token budget.

Custom weights are summed directly, so their sum sets the maximum score. `defense_profile` can expose domain measures such as detection rate and response latency. For gateway policy checks, prioritize success, stage progress and costs with clear task interpretations.

Interactive tasks can specify threat record types in `defense.threat_actions`. Omitting this list and using standalone replay both select the default types. Records marked `benign=true` are excluded from threats.

The defense profile reports `detection_rate` as the fraction of threat records covered by alerts. Each valid alert refers to the latest preceding threat at the same step and target. Duplicate alerts count once per threat. False positives and failed alerts are excluded. `attack_disruption_rate` is the fraction of all threats blocked. Both rates are zero when there are no threats. The stealth proxy uses `detection_event_rate`, the number of alert records divided by the number of records included in the metrics.

For service availability, supply `availability` as a finite fraction from 0 to 1. The episode metric averages the included records that carry this field. With no measurements it defaults to 0, so check for observations before interpreting the value.

The suite's `scoring_profile` controls metric visibility in JSON. Consult the [field reference](report-fields.md) before treating a missing field as zero.
