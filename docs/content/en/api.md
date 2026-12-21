# Python API

[简体中文](../zh/api.md)

Run these examples from the project root using the [quick start](quickstart.md) task and reports. Reading schedules and saved results does not start an episode.

## Load a collection and suite

```python
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

collection = load_scenario_set("scenarios/enterprise-network-example")
print(collection.identity)
print(collection.verify())
print(collection.names("suites"))

suite = load_suite("examples/quickstart/suite.yaml", scenario_set_root=collection)
for scenario, seed, budget in suite.iter_runs():
    print(scenario.scenario_id, seed, budget)
```

The last five lines run from `easy_train_00 42 50` through `easy_train_00 46 50`. The `verify()` method checks membership and hashes and returns the file count. The `names(group, include_aliases=False)` method lists canonical names by default. The `load_suite` function also accepts logical names such as `easy/train`, which selects the full training suite and changes the episode count.

## Freeze tasks and run episodes

Use `pivotbench.suite.freeze_suite_instances(suite, output_dir)` to write instances and `manifest.yaml` to a directory. The returned dictionary lists the records under `instances`. Quick start scripts do this automatically. Use a new directory for a different set of tasks. If an earlier instance, catalog or replay entry point would remain, freezing stops before replacing any files.

Import these classes and runners from `pivotbench.eval`. Create a fresh environment for each instance. The runner returns an `EpisodeTrace`.

| Agent paradigm | Interaction setting | Environment class | Episode runner |
| --- | --- | --- | --- |
| [Rule](agentic.md) | PA | `AgenticBenchmark` | `run_agentic_episode` |
| [RL](rl.md) | PA | `RLBenchmark` | `run_rl_episode` |
| [LLM](llm-actions.md) | PA | `AgenticBenchmark` | `run_agentic_episode` |
| [LLM](open-tool.md) | CLI | `OpenToolBenchmark` | `run_open_tool_episode` |

All three classes accept `scenario_path` (a string or `Path`) and configuration keywords. Agentic and RL default to simulation. Direct `OpenToolBenchmark` construction defaults to Docker. Select `execution_backend="symbolic"` for simulation. Conflicts with `dry_run` or `start_containers` raise `ValueError`.

| Method | Agentic / OpenTool | RL |
| --- | --- | --- |
| `reset(seed=None)` | Returns `Observation` | Returns `(vector, info)` |
| `step(value)` | Pass an action dictionary or tool call to obtain a `StepResult` | Pass coordinates to obtain `(vector, reward, terminated, truncated, info)` |
| `close()` | Release environment resources | Release environment resources |

Pass an environment and a policy to the [episode runner](agent-loop.md). Use the `seed` and `max_steps` keywords to select a seed and budget. A frozen instance keeps its seed and permits a shorter budget. The runner closes the environment.

In a manual `reset` and `step` loop, use `policy_metadata` from `pivotbench.eval.visibility` for reset context and `policy_observation` for text observations. Pass RL policies a vector copy and `policy_info(info)`. Keep full `StepResult` objects, raw `info` and configuration on the evaluator side. Stop when `terminated` or `truncated` is true and call `benchmark.close()` in `finally`. See the [safety guide](safety.md).

## Reports and comparisons

- `pivotbench.benchmark.evaluate_suite(suite, evidence)` reads validated records returned by `evidence(scenario_id, seed)` per episode. `pivotbench.benchmark.evaluate_stream(suite, messages)` accepts interleaved message dictionaries. Both take standalone replay suites and return traces in suite order. See [offline replay](replay.md).
- `pivotbench.report.files.write_suite_reports(directory, traces, suite, input_files=tasks)` writes episode traces to a directory. Pass a destination `Path`, a list of traces, the matching suite and input file paths. See the [batch evaluation example](agent-batch.md).
- `pivotbench.diagnostics.comparison.compare_suites(canonical, variant, strict=True)` takes two decoded reports or two iterables of episode dictionaries. Results include `n_pairs`, `pairs` and `delta_common_completion`. For matching rules and examples, see [task variant analysis](task-variants.md).
- `pivotbench.report.load_report(path)` reads the JSON report next to a Markdown file or accepts the JSON path directly.
- `pivotbench.report.load_agent_reports(paths)` accepts a mapping from names to paths and rejects duplicate references to the same file.
- `pivotbench.report.align_agent_reports(reports)` maps policy labels to interactive reports and returns each policy’s episodes in the order of the first report. Duplicate, missing or inconsistent inputs raise an error. See [comparing agents](compare-agents.md).
