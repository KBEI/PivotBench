# Version and integrity checks

Before reproducing or sharing experiments, verify the collection identity, release files and runtime resources separately.

## Pin the suite source

Save the following as `selection.yaml` at the project root. This references an existing suite. Its collection ID and version must match your local copy.

```yaml
scenario_set:
  scenario_set_id: enterprise-network-example
  version: "1.0.0"
suite: easy/test
```

```python
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

collection = load_scenario_set("enterprise-network-example")
print(collection.verify())
suite = load_suite("selection.yaml", scenario_set_root=collection)
print(suite.suite_id, len(suite.iter_runs()))
```

The first line shows the [verified file count](enterprise-network-example/verification.md) (`189`). The second shows the suite ID and episode count (`easy_test 50`). `verify()` checks files and SHA-256 hashes against the inventory and raises `ConfigError` on a mismatch.

To check provenance, compare the inventory digest with the one the publisher provides separately for that version. For a collection without an inventory, compare archive digests instead.

## Record runtime conditions

Resource digests use file bytes. In the gateway example, changing line endings in `resources/compose.yaml` from LF to CRLF changes both the resource digest and `evaluation_config_digest`. Keep the original files when moving between systems.

For container runs, check `frozen_resources.sha256` and any pinned `frozen_resources.image_ids`. Freeze the instances again if resources change. See the [evaluation protocol](../protocol.md) for freezing and [reporting](../reporting.md) for the run details to keep.

See the [suite reference](suite-reference.md) for a custom collection example.
