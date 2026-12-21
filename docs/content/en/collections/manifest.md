# Create evaluation suites

The [manifest](specification.md) identifies your collection. The [scenario file](scoring.md) defines one task. Schedule two tests for all four evaluation regimes and a separate training instance for PPO by adding two files under `suites/`.

## 1. Schedule two tests

Save this as `gateway-lab/suites/test.yaml`. All four evaluation regimes will evaluate these two instances.

```yaml
suite_id: gateway_checks
scenarios:
  - path: ../scenarios/access.yaml
    scenario_id: gateway_access
seeds: [42, 43]
max_steps: 3
```

`--suite test` selects the filename. The report uses `gateway_checks` from `suite_id`. The scenario path is relative to the suite file. The `scenario_id` must match the ID in [access.yaml](sources.md).

## 2. Schedule PPO training separately

Save this as `gateway-lab/suites/train.yaml`. Training uses seed 0. Training and testing share the same gateway rules.

```yaml
suite_id: gateway_train
scenarios:
  - path: ../scenarios/access.yaml
    scenario_id: gateway_access
seeds: [0]
max_steps: 3
```

## 3. Check the files and schedule

Check the relative locations of the manifest, scenarios and suites. See [resource references](resource-reference.md) for path resolution.

```text
gateway-lab/
├── manifest.yaml
├── resources/
│   └── compose.yaml
├── scenarios/
│   └── access.yaml
└── suites/
    ├── test.yaml
    └── train.yaml
```

Compare your five files with the reference in `examples/gateway-lab/`. The following commands still read the `gateway-lab/` you created at the project root.

Save `inspect_collection.py` at the source root and run it. Each row lists suite name, suite ID, scenario ID, seed and step budget.

```python
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

collection = load_scenario_set("gateway-lab")
for name in sorted(collection.names("suites")):
    suite = load_suite(collection.suite_path(name), scenario_set_root=collection)
    for scenario, seed, budget in suite.iter_runs():
        print(name, suite.suite_id, scenario.scenario_id, seed, budget)
```

```bash
python inspect_collection.py
```

```text
test gateway_checks gateway_access 42 3
test gateway_checks gateway_access 43 3
train gateway_train gateway_access 0 3
```

Next, [validate scoring](gateway.md) for both test episodes.

To change directories, default suites or profiles, see [Collection manifest](manifest-reference.md) and [Suite configuration](suite-reference.md).
