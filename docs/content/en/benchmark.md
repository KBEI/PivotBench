# Overview

[简体中文](../zh/benchmark.md)

**PivotBench** is a framework for cross-regime agent evaluation and diagnostics in network environments. A scenario defines a goal and the evidence needed to measure progress. You can compare rule-based, RL-based and LLM-based agents using predefined actions (PA), or compare the same LLM-based agent across PA and command-line (CLI) settings.

## What can you learn from a run?

In `easy_train_00`, a training scenario from [Enterprise Network Example Scenarios](collections/enterprise-network-example/index.md), the agent must identify the target among five hosts on two subnets and retrieve a designated flag from the target cache. A second cache serves as a decoy.

| Level | Question | What to check in this example |
| --- | --- | --- |
| Task | Did the agent finish? | How many of the five episodes reached the goal? |
| Stage | Where did progress stop? | Which stage was incomplete first among discovery, initial access, lateral movement and objective completion? |
| Event | Which steps made progress? | Did the evidence come from the intended target and satisfy the next required event? |

Two agents can both fail the task. One may still be in discovery while the other is a single event away from completion. The success rate alone hides that difference.

## Which tasks fit?

The Enterprise Network Example Scenarios include 165 scenarios for demonstrating task design, cross-regime evaluation and process diagnostics. You can also [build a collection](collections/design.md) for network operations, troubleshooting or access control. New observations, operations or completion criteria may require additional instrumentation, execution logic or validators.

## Where to start

- **First run** — [Install PivotBench](install.md) and use the [quick start](quickstart.md) to generate a report.
- **Choose a task** — Browse the [collection catalog](catalog.mdx).
- **Evaluate your agent** — [Choose an interface](interfaces.md) that matches your policy.
- **Analyze results** — [Read the report](reports.md) to find out where the agent stalled.
