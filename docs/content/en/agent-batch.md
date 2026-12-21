# Batch evaluation

[简体中文](../zh/agent-batch.md)

The two-step trial checks whether the policy can return actions. Now run all five frozen instances of `easy_train_00` and produce reports in the [quick start](quickstart.md) format.

## From a single trace to five episodes

Use `agent_run.py` and the prepared `frozen` directory from [the interaction loop](agent-loop.md), plus one policy module. Check provider costs before using live models. Each regime has up to 5 × 50 decision steps. Retries may increase request counts.

Save `agent_batch.py` at the source root. It checks the scenario, seed and budget schedule, then collects traces in suite order. Each episode gets a new policy and environment with its original budget. `write_suite_reports` uses the selected interface and original suite scoring configuration in a fresh output directory.

The script records the policy module name, such as `my_rule`, in `baseline_id`. This distinguishes policies that share an interface when you compare reports.

```python
import json
from argparse import ArgumentParser
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from tempfile import mkdtemp

from agent_run import FROZEN, MODULES, ROOT, entries, quickstart_suite, run_one
from pivotbench.report.files import write_suite_reports

parser = ArgumentParser()
parser.add_argument("name", choices=MODULES)
name = parser.parse_args().name
agent = import_module(name)
suite = replace(quickstart_suite(), interface=agent.interface)
jobs = entries()
expected = [(s.scenario_id, seed, n) for s, seed, n in suite.iter_runs()]
actual = [(e["scenario_id"], e["seed"], e["max_steps"]) for e in jobs]
if actual != expected:
    raise ValueError("Frozen schedule differs from the suite")

traces = [run_one(agent, e) for e in jobs]
out = Path(mkdtemp(prefix=name + "-", dir=ROOT))
tasks = [FROZEN / e["path"] for e in jobs]
write_suite_reports(out, traces, suite, input_files=tasks, baseline_id=name)
print(out / "benchmark_report.md")

report = json.loads((out / "benchmark_report.json").read_text(encoding="utf-8"))
episodes = report["episodes"]
print(len(episodes), report["execution_backend"], report["aggregate"]["success_rate"])
first = episodes[0]
print(first["seed"], first["first_incomplete_stage"])
print([e["step"] for e in first["events"] if e["credited"]])
```

| Policy file | Command |
| --- | --- |
| [my_rule.py](agentic.md) | `python agent_batch.py my_rule` |
| [my_rl.py](rl.md) | `python agent_batch.py my_rl` |
| [my_actions.py](llm-actions.md) | `python agent_batch.py my_actions` |
| [my_tools.py](open-tool.md) | `python agent_batch.py my_tools` |

When renaming modules, also update `MODULES` in `agent_run.py`. Keep `interface` set to `closed_action`, `rl` or `open_tool`. Rule and LLM agents share the Agentic interface in the PA setting. Keep separate directories and record policy versions to distinguish runs.

## Check the reports

Run `python agent_batch.py my_rule` with the unchanged control. The terminal ends with a report path followed by these lines.

```text
5 symbolic 0.0
42 discovery
[]
```

The simulation finished five episodes with zero successes. For seed 42, discovery was the first incomplete stage and the list of credited steps was empty. If your own policy also makes no progress, [check the feedback and actions](agent-faq.md). Save model call logs separately.

## Check the policy substitution

Open the [quick start](quickstart.md) rule baseline report and your new `my_rule` report. Select seed 42 in both. The table shows the results for this example.

| Seed 42 | Current wait policy | Quick start rule baseline |
| --- | --- | --- |
| Task | Failed | Succeeded |
| First incomplete stage | `discovery` | `done` |
| Event completion | 0/8 | 8/8 |

After changing `my_rule`, generate a new report and update the table. Check the [step records](reports.md) to see when the new policy first earned credit, if at all.

## Switch suites

First [check the new suite](collections/run.md). Replace `quickstart_suite()` in both scripts with the same [suite loader](api.md), choose a fresh `ROOT` and prepare again. Select an available seed for the trial and respect the frozen step limit. Check that your policy supports every scenario's observations, catalog or tool schema.

Keep the frozen directory, policy version and model configuration with the reports. To analyze the four evaluation regimes, [check conditions and align episodes](compare-agents.md).
