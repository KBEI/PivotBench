# Scenario configuration

These fields describe the interactive [gateway scenario](sources.md). Shared profiles can supply defaults. Values below come from the example. Other task compilers and offline replay may use different inputs.

## Environment and agent

| Field | Type | Usage |
| --- | --- | --- |
| `scenario_id` | String | Set a stable ID in the scenario, such as `gateway_access` |
| `profile` | Optional string | Reference a [shared profile](profiles.md) in the manifest |
| `seed`, `max_steps` | Integers | The example uses 42 and 3. Check the expanded suite schedule for batch runs |
| `token_budget` | Positive integer or `null` | Caps estimated token use per episode. Omit the field or set it to `null` for no cap |
| `networks`, `nodes` | Mappings | Declare networks and nodes. Node `networks` lists reference declared networks |
| `links`, `exposure` | List, mapping | The example uses `[]` and `{}` because the services share a network |
| `attacker` | Mapping | Action client location and runtime configuration. The gateway client joins only `office` |
| `objectives` | List of mappings | Each entry describes one objective. The example runner reads the first `description`. Submission checks `id` and `target` |
| `benchmark.observation.mode` | String | The example sets `event_driven` for observations updated by execution events |
| `benchmark_actions` | List | Ordered catalog of predefined actions. Recheck IDs and models after reordering |

## Evidence and scoring

| Field | Type | Usage |
| --- | --- | --- |
| `validation.required_events` | List | Each entry on this single path needs a matching condition |
| `event_id` | Optional event string | Provide unique IDs for every event on a path or omit all. Preserve IDs for equivalent events across tasks |
| `semantic_stage` | Optional event string | Label the whole path or omit all labels. Stages may repeat. The name `done` is reserved |
| `validation.rules` | Mapping | The example uses `status_and_contains` to check status and body together |
| `rewards` | Mapping | Step cost, milestones and success reward in this example. Event matching determines completion |

If stage progress is missing, check every stage label on the selected path. For missing credit, compare the response evidence with the next requirement. See [Define events, stages and rewards](scoring.md).

## Standalone replay tasks

Use `validation.required_events` or `validation.reference_paths` to describe the reference paths and their matching conditions. The final requirement of each path defines the goal evidence. Choose the [scoring policy](../protocol.md) in your script, on the command line or in the [replay suite](suite-reference.md).
