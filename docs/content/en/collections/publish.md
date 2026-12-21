# Validate and publish

You can publish a collection independently. Other researchers can download and load it locally without a listing in the site catalog.

## Check a clean copy

Use the `gateway-lab/` collection from the [suite chapter](manifest.md). Save this script as `verify.py` in its parent directory (the repository root) to check every suite. For other collections, replace `gateway-lab` with your collection path.

```python
from pivotbench.scenario import load_scenario_set
from pivotbench.suite import load_suite

collection = load_scenario_set("gateway-lab")
print(collection.identity)
print("Scenarios", len(collection.names("scenarios")))
for name in collection.names("suites"):
    suite = load_suite(collection.suite_path(name), scenario_set_root=collection)
    print(name, suite.suite_id, len(suite.iter_runs()))
```

```bash
python verify.py
```

Expect `Scenarios 1`, `test gateway_checks 2` and `train gateway_train 1`. After [adding the recheck](suites.md), expect two scenarios and an additional `compare gateway_compare 4` row.

Move the copy to another directory and verify relative paths again. Point `--root` of the [runner](agents.md) at the release copy and choose a fresh output directory. Include custom policy code or document its source version, dependencies and commands.

## Before release

1. Check the collection ID, version and supported framework versions.
2. Enumerate each suite with `iter_runs()`. Check counts, seeds, budgets and any pairing keys against the documented splits. Explain overlaps and keep IDs stable for shared events.
3. Verify paths and [checksums](integrity.md). List resource versions and distinguish files you distribute from dependencies that users supply.
4. Document the license and maintainer. Review the [sharing guidance](../safety.md) and remove credentials, machine-specific paths and private traces.
5. Publish a versioned archive with a stable link, its digest, a README and a change log.

For details on how the site lists collections, see [Contribute a collection](contribute.md).
