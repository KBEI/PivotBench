# Troubleshooting

[简体中文](../zh/agent-faq.md)

Start with the [two-step trial](agent-loop.md) on `easy_train_00`, seed 42. Record the step, interface and backend before locating the failure.

## Startup and reset

**Module or manifest missing.** Run commands from the source root containing `pyproject.toml` and `examples/`, using the [installation](install.md) environment. Keep the policy module beside `agent_run.py`. Run `python agent_run.py prepare` if the manifest is missing. An existing directory is protected to preserve earlier records.

**A new seed or longer run fails.** Select an instance in `manifest.yaml` and keep its seed. You may shorten the budget. For a changed task or higher limit, update the suite and freeze it in a new directory.

**No catalog.** Read `benchmark_actions` in the policy's `reset(metadata)`. RL receives no such message. OpenTool includes the catalog only when `env_action` is allowed. See [policy visibility](protocol.md).

## Decisions and execution

| Symptom | First check |
| --- | --- |
| Invalid ID | Use the current catalog's original positions. Map filtered or sorted candidates back to those positions |
| RL model loads but actions fail | Distinguish `Discrete` indices from `MultiDiscrete` coordinates. Check catalog order, vector length and `mapping_status` in [RL](rl.md) |
| Model repeats a decision | Compare public observations, prompt hashes and replies across the first two steps. Reset history at episode start |
| Model output fails to parse | Expect a single object, then check `action_id` or tool `type`. Separate [parse and provider errors](llm-actions.md) |
| External process stalls | Keep stdout free of logs, terminate and flush each reply, and never acknowledge `reset`. See [JSONL](external-policy.md) |
| Accepted tool call yields no progress | Check feedback, `verification_status` and `credited` in order. See the [OpenTool example](open-tool.md) |

## Reporting and comparison

**Only a terminal summary appears.** The episode runner returns an `EpisodeTrace`. Use [batch evaluation](agent-batch.md) to write all three report formats.

**All four integration examples have zero success.** These policies check data flow. After substituting real policies, confirm you ran the [full batch](agent-batch.md) and check `steps` and `max_steps`. If operations are recorded but progress remains zero, inspect the [failure mode](failure-analysis.md) and the first unmet requirement.

**The same model gives different results across settings.** Record interface, backend, public catalog, tool definitions and prompt differences. The same task can expose different information and operations. Interpret results using [comparisons across paradigms and settings](compare-agents.md).
