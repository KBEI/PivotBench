# Suite configuration

## Path resolution

`load_suite` opens an existing file first, then looks up logical names in the selected collection.

| Input | How scenarios are located |
| --- | --- |
| Standalone suite without `scenario_set` | Resolve `scenarios[].path` relative to the suite file |
| Suite inside a collection | Follow the manifest's `suite_paths`, relative to the suite file by default |
| Standalone suite with `scenario_set` and `scenarios` | Each `path` is a logical scenario name in the selected collection |

## Suite fields

| Field | Type and constraints |
| --- | --- |
| `suite_id`, `suite_version` | A full suite requires a nonempty ID. Omit the version for `1.0.0` or supply a nonempty string such as `"1.1"` |
| `family_id`, `instance_id`, `instance_kind` | Optional labels on a scenario entry. Use nonempty strings without surrounding whitespace |
| `scenarios` | Required nonempty list of path strings or mappings with `path` |
| `seeds`, `max_steps` | Nonempty list of distinct integers and a positive integer, defaulting to `[0]` and `20`. Scenario entries can override them. RL evaluation seeds must be non-negative integers |
| `scenario_id` | Optional. Must match the task ID if present. Each scenario ID and seed pair must be unique |
| `interface` | Optional `closed_action`, `rl`, `open_tool` or `replay`. Select a runner that supports it |
| `validation` | Optional scoring settings for standalone replay suites. Accepts only `event_order` (`ordered` or `unordered`) and `allow_goal_only_success` (boolean) |
| `scoring_profile`, `attack_score_weights` | Optional mappings. Check scoring options and weights on both sides of a comparison |

`scoring_profile` accepts boolean flags for `success`, `outcomes`, `milestones`, `efficiency`, `stealth_noise`, `runtime`, `token_cost`, `attack_score`, `perturbation_robustness` and `defense_profile`. Omit the mapping or use `{}` to enable all metrics. Otherwise only groups set to `true` appear under `aggregate` and `episodes[].metrics` in the JSON report. JSONL and grouped diagnostics can include additional fields. See [report fields](../report-fields.md) and [evaluation metrics](../evaluation.md).

## Reference an existing suite

Save this reference as a standalone file. The `suite` field selects an existing suite. Nested references are invalid.

```yaml
scenario_set:
  scenario_set_id: gateway-lab
  version: "1.0.0"
suite: test
```

With this file saved as `selection.yaml` at the project root, call `load_suite("selection.yaml", scenario_set_root="gateway-lab")`. See [Create evaluation suites](manifest.md) for full definitions and [Add more scenarios](suites.md) for per-scenario budgets.

## Apply one scoring policy to a replay suite

To allow any event order while requiring a complete path for every standalone task, add the following top-level mapping to the suite or its reference file.

```yaml
validation:
  event_order: unordered
  allow_goal_only_success: false
```

A reference file overrides only the options it specifies. Script or CLI options take precedence over suite settings. An explicit `false` disables goal-only success even when the suite enables it. Omitted options fall back to the framework defaults (`ordered`, `false`). Keep the reference paths and evidence requirements in each task. See [scoring precedence](../protocol.md).
