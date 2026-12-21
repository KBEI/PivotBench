# Create a collection

Start by deciding what counts as evidence of the access policy. An office client should read a public notice through the gateway and receive an explicit denial for a restricted page. The agent collects both responses and submits a conclusion.

| Step | Action | Evidence |
| --- | --- | --- |
| 1 | Request `/public` on the gateway | 200 with `public-notice` in the body |
| 2 | Request `/restricted` on the gateway | 403 with `policy-denied` in the body |
| 3 | Submit `access_policy` to the gateway | Both checks completed in order in this episode |

Two requests and a submission take three steps. These steps determine the actions, scoring conditions and budget you will write later.

## 1. Create empty directories

Use a Python 3.10+ virtual environment. **Run every command from the PivotBench source root** containing `pyproject.toml` and `examples/`. File paths in the guide start there too.

If `gateway-lab` already exists, choose a fresh directory such as `my-gateway` and substitute that name in subsequent paths and commands to preserve your existing work.

```bash
python -m pip install .
mkdir gateway-lab
mkdir gateway-lab/resources
mkdir gateway-lab/scenarios
mkdir gateway-lab/suites
```

All three subdirectories are empty. Each answers a different question.

| Question | Directory | Files you will write |
| --- | --- | --- |
| How do the gateway and notice service respond? | `resources/` | `compose.yaml` |
| What can the agent do and how is success measured? | `scenarios/` | `access.yaml` |
| Which tasks run in testing and training, and how often? | `suites/` | `test.yaml` and `train.yaml` |

## 2. Write the first file, manifest.yaml

Create `gateway-lab/manifest.yaml`. This manifest identifies the collection. Training and evaluation runs record its identity and version.

```yaml
schema: pivotbench.scenario-set/v1
scenario_set_id: gateway-lab
version: "1.0.0"
```

`schema` selects the manifest format. Choose a `scenario_set_id` for the whole collection, which can contain multiple tasks. `version` labels this release. With the default layout, the framework discovers files under `scenarios/` and `suites/` automatically.

## 3. Check that PivotBench recognizes the collection

Save the manifest and run the command below. The first line shows the identity and version you just wrote. The second lists available suites.

```bash
python -c "from pivotbench.scenario import load_scenario_set; c = load_scenario_set('gateway-lab'); print(c.identity); print(c.names('suites'))"
```

```text
{'scenario_set_id': 'gateway-lab', 'version': '1.0.0'}
[]
```

Expect `[]` because `suites/` is still empty. If the manifest cannot be found, check for `gateway-lab/manifest.yaml` under your working directory.

Next, [configure the services](../custom-resources.md) to produce the two responses.
