# LLM agents with predefined actions (PA)

[简体中文](../zh/llm-actions.md)

In the predefined-action setting, the model reads a public observation and a numbered catalog. This uses the same Agentic interface as [rule-based agents](agentic.md), with a model adapter choosing the ID. Prepare `easy_train_00` in [the interaction loop](agent-loop.md). Work at the source root.

## Check parsing with a known response

Save `my_actions.py`. `SampleModel` returns a fixed, prewritten reply so that you can check prompt construction and JSON parsing offline.

```python
from examples.quickstart._lib.llm import Completion, LlmClosedActionPolicy

interface = "closed_action"


class SampleModel:
    model_name = "offline-example"

    def complete(self, *, system_prompt, user_prompt):
        assert "## Available actions" in user_prompt
        return Completion(text='{"action_id": 30}')


def make_policy():
    return LlmClosedActionPolicy(SampleModel())
```

```bash
python agent_run.py my_actions
```

ID `30` means wait in this frozen action catalog. Expect `easy_train_00 42 2 False` and `0.0`. Check the ID against the [rule example](agentic.md). This fixed reply applies only to this check. If the action catalog changes, select the ID from the new catalog.

## Connect a model

`LlmClosedActionPolicy` stores the public catalog at reset. At every step `render_text_observation` formats the current observation, episode fields and numbered actions. The model's `complete` method receives keyword arguments `system_prompt` and `user_prompt`. It returns a `Completion` whose `text` contains JSON such as `{"action_id": 30}`. The adapter checks the range and returns an action dictionary.

Follow the [model setup example](collections/agents.md) to install dependencies and configure a Chat Completions compatible service. Check costs and confirm that you can share the public observations and action catalog with the provider.

Keep the imports and `interface` at the top of `my_actions.py`. Replace `SampleModel` and `make_policy` with this code. Repeat the two-step trial. Results now depend on the model.

```python
import os
from examples.quickstart._lib.llm import OpenAIChatModel


def make_policy():
    model = OpenAIChatModel(os.environ["OPENAI_MODEL"], timeout=60, max_retries=1)
    return LlmClosedActionPolicy(model)
```

For an in-process model, keep the `SampleModel` signature and return `Completion(text=generated_text)` from your inference function. Set the actual `model_name`. Catalog labels may supply hints. Document additional prompts and masking across settings.

## Check model calls

For the built-in adapter with call logs, run this separate example.

```bash
python examples/quickstart/llm_closed_action.py --seeds 42 --max-steps 2
```

This uses the quick start model configuration. Inspect `llm_summary.json` and `llm_calls.jsonl` in the report directory. On `parse_error`, the example policy waits one step. A `provider_error` propagates the service exception and can prevent a final summary. Missing token usage from a provider is unknown. Review raw responses before sharing logs.

For both LLM settings, `usage_calls / calls` gives the share of calls reporting both input and output usage. Each total, `prompt_tokens` or `completion_tokens`, is `null` unless all calls reported that field. See `known_prompt_tokens` and `known_completion_tokens` for available subtotals. The framework’s `token_cost` proxy cannot determine the provider bill.

To evaluate your own `my_actions.py`, use [batch evaluation](agent-batch.md). For models that construct calls, see [LLM · CLI](open-tool.md).
