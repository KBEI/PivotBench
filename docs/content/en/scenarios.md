---
slug: /collections/loading
---

# Load a collection

[简体中文](../zh/scenarios.md)

The [quick start](quickstart.md) ran five episodes of `easy_train_00`. Now explore a full set of example tasks in its parent collection, [Enterprise Network Example Scenarios](collections/enterprise-network-example/index.md). For a different collection, substitute its local path and suite names.

## Inspect a local copy

After [installation](install.md), start Python at the project root. Keep `collection` for the next page.

```python
from pivotbench.scenario import load_scenario_set

collection = load_scenario_set("enterprise-network-example")
print(collection.identity)
print(len(collection.names("scenarios")), len(collection.names("suites")))
print([s for s in collection.names("suites") if s.startswith("easy/")])
```

```text
{'scenario_set_id': 'enterprise-network-example', 'version': '1.0.0'}
165 18
['easy/dev', 'easy/perturb', 'easy/test', 'easy/train']
```

The root `manifest.yaml` supplies the identity. The 165 scenarios and 18 suites are counts before expanding seeds. Inspecting the manifest requires no container images.

## Choose a reference

| Available input | Value for `load_scenario_set` |
| --- | --- |
| Registered local collection at the project root | ID on the [catalog](catalog.mdx) card, such as `"enterprise-network-example"` |
| Local directory or manifest | For example, `"scenarios/enterprise-network-example"` or its `manifest.yaml` path |
| External project link only | Obtain a complete copy from the publisher first and pass its local path |

Existing paths take precedence over registered IDs. With no argument, PivotBench checks `PIVOTBENCH_SCENARIO_SET_ROOT` first. If the variable is unset, it uses the collection specified by `default` in `scenarios/registry.yaml`. The collection directory and [resource root](collections/resource-reference.md) serve different purposes.

For suites, Python uses `scenario_set_root=` and the framework CLI uses `--scenario-set-root`. The gateway tutorial runner defines its own `--root`.

Continue to [choose a suite](collections/selection.md). To define new tasks, start with [collection design](collections/design.md).
