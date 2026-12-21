# Rule-based agents

[简体中文](../zh/agentic.md)

Use Agentic when your policy selects one predefined action from the current observation. Prepare `agent_run.py` and the frozen instances in [the interaction loop](agent-loop.md). This control on `easy_train_00` has a predictable outcome.

## Choose from the public catalog

Save `my_rule.py` at the source root. The policy counts visible hosts, locates the wait action in the current catalog and prints each decision step.

```python
from pivotbench.eval import PythonCallbackPolicy

interface = "closed_action"


def decide(observation, metadata):
    actions = metadata["benchmark_actions"]
    index = next(i for i, a in enumerate(actions) if a["type"] == "wait")
    hosts = observation.info.get("discovered_hosts", [])
    print("step", observation.step, "visible", len(hosts), "id", index)
    return {"action_id": index}


def make_policy():
    return PythonCallbackPolicy(decide)
```

```bash
python agent_run.py my_rule
```

```text
step 0 visible 5 id 30
step 1 visible 5 id 30
easy_train_00 42 2 False
0.0
```

All five hosts are visible at step 0. The second call shows the environment advanced. Waiting provides no new service evidence, so the task remains incomplete and event completion is zero.

## Substitute your decision logic

Keep `make_policy()` and replace the selection in `decide` with your rule. Check for optional fields such as `known_services` and `recent_events` in `observation.info`. Return `{"action_id": index}` using the original catalog position. Preserve those positions when filtering candidates. An out-of-range ID costs one step.

For state across decisions, implement `reset(metadata)`, `act(observation)` and `close()` and return that object from `make_policy()`. Initialize history and read the catalog afresh on each reset. The wait ID of `30` belongs to this catalog.

## Compare policies

The [quick start](quickstart.md) uses `RuleBasedAgenticPolicy` to illustrate decisions that change with the observation. Once your factory returns your own policy, check the second observation and then [run the full suite](agent-batch.md). Record which public fields your policy uses, including catalog labels that may hint at outcomes.
