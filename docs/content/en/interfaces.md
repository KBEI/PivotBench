# Choose an integration

[简体中文](../zh/interfaces.md)

Use `easy_train_00` from the [quick start](quickstart.md). Choose an interface by the data your agent receives and returns at each step. Check the feedback loop with a two-step trial, then evaluate all five instances.

## Choose by inputs and outputs

| Agent paradigm | Interaction setting | Interface | Input → output per step |
| --- | --- | --- | --- |
| [Rule](agentic.md) | PA | Agentic | Public observation and catalog → action ID |
| [RL](rl.md) | PA | RL | Numeric vector → four integer coordinates |
| [LLM](llm-actions.md) | PA | Agentic | Text and catalog → model-selected ID |
| [LLM](open-tool.md) | CLI | OpenTool | Text and tool definitions → structured tool call |

The two settings are predefined-action (PA) and command-line (CLI). The built-in process adapter supports `closed_action` and `open_tool`. Use the [Python interface for RL](rl.md) and handle any inter-process communication in the policy adapter. See [Core Concepts](concepts.md) for the distinction between a regime and an interface.

## Where to start

- **Python policy** — Prepare the shared runner and frozen instances in [the interaction loop](agent-loop.md), then follow one tutorial above. After the trial, [generate a batch report](agent-batch.md).
- **Separate program** — If the program reads and writes JSON lines, see [external process integration](external-policy.md).
- **Custom loop** — See the [Python API](api.md) for resets, steps and visibility filters.
- **Validated event logs** — Use [offline replay](replay.md) to calculate progress directly.

## What the examples verify

The three PA tutorials express the same wait decision in different formats. The CLI tutorial checks that the model receives tool feedback at the next step.
