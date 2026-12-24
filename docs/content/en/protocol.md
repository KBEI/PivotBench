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
3. Event matching. Within the step budget the matcher processes eligible records in order. By default, each path checks its first unmet requirement. One record can advance each path by at most one position.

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

## Choose event order and success criteria

For standalone replay, describe one reference path with `validation.required_events` or one or more paths with `validation.reference_paths`. This `letters.yaml` defines A → B → C → D.

```yaml
scenario_id: letters
validation:
  required_events:
    - {type: A, event_id: A}
    - {type: B, event_id: B}
    - {type: C, event_id: C}
    - {type: D, event_id: D}
```

Reuse the same task and records across experiments by changing the arguments to `replay()` in your script. You can also set the options on the [command line](replay.md) or in the [replay suite](collections/suite-reference.md).

- **Event order.** The default `event_order` is `ordered`, as illustrated above. With `unordered`, any requirement can be met early, including D. For each path the matcher pairs records and requirements one to one, satisfying as many requirements as possible. When conditions overlap, later records may change earlier assignments. Each requirement earns credit once. Repeated requirements still need separate records. The log always keeps the original order.
- **Task success.** By default, `allow_goal_only_success` is `false` and success requires a complete path. When set to `true`, an eligible, successful record within budget can establish success on an incomplete path if it carries `verified: true` and meets all matching conditions of a path's final requirement. Keep the default when the goal cannot be verified independently.

With goal-only success enabled, every final requirement must specify a nonempty `type` other than `reset`. Loading fails if a final requirement has the same or broader matching conditions than any nonfinal requirement, even on another path. Changing `event_id`, descriptions or stage labels, or adding eligibility flags such as `success: true` or `verified: true`, cannot distinguish a goal.

A `step` condition still constrains matching, but the matcher can infer a missing step number. If an earlier requirement is `{type: X}`, a goal of `{type: X, step: 2}` is therefore ambiguous. Use `{type: X, state: confirmed}` if the evidence producer independently checks and records that state.

Assume D independently verifies the goal. Each cell gives the task outcome and event completion. The last two columns enable `allow_goal_only_success`.

| Recorded events | Ordered | Unordered | Ordered with goal-only success | Unordered with goal-only success |
| --- | --- | --- | --- | --- |
| A → B → C → D | Pass 100% | Pass 100% | Pass 100% | Pass 100% |
| A → C → B → D | Fail 50% | Pass 100% | Pass 50% | Pass 100% |
| A → D | Fail 25% | Fail 50% | Pass 25% | Pass 50% |
| A → B → C | Fail 75% | Fail 75% | Fail 75% | Fail 75% |

For A → D in the last column, B and C are missing, so event completion stays at 50%. When both the path and goal are complete, the episode counts once and `success_reason` is `path_completed`. Try the [offline replay example](replay.md) to check the result.

### Scoring precedence for standalone replay

PivotBench resolves each option independently, from highest to lowest priority. Python or command line → [suite reference file](collections/suite-reference.md) → referenced or standalone suite → framework defaults (`ordered`, `false`).

For example, suppose the suite allows goal-only success and the script specifies only unordered matching. A → D succeeds with 50% event completion. Passing `allow_goal_only_success=False` in the same script changes the result to failure and leaves completion at 50%.

### Comparing versions

The default policy still requires a complete ordered path. During step settlement, 1.0.0 missed eligible records following the primary record in the same decision. For a path A → B with primary record A followed by B in one step, 1.0.0 reported 50% at that step. Version 1.1.0 reports 100% and success, matching replay of the complete log. Preserve step numbers, record order and original rewards when replaying historical runs under a common version.

Run `python -B -m pytest tests/test_default_compatibility.py` from the source tree to check the defaults. The test always verifies baseline digests generated with 1.0.0. When a sibling 1.0.0 source directory is available, it also compares individual cases in separate processes. A separate check covers the corrected handling of same-step follow-ups.

## Multiple reference paths

Ordered matching counts the credited prefix. Unordered matching counts all matched requirements. Each path tracks its own completion fraction. Credits from different paths cannot be combined. If A has 3/6 and B has 2/3, B wins on fraction. Ties follow declaration order. Completing any path establishes success.

- `selected_path_id` identifies the final scoring path. `events[].credited` reflects that final choice.
- `path_progress` retains all paths. `events[].path_credits` shows which paths each record advanced.
- `comparison_path_id` identifies the path for [task comparisons](task-variants.md). A single path can be selected automatically. Designate one in advance for multi-path comparisons.

In either order, paths that share a milestone `event_id` pay its reward only once per episode, even if the selected path changes. Two requirements with distinct IDs can each earn a reward even when their conditions overlap.

After an unordered reassignment, find the newly satisfied requirement on the selected path. The `type` of the record now paired with that requirement determines the bonus in `rewards.milestones`. The environment pays it on the current step. For example, if a new B record frees an earlier A record to satisfy a second requirement, the current step earns the bonus for A.

If you omit `event_id`, the evaluator uses `path_id:index` with a zero-based index. For example, the first requirement of path `A` gets `A:0`. Choose a different ID for a milestone on another path if it should earn a separate reward.

## Information boundaries

[Episode runners](agent-loop.md) supply public observations and permitted actions or tool definitions. The evaluator retains full events, reference paths and internal grading state. For a manual loop apply the [Python API](api.md) filters. Record catalog visibility, extra hints and masking when comparing policies.

Rewards and event credit are computed separately. See [evaluation metrics](evaluation.md) for aggregation across episodes.
