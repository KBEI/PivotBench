# LLM agents in the command-line setting (CLI)

[简体中文](../zh/open-tool.md)

Use simulated feedback from `easy_train_00` to check whether the next model input includes the result of the previous OpenTool call. See [how scoring works](how-it-works.md).

## Check the execution backend first

| Entry point | Default backend | Tools and catalog |
| --- | --- | --- |
| This tutorial's `agent_run.py` and the quick start example | `symbolic` | Simulated feedback, `env_action` and the public catalog |
| Direct `OpenToolBenchmark` construction or the PivotBench CLI with `open_tool` | `docker` | Container execution without that catalog or `env_action` |

Select `execution_backend="symbolic"` in Python or `--dry-run` in the PivotBench CLI. The simulator supports a limited set of responses, such as literal output. Review the [safety guide](safety.md) before changing backends and report these settings separately.

## Check the feedback loop

After [preparing the shared script](agent-loop.md), save `my_tools.py` at the source root. The fixed reply asks the simulator for `demo-ok` without contacting a model service.

```python
from examples.quickstart._lib.llm import Completion, LlmOpenToolPolicy

interface = "open_tool"


class SampleModel:
    model_name = "offline-example"

    def complete(self, *, system_prompt, user_prompt):
        assert "## Available tools" in user_prompt
        print("previous reply visible:", "demo-ok" in user_prompt)
        return Completion(text='{"type": "shell", "cmd": "echo demo-ok"}')


def make_policy():
    return LlmOpenToolPolicy(SampleModel())
```

```bash
python agent_run.py my_tools
```

```text
previous reply visible: False
previous reply visible: True
easy_train_00 42 2 False
0.0
```

The marker first appears in the second prompt. The environment delivered feedback, but the text did not satisfy a required event.

## Connect your model

Use the model configuration in [LLM · PA](llm-actions.md). When reusing its client, keep `interface = "open_tool"` and return `LlmOpenToolPolicy(model)` from the factory. A local model can also implement `complete` and return one JSON object as `Completion.text`.

At reset, read `open_tool_schema`, `visible_entrypoints` and `allow_env_action` from `metadata`. Each tool declares its name in `type` and its arguments in `fields`. Generate replies against the current schema. Required arguments can change by task. The runner includes `benchmark_actions` only if `allow_env_action` is true. The evaluator can inspect `benchmark.tool_schema`.

The example adapter logs an unparseable reply or unknown tool type as `parse_error` and submits empty evidence. Check environment feedback for argument errors. Document any different error handling in your own policy.

## Why a successful call can earn zero credit

Run the unchanged `my_tools` through [batch evaluation](agent-batch.md) and inspect `events[0]` of the first episode.

| Field | Value | Meaning |
| --- | --- | --- |
| `success` | `true` | The individual call succeeded |
| `verification_status` | `unverified_tool_output` | The output did not establish task evidence |
| `credited` | `false` | No match for the next required event |

Event `success` describes one operation. Episode `success` describes the task. See [event matching](protocol.md) for scoring.
