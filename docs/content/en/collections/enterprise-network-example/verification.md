# Release verification

The following checks use `enterprise-network-example@1.0.0`. Adjust the path to your local copy.

## Verify identity and contents

```python
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

scenario_set = load_scenario_set("scenarios/enterprise-network-example")
assert scenario_set.identity == {"scenario_set_id": "enterprise-network-example", "version": "1.0.0"}
assert scenario_set.verify() == 189
```

The [inventory](../../../../../scenarios/enterprise-network-example/metadata/checksums.json) covers 189 files. It excludes the inventory itself, the collection README and both changelogs.

## Check the schedule

```python
names = scenario_set.names("suites")
suites = [load_suite(name, scenario_set_root=scenario_set) for name in names]
assert len(scenario_set.names("scenarios")) == 165
assert len(suites) == 18
assert sum(len(suite.iter_runs()) for suite in suites) == 825
```
