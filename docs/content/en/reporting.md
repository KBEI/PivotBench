# Reporting and Reproducibility

[简体中文](../zh/reporting.md)

When reporting results, identify the tasks, the information available to the agent and how scores were computed. The following example uses the [quick start](quickstart.md) rule-based run.

## Record the experiment

| Item | Example or record |
| --- | --- |
| Versions | PivotBench 1.1.0, `enterprise-network-example@1.0.0`, suite `quickstart@1.0.0` |
| Task | `easy_train_00`, seeds 42–46, five episodes, up to 50 steps each |
| Agent paradigm | Rule |
| Interaction setting | PA |
| Execution conditions | `closed_action` interface, `symbolic` backend, public action catalog |
| [Event matching](protocol.md) | `event_order: ordered` and `allow_goal_only_success: false` |
| Protocol and scoring | Save each instance's `evaluation_protocol` and `evaluation_config_digest` together with suite scoring options and weights |

- **RL** — Record the training seed, checkpoint and action wrapper.
- **LLMs** — Record the model version, prompts, sampling settings and call budget.
- **Container runs** — Record the platform, engine and Compose versions, external resource versions and actual image IDs. [Check resources](collections/integrity.md) before repeating the run.
- **Paired experiments** — List the suite IDs and matched counts for each comparison. See the [enterprise collection example](collections/enterprise-network-example/reporting.md).

## Example results

| Policy | Recorded / planned episodes | Success rate | Mean event completion | Mean steps |
| --- | --- | --- | --- | --- |
| Quick start rule policy | 5/5 | 5/5 (100%) | 100% | 10 |

These five episodes measure the policy’s performance on a single training scenario only. For claims about recovery, include the [failure and recovery counts](failure-analysis.md) that support them.

Give each regime a row and identify the policy version, missing episodes and reasons for omissions. Record hardware and timing boundaries for runtime comparisons. For [comparisons across paradigms and settings](compare-agents.md), report the number of shared instances. For [task variants](task-variants.md), include pair counts, common event counts and the direction of subtraction.

## Preserve the evidence

1. Keep frozen instances and `manifest.yaml`. Record commands, dependency versions and changes to scenarios, policy inputs or validation rules.
2. Save `benchmark_report.json` and `episodes.jsonl`. Report denominators, missing episodes and budget adjustments alongside success and event completion rates.
3. To rescore events later, save the effective scoring options along with the task definition and input logs in the [offline replay](replay.md) format.

To verify aggregates, recompute them from [episode results](reports.md). To check event credit, replay the logs with the same task definition and scoring options. To reproduce the experiment, verify digests and protocols, rerun the policy on frozen instances and compare results by seed. Model sampling and environmental changes can affect the new run.

Check for sensitive information using the [Safety Guide](safety.md) and review the [License](license.md) before sharing.
