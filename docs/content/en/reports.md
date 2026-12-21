# Read your first report

[简体中文](../zh/reports.md)

The [quick start](quickstart.md) rule policy completed all five episodes of `easy_train_00`. Why did seed 42 take ten steps to satisfy eight requirements? Trace the summary back to the steps that earned credit.

## Find the run

Open the `benchmark_report.md` path printed by the [quick start](quickstart.md) rule example. Each run creates a directory under `runs/quickstart/rule/`. The schedule is in `frozen/manifest.yaml` and the results are under `rule/`.

| Question | Open first | Inspect |
| --- | --- | --- |
| How many episodes ran and succeeded? | `benchmark_report.md` | `Aggregate` and `Episodes` |
| Where did progress stop? | `benchmark_report.json` | `process_diagnostics` and `episodes` |
| Which steps earned credit? | `episodes.jsonl` | One episode per line, with an `events` list |

## Check the schedule before the averages

Check `frozen/manifest.yaml` against the report. The `quickstart` suite should have one episode for each seed from 42 to 46 and a limit of 50 steps per episode. This rule run averaged 100% event completion and ten steps. Inspect an individual episode to explain the difference between step and event counts.

## Inspect seed 42

Save the code as `read_run.py` and run `python read_run.py`. Paste the Markdown path printed by the terminal or the adjacent JSON path. You can keep the surrounding quotes. The script reads the JSON file and selects the episode by scenario and seed.

```python
from pivotbench.report import load_report

report = load_report(input("benchmark_report.md > "))
episodes = report["episodes"]
print(report["suite_id"], report["execution_backend"], len(episodes))
print(sorted(e["seed"] for e in episodes))
episode = next(e for e in episodes
               if e["scenario_id"] == "easy_train_00" and e["seed"] == 42)
progress = episode["path_progress"][episode["selected_path_id"]]
print(episode["success"], episode["steps"], progress["completed"], progress["required"])
print(episode.get("first_incomplete_stage"))
print([event.get("step") for event in episode["events"] if event.get("credited")])
```

```text
quickstart symbolic 5
[42, 43, 44, 45, 46]
True 10 8 8
done
[1, 2, 4, 5, 6, 7, 8, 10]
```

Line three shows success in 10 steps with all 8 requirements met. `done` means no stage remains incomplete. Steps 3 and 9 are missing from the list of credited steps.

| Step | Operation succeeded | Earned credit | Progress |
| --- | --- | --- | --- |
| 3 | No | No | Stays at 2/8 |
| 4 | Yes | Yes | Resumes at 3/8 |
| 9 | Yes | No | Stays at 7/8. See [protocol and event matching](protocol.md) for why this step earned no credit. |
| 10 | Yes | Yes | Reaches 8/8 |

The same episode contains 11 records in `events`, including an additional alert. Read `steps` for decisions and `completed` on the selected path for progress. The alert shares a step number with the decision that triggered it. Keep both records in their original order.
