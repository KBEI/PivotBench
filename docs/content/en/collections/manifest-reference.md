# Collection manifest

The root `manifest.yaml` identifies the collection and locates files. A run's `frozen/manifest.yaml` records resolved instances separately.

| Field | Type and default | Constraints and example |
| --- | --- | --- |
| `schema` | Required string | Exactly `pivotbench.scenario-set/v1` |
| `scenario_set_id` | Required string | Stable ID such as `gateway-lab`. Match the key when registering |
| `version` | Required string | For example `"1.0.0"`. References check both ID and version |
| `directories` | Optional mapping | Defaults to `scenarios/` and `suites/`. Example `directories: {scenarios: sources}` |
| `suite_paths` | Defaults to `suite` | `suite` resolves from the suite file and `scenario_set` from the collection root |
| `defaults.suite` | Optional string | Logical name such as `test`. Select a suite explicitly if omitted |
| `profiles` | Optional mapping | Names to relative paths of shared configuration files |
| `metadata` | Optional mapping | Names to relative paths of metadata files |
| `checksums` | Optional path | Digest list used by `collection.verify()` |

## Check directory changes

Manifest references must stay within the collection. When changing the scenario directory or `suite_paths`, update scenario paths in suite files. Check `collection.names("scenarios")` and `collection.names("suites")` again, load each suite and verify instance counts.

See the [minimal manifest](specification.md), [shared configuration](profiles.md) and [suite reference](suite-reference.md).
