# Difficulty levels

Each difficulty has ten canonical test scenarios. The metadata fields `semantic_length` and `procedural_length` give the milestone and event counts shown below. Actual step counts depend on the agent’s decisions.

| Level | Hosts | Subnets | Step limit | Milestones | Required events | Credential depth |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | 5 | 2 | 50 | 3 | 8 | 0 |
| Medium | 15 | 3 | 75 | 5 | 12 | 1 |
| Hard | 25 | 4 | 100 | 7 | 16 | 2 |

In `easy_test_00`, three milestones expand into eight required events. The report counts required events in `required_milestones` and credited events in `milestones_completed`. The denominator for event completion is eight.

## Choosing a level

- **Check integration** — Use an Easy training task to inspect observations, actions and reports.
- **Assess scaling** — Report canonical test results separately at each level together with the corresponding step limit.
- **Study branching or replanning** — Select a Medium or Hard structural variant. Canonical tests have `branch_factor` 1. Some structural variants have 2. Paths can also become shorter, so the event counts above do not apply universally.

See [scenario splits](splits.md) for counts and [paired scenarios](pairs.md) for comparison conditions.
