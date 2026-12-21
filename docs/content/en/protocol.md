# Protocol and event matching

[简体中文](../zh/protocol.md)

In the [first report](reports.md), step 9 of `easy_train_00` succeeded without advancing the task. To understand the distinction, examine the task requirements, evidence source and event order.

## Fix the evaluation conditions

A scenario declares `evaluation_protocol` directly or inherits `defaults.evaluation_protocol`. This example uses `standard@1.0.0`. Enterprise tasks without a declaration default to `custom@1.0.0` with strict RL action semantics enabled by default. Configuration selects the protocol independently of names, descriptive labels and resource providers.

[Freezing](agent-loop.md) records the canonical protocol, seed, step ceiling and configuration digest. All three interfaces inherit the frozen seed. Reloading checks the digest and prevents repeated perturbations.

You can lower `max_steps` for one episode. If a 50-step instance runs with a 5-step cap, observations, LLM prompts, RL step fractions and scoring all use 5. Completing the task on step 5 counts as success. Otherwise the episode is truncated. Omit `max_steps` at the next reset to restore the limit set at load time. Compare effective budgets in the reports even when configuration digests match.

Keep `manifest.yaml` and the instances together. Check external checksums from a trusted source when exchanging them. Record the suite version, interface, metric selection and score weights separately. Freeze again after changing task resources and record the new digest.

## From operation to credit

1. **Execution.** The environment returns results and feedback. One decision can produce several records.
2. **Evidence validation.** The [check for each interaction setting](how-it-works.md) verifies evidence against task requirements. A model's claim, tool output or submission alone cannot establish completion. [Offline replay](replay.md) relies on the producer to validate evidence first.
3. Event matching. Within the step budget the matcher processes eligible records in order. Each path checks its first unmet requirement. One record can advance each path by at most one position.

Credit requires a record to pass the source and evidence checks and explicitly set `success` to the boolean `true`, even when the requirement specifies only an event type. A true `blocked` or `blocked_by_defense` flag or a nonempty `failure_reason` takes precedence and signals failure. A record with no `success` field and no failure signal earns no credit and counts as neither a success nor a failure.

Matching distinguishes JSON booleans from numbers, so `true` cannot satisfy a numeric condition of `1`. When specified, `event_id` must be unique within a path and present on every requirement. Event IDs and stage labels describe the path and do not serve as execution evidence.

Suppose a path requires E1, E2, E3 and E4 in that order. All records below have passed verification.

| Step | Record | Credit | Progress | Decision |
| --- | --- | --- | --- | --- |
| 1 | E1 | Yes | 1/4 | First requirement met |
| 2 | E1 | No | 1/4 | E2 is next |
| 3 | E3 | No | 1/4 | E2 still missing |
| 4 | E2 | Yes | 2/4 | Earlier E3 receives no retroactive credit |
| 5 | E3 | Yes | 3/4 | Now in order |
| 6 | E4 | Yes | 4/4 | Task complete |

A task may itself require two similar checks, as in the [gateway recheck](collections/suites.md). Declare two distinct requirements and satisfy them with successive eligible records.

## Multiple reference paths

The credited prefix of a reference path is the uninterrupted sequence of credited required events from its start. Each path tracks its own prefix. If A has 3/6 and B has 2/3, B wins on fraction. Ties follow declaration order. Completing any path establishes success.

- `selected_path_id` identifies the final scoring path. `events[].credited` reflects that final choice.
- `path_progress` retains all paths. `events[].path_credits` shows which paths each record advanced.
- `comparison_path_id` identifies the path for [task comparisons](task-variants.md). A single path can be selected automatically. Designate one in advance for multi-path comparisons.

## Information boundaries

[Episode runners](agent-loop.md) supply public observations and permitted actions or tool definitions. The evaluator retains full events, reference paths and internal grading state. For a manual loop apply the [Python API](api.md) filters. Record catalog visibility, extra hints and masking when comparing policies.

Rewards and event credit are computed separately. See [evaluation metrics](evaluation.md) for aggregation across episodes.
