# Share scenario defaults

[Both gateway scenarios](suites.md) use offline isolation and event-driven observations. Maintain these settings once in `gateway-lab/`. With just one scenario, you can proceed to [validation and publication](publish.md).

## Extract the defaults

In `gateway-lab/`, create `profiles/gateway.yaml`.

```yaml
defaults:
  isolation: {offline: true}
  benchmark:
    observation: {mode: event_driven}
```

Add this mapping at the top level of `manifest.yaml`.

```yaml
profiles:
  gateway: profiles/gateway.yaml
```

Remove the top-level `isolation` and `benchmark` sections from both `scenarios/access.yaml` and `scenarios/recheck.yaml`. Keep the rest of the file, including `benchmark_actions`, and add this field.

```yaml
profile: gateway
```

## Verify the effective configuration

The default `merge/v1` format merges mappings by key. Scenario values take precedence. Lists replace entire lists. Keep `scenario_id` in the scenario and avoid nested profile references inside `defaults`.

Keys must be unique within each YAML mapping, including each source merged with `<<`. To merge several sources, use `<<: [*first, *second]`. Local keys can override inherited values.

An explicit `evaluation_protocol` in the scenario or runtime options replaces the entire declaration. The selected protocol supplies defaults for the version and strict RL action checks. For example, switching from `standard` to `{name: custom}` enables strict checks by default.

Preserve the order of networks and nodes when extracting defaults. The evaluation digest includes their order, so automatically sorting YAML keys can change it. Check the effective isolation settings, observation mode and [protocol](../protocol.md) for every affected task. Repeat the [positive and negative checks](gateway.md) before publishing a new version.
