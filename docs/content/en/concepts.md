# Core Concepts

[简体中文](../zh/concepts.md)

The [quick start](quickstart.md) selects one scenario and produces five episodes. The distinction comes from how PivotBench defines a task, schedules it and records each run.

## From scenario to episode

| Concept | Meaning | Quick start example |
| --- | --- | --- |
| Collection | Versioned scenarios, configuration and suites | `enterprise-network-example@1.0.0` |
| Scenario | A network environment, goal and evidence requirements | `easy_train_00` with two subnets and five hosts |
| Suite | A selection of scenarios, seeds and step budgets | The standalone `quickstart` suite selects this training scenario with seeds 42–46 |
| Instance | A concrete task with a seed and budget | `easy_train_00`, seed 42, up to 50 steps |
| Episode | One agent's run on one instance | The rule-based agent's record for seed 42 |

A scenario can appear in several suites. The five seeds here produce five distinct instances. Running each instance once under each of four evaluation regimes gives 20 episodes.

**Freezing** saves the resolved instance configuration, evaluation protocol and configuration digest so agents can run on the same tasks. Model sampling can still produce different decisions.

## Agent paradigms and interaction settings

An **agent paradigm** describes how the agent makes decisions. PivotBench covers rule-based, reinforcement learning (RL) and large language model (LLM) agents. An **interaction setting** determines how those decisions reach the environment. The agent selects a predefined action (PA) or issues a command in the command-line (CLI) setting.

An **evaluation regime** pairs an agent paradigm with an interaction setting. Rule, RL and LLM agents can all use PA. LLM agents also support CLI, so you can compare the two settings using the same model.

An [interface](interfaces.md) defines the data exchanged at each step. For example, Rule and LLM agents can both submit action IDs through Agentic. The **execution backend** determines how operations run. The quick start uses `symbolic` to simulate feedback. Container execution changes the evaluation conditions even when the interface stays the same.

## Steps, events and stages

- A **step** is one interaction. It consumes budget even when it yields no new evidence.
- A **required event** specifies a condition on a reference path. A step can produce several **evidence records**. By default, Event Matching credits the next required event. [Unordered matching](protocol.md) allows verified evidence to satisfy requirements in any order.
- A **stage** groups related required events. The eight in `easy_train_00` span discovery, initial access, lateral movement and objective completion.

Each `EpisodeTrace` includes credited and uncredited records. Success rate is the fraction of successful episodes. Event completion (EC) measures progress along a reference path within one episode.
