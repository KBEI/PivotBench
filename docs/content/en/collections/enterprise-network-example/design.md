# Tasks and scenario design

A scenario defines a goal and the evidence needed to earn credit. A suite selects scenarios and sets the conditions for each episode.

## Understand the task

Each task defines a verifiable goal and ordered conditions for progress. Target services can coexist with similar decoys. Two episodes can both produce responses while earning different credit because the sources differ.

The [example scenario](example.mdx) groups eight required events into four stages. The first incomplete stage in the report points to the unmet requirements.

## Sources and profiles

The collection’s [`manifest.yaml`](../../../../../scenarios/enterprise-network-example/manifest.yaml) maps each difficulty to a shared profile. All three profiles declare `standard@1.0.0` in `defaults.evaluation_protocol`. Each scenario supplies its own instance parameters.

| Directory | Contents |
| --- | --- |
| `sources/` | Instance parameters organized by difficulty and split |
| `profiles/` | Defaults shared by scenarios at the same difficulty |
| `suites/` | Scenario order, seeds, step budgets and scoring options |
| `metadata/` | Scenario statistics, split membership and file checksums |

[Collection directory layout (English README)](../../../../../scenarios/enterprise-network-example/README.md)

## What agents can see

In this release the public action catalog contains simulated credentials and descriptive `payload_ref` labels. Record which policies received it when [comparing interfaces](../../interfaces.md).
