# Paired scenarios and controls

Use the canonical test as the baseline to compare a policy’s progress across variants.

| Question | Comparison | Interpretation |
| --- | --- | --- |
| Can the policy still obtain the same evidence when surface details change? | `test` and `perturb` at one level | Compare outcomes, stages and shared events per pair |
| Can the policy adapt to changed dependencies? | Medium or Hard `test` and one `ood` variant | Report variant completion separately and compare common events |

## Match episodes

For example, `easy_test_00` and its corresponding surface variant share a `pair_id`. Each ID has five seeds. Match seed 42 only to seed 42 on the other side. In this example, matching each of the ten standard scenarios to its surface variant across five seeds yields 50 episode pairs.

Record the collection version, difficulty, method, model seed, interface and backend. Compare variants separately to avoid duplicate keys.

## Why measure common events?

Suppose a variant keeps the original eight requirements and adds two. Completing just the original eight gives 100% overall completion on the original task and 80% on the variant. Common-event completion is 100% on both. The difference comes from the two new requirements.

[Run a paired experiment](experiments.md) to check the 50 pairs. See [task variant analysis](../../task-variants.md) for the common-event calculation and handling of missing pairs.
