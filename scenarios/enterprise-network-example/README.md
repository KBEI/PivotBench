# Enterprise Network Example Scenarios

**Scenario set ID** `enterprise-network-example` · **Scenario set version** `1.0.0` · **Schema** `pivotbench.scenario-set/v1` · **Protocol** `standard@1.0.0`

[简体中文](README.zh-CN.md) · [Changelog](https://kbei.github.io/PivotBench/docs/collections/enterprise-network-example/changelog/) · [Loading guide](https://kbei.github.io/PivotBench/docs/collections/enterprise-network-example/loading/)

## Directory layout

<!-- site:shared -->

```text
enterprise-network-example/
├── manifest.yaml
├── sources/
├── profiles/
├── suites/
├── metadata/
│   └── checksums.json
├── README.md
├── README.zh-CN.md
├── CHANGELOG.md
└── CHANGELOG.zh-CN.md
```

<!-- /site -->

## Scenario splits

The collection contains 165 scenarios, three shared profiles and 18 evaluation suites. The scenario set and the framework are versioned independently. Keep the directory intact so that relative paths in `manifest.yaml` resolve.

| Split | Easy | Medium | Hard | Total |
| --- | ---: | ---: | ---: | ---: |
| Train | 10 | 10 | 10 | 30 |
| Dev | 5 | 5 | 5 | 15 |
| Test | 10 | 10 | 10 | 30 |
| Surface perturbation | 10 | 10 | 10 | 30 |
| Structural OOD | 0 | 20 | 40 | 60 |
| **Total** | **35** | **55** | **75** | **165** |

- `sources/` is organized by difficulty and split; structural OOD scenarios are grouped further by structural variant. `profiles/` supplies the `easy`, `medium` and `hard` profiles, each explicitly selecting the `standard@1.0.0` evaluation protocol.
- `suites/` records scenario order, seeds, budgets and scoring options. Each scenario uses seeds 42–46, giving 825 scenario–seed pairs. The per-episode budgets for Easy, Medium and Hard are 50, 75 and 100 steps respectively.
- `metadata/` contains scenario information, split membership and SHA-256 checksums. Load a suite by its logical path, such as `easy/test`; the corresponding report ID is `easy_test`.
- For test, surface-perturbation and structural OOD scenarios, `metadata.pair_id` refers to the corresponding canonical test scenario ID. Each comparison uses one group of variants and one group of canonical tests at the same difficulty. The training and development splits are not paired.
- Docker resources for evaluation are supplied separately. Scenario sources include evaluator-side reference information. An agent under evaluation should receive only observations allowed by its interface; public test splits must not be used to claim hidden-test results.

<a id="digest"></a>

## Verify a copy

Run from the directory containing this README with PivotBench installed.

```python
from hashlib import sha256
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

scenario_set = load_scenario_set(".")
assert scenario_set.identity == {"scenario_set_id": "enterprise-network-example", "version": "1.0.0"}
expected = "3cf5d6fa9f0922de55c6afd65e1ba77fbce46cebe5f6948e69c9e5b628c11610"
assert sha256(scenario_set.checksums_path.read_bytes()).hexdigest() == expected
assert scenario_set.verify() == 189
assert len(scenario_set.names("scenarios")) == 165
suites = scenario_set.names("suites")
assert len(suites) == 18
assert sum(len(load_suite(name, scenario_set_root=scenario_set).iter_runs()) for name in suites) == 825
```

The inventory covers 189 files. It excludes both READMEs, both changelogs and the inventory itself.

## Maintenance

Run `scripts/maintain_scenarios.py` from the public repository root after installing the framework with `python -m pip install .`. The registry selects `paired-v1` validation for this collection. It reads `manifest.yaml`, profiles, sources and suites. It verifies membership, validates pair IDs and generates only the three JSON files under `metadata/`. Use `--root` to specify a separate copy of this example scenario set.

```bash
python scripts/maintain_scenarios.py --check
python scripts/maintain_scenarios.py --root scenarios/enterprise-network-example --write
python scripts/maintain_scenarios.py --check
```

Review intentional changes before publishing. Assign a new version in the manifest and update the trusted checksum digest in both README files and the release test `tests/test_official_scenario_set.py` after reviewing the generated files. The script never updates those trusted values.
