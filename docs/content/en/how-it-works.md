# How It Works

[简体中文](../zh/how-it-works.md)

Different agents can attempt the same `easy_train_00` task. PivotBench resolves the task requirements, validates execution results during the episode and uses the evidence to measure progress.

![Inputs, compilation, execution and validation, event credit and diagnostics](../../static/img/figure-2.png)

## 1. Read the task definition

The Scenario Source describes the network, goal and entry points. Runtime Assets provide service templates and container images for container execution. The Suite Definition selects scenarios, seeds, step limits and scoring options. One [quick start](quickstart.md) instance uses `easy_train_00` from `easy/train`, seed 42 and a 50-step limit.

## 2. Compile and freeze instances

The Scenario Compiler combines profile defaults and scenario parameters into an Expanded Config that specifies actions, objectives, evidence rules and required events. The example scripts save them under `frozen/` and record seeds, budgets, protocols and configuration digests in `manifest.yaml`. Reloading verifies the frozen configuration so you can check task conditions across interfaces.

## 3. Execute and validate

Evidence Validation determines which records can earn credit. A **Result Check** compares an action result with the evidence rules. A **State Check** verifies candidate evidence against the actual environment. The quick start uses simulated feedback.

For example, both caches may return data. The final event earns credit only if the source and content both meet the goal conditions.

## 4. Match events

Event Matching assigns credit in both settings. By default, on each reference path a verified record must satisfy the next required event to advance progress. In the rule episode for seed 42, each of the first two steps met one requirement. Step 3 consumed budget but left progress at 2/8. The third requirement remained pending.

The [evaluation protocol](protocol.md) explains how to allow events in any order and when a verified goal can count as success on an incomplete path.

## 5. Diagnose progress and report results

PivotBench records evidence, credit decisions and episode metrics in an `EpisodeTrace`. The [suite report](reports.md) summarizes success rate, mean event completion and stage completion and lets you trace each result back to individual steps.
