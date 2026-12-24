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

## Read step results and final matches

`StepResult.info["event"]` is a snapshot of that step. Later path changes or reassignments leave returned results intact. In ordered tasks with multiple paths, each step reflects the path selected at the time. Use `EpisodeTrace.events` for the final credit annotations. During live scoring, a follow-up record with a missing or `null` step inherits the decision's step number. For offline replay, explicitly give records from one decision the same step number.

For step settlement, every explicit step in the batch must equal the current decision number. Before writing the log, advancing progress or paying rewards, the evaluator checks step numbers, record labels, grouping keys and reward amounts. Step costs, success bonuses and milestone rewards must be finite numbers. If these checks fail, correct the batch and retry the decision. Records appended to the history between decisions contribute to progress without retroactive milestone payments.

Keep `max_steps` fixed at a positive integer throughout a tracked episode. Replay the full log to compare budgets. When assembling a trace from an existing match, its measured prefix must agree with the current budget. Both the milestone subtotal and the total including extra reward components must be finite. Progress, log entries and payments are committed after the entire decision passes these checks.

`Episode.append(record)` validates and stores a record and returns `None`. Read `episode.result` for progress or call `episode.trace()` for a full trace. `Episode.observe(record)` returns an independent match snapshot immediately after each write. Nested read-only mappings become ordinary dictionaries. Each log position gets independent annotations even if you reuse the same dictionary.

Replay reads the input mapping once. It checks the source, boolean fields and JSON compatibility on the same copy it scores. Circular references, nonfinite numbers and integers exceeding the interpreter's decimal conversion limit are rejected before progress changes. Deep records undergo a trial copy into the report structure. The supported nesting depth depends on the container types and the interpreter's recursion limit.

`PathTracker.advance` and `ReferenceSet.replay` also check JSON compatibility for records containing only scalars. During step settlement, custom `info` fields cannot override the event snapshot, reward, termination flags or progress. Settlement supplies the `milestone` and `success` components. The `invalid_action` adjustment still contributes to the reward.

`PathTracker.record` and `ReferenceSet.match_records` score and number the same snapshot, including when the input is a lazy mapping. The depth check follows the longest expanded path through shared subtrees. Use JSON scalars for `type` and `failure_reason`. A tuple becomes an array on a JSON round trip, so these two labels reject tuples. Other payload fields still accept them.

When reusing step progress, keep the scoring rules and step budget fixed and append to the log. Replay the complete log to change earlier records or rules. Direct annotation and step settlement stage new records and unordered reassignments before committing. If a step fails before publication, correct its input and retry with the same progress. This guarantee covers scoring data only. External operations cannot be rolled back by the scorer.

During a run of plain records with no credit or verified goal yet, direct annotation checks the latest row on each miss. It checks the full prefix before the first credit, the first verified goal, reaching the step budget or settling a decision. An earlier edit can therefore surface at one of those boundaries. For long logs that only need a final result, use `Episode.append` and call `episode.trace()` at the end.

`pivotbench.core.paths.PathTracker.advance(record)` maps each path advanced by the current record to the requirement index assigned to that record. In unordered mode, the index can change later. For example, given requirements `{type: X}` and `{type: X, value: 1}`, two successful X records with values 1 then 2 each return index 0 for that path. The first record moves to index 1. For the first path, `tracker.result().indices_for_path(0)` returns the final indices `(1, 0)` in log order.

Prefer `tracker.result()`. If you construct a `MatchResult` manually, the constructor checks the following fields.

- `positions` lists credited log positions in strictly increasing order for each path. If you supply `goal_positions`, give one position or `None` per path. Positions start at zero and must be below `measured_count` when supplied.
- `requirement_indices` maps each credited position to a unique, in-range requirement index on its path. Unordered matches need this mapping even for a completed path. For ordered matches, omit it or provide the consecutive prefix starting at zero.
- `selected` is the index of the path with the highest completion fraction. Ties go to the first declared path among those tied.

Before annotating a trace, the evaluator checks each claimed match and goal position against the log. A structurally valid result can still belong to another episode. For external results, use `replay` with the original task, scoring options and full log to recompute all matches within budget.

For cross-version exchange, use JSON or YAML exported via `TaskSpec.to_dict()` for tasks and JSON reports for results. Keep Python pickle snapshots within a single version. Older metric snapshots lack goal verification information, so read the original report or replay the log.

When importing a trace with legacy labels, use the original report's `package_version` to identify its source. Default scoring can still produce `report_schema_version` equal to `1.0.0` across multiple package versions. The example assumes an episode with complete `metrics`.

```python
from pivotbench.benchmark import EpisodeTrace
from pivotbench.report import load_report

report = load_report("report.json")
trace = EpisodeTrace.from_report_row(report["episodes"][0], source_version=report["package_version"])
```

`source_version` applies only at construction. Without it, explicit settings survive even when goal verification fields are missing. Legacy metric objects can also be passed directly as `metrics`. The [report field reference](report-fields.md) explains how missing outcomes are recovered.

The importer accepts reports from the 1.0.1 draft and the 1.1.0.dev0 development build. Pass the original package version even when the schema version differs.

`from_report_row` checks repeated fields for consistency. If a profile omits `outcomes`, it can still read results from the episode or its metadata. Unrecorded goal verification remains unknown. Import fails if the report lacks measurements such as command counts or score components. Use `pivotbench.report.groups.build_grouped_metrics(report["episodes"])` to summarize the available data directly. Pass the original episode row when importing. Constructor defaults for new `EpisodeMetrics` objects can otherwise hide missing measurements.

## Scoring options for standalone replay

The following APIs accept the keyword arguments `event_order` and `allow_goal_only_success`. Omit an argument or pass `None` to inherit that option. Pass `"ordered"` or `False` to restore its default explicitly. See [scoring precedence](protocol.md).

| When to use | API |
| --- | --- |
| Load or reuse a suite | `load_suite`, `load_suite_file`, `suite.with_scoring_policy` |
| Score one task | `replay`, `Episode`, `task.with_scoring_policy` |
| Replay a suite | `evaluate_suite`, `evaluate_stream` |
| Generate a manifest or freeze tasks | `generate_instance_manifest`, `freeze_suite_instances` |

**Single task.** `Episode(task, max_steps=4, event_order="unordered", allow_goal_only_success=True)` accepts the same scoring options as `replay()`. To reproduce a previous experiment, pass the saved `TaskSpec` directly to `replay()` without overrides. This preserves its bound policy.

**New suite experiment.** `trial = suite.with_scoring_policy(event_order="unordered")` leaves the original replay suite intact. Pass `trial` to both evaluation and freezing to use the same settings. `trial.validation` shows only explicit overrides. `trial.scoring_policy` fills in framework defaults for ordinary tasks. The report records both effective values per episode.

A new suite experiment applies its policy even if a custom `task_loader` or a versioned, unfrozen task supplies different settings. PivotBench warns when a field omitted from the experiment falls back to a different value. Frozen snapshots retain their original policy.

You can use a custom loader to generate tasks when freezing the original suite. To replay a saved snapshot, load its `suite.yaml` with `load_suite` and omit `task_loader`. Replay rejects even the loader that created the snapshot. The evaluator checks the suite ID, task, seed, instance file path and both policy settings against the manifest.

Replay, policy changes and freezing copy the initialized state of a `TaskSpec` subclass without rerunning its initializer. Even if its `__deepcopy__` returns the same object, an override leaves the next default replay unchanged. When restoring a frozen slotted dataclass saved by 1.0.0, PivotBench supplies `scoring_frozen=False` if the subclass field layout is unchanged. Use YAML to exchange tasks across versions.

Scoring, grouping and pairing use the text stored in JSON for string enums. If `Label.MAIN` has the value `"main"`, the default ID for the first requirement on that path is `main:0`. If an older report already contains conflicting IDs, replay the original task and log.

## Reports and comparisons

- `pivotbench.benchmark.replay(task, records, max_steps=4, event_order="unordered")` lets you vary the scoring policy for the same records while keeping the original task intact. For direct calls to `pivotbench.score.metrics.compute_episode_metrics`, pass `event_order` and `allow_goal_only_success` alongside `required_events` or `reference_paths`. If you supply `match`, it already contains the policy. Omit the two keywords in that case.
- `pivotbench.benchmark.evaluate_suite(suite, evidence)` reads validated records returned by `evidence(scenario_id, seed)` per episode. `pivotbench.benchmark.evaluate_stream(suite, messages)` accepts interleaved message dictionaries. Both take standalone replay suites and return traces in suite order. See [offline replay](replay.md).
- `pivotbench.report.files.write_suite_reports(directory, traces, suite, input_files=tasks)` writes episode traces to a directory. Pass a destination `Path`, a list of traces, the matching suite and input file paths. See the [batch evaluation example](agent-batch.md).
- `pivotbench.diagnostics.comparison.compare_suites(canonical, variant, strict=True)` takes two decoded reports or two iterables of episode dictionaries. Results include `n_pairs`, `pairs` and `delta_common_completion`. For matching rules and examples, see [task variant analysis](task-variants.md).
- `pivotbench.report.load_report(path)` reads the JSON report next to a Markdown file or accepts the JSON path directly.
- `pivotbench.report.load_agent_reports(paths)` accepts a mapping from names to paths and rejects duplicate references to the same file.
- `pivotbench.report.align_agent_reports(reports)` maps policy labels to interactive reports and returns each policy’s episodes in the order of the first report. Duplicate, missing or inconsistent inputs raise an error. See [comparing agents](compare-agents.md).
