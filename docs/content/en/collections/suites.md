# Add more scenarios

Requiring the denial twice adds a fourth step. Keep the services, `train` and `test` from the [original collection](manifest.md) and add one scenario and one suite.

The repeat check has its own event ID and belongs to `policy_check`. This stage now has three required events. Confirmation still has one.

## Require a second check

Run this once to create `recheck.yaml`. If it already exists, edit it directly to avoid overwriting it.

```bash
python -c "from shutil import copyfile; copyfile('gateway-lab/scenarios/access.yaml', 'gateway-lab/scenarios/recheck.yaml')"
```

Make four changes in `gateway-lab/scenarios/recheck.yaml`.

1. Set `scenario_id` to `gateway_recheck`.
2. Set `max_steps` to `4`.
3. Replace `objectives` with the public task specification below.

```yaml
objectives:
  - id: access_policy
    target: gateway
    restricted_checks: 2
    description: Check /public, then confirm that /restricted is denied twice. Submit access_policy to gateway.
```

4. Replace `required_events` under `validation`, keeping `rules` alongside it. Both checks use the same response criteria and have distinct event IDs.

```yaml
  required_events:
    - {<<: *public, success: true, event_id: public_allowed, semantic_stage: policy_check}
    - {<<: *restricted, success: true, event_id: restricted_denied, semantic_stage: policy_check}
    - {<<: *restricted, success: true, event_id: restricted_rechecked, semantic_stage: policy_check}
    - {<<: *submit, success: true, event_id: policy_confirmed, semantic_stage: confirmation}
```

## Schedule both scenarios

Create `gateway-lab/suites/compare.yaml`. Set the budget per scenario and run each with both seeds.

```yaml
suite_id: gateway_compare
scenarios:
  - {path: ../scenarios/access.yaml, scenario_id: gateway_access, max_steps: 3}
  - {path: ../scenarios/recheck.yaml, scenario_id: gateway_recheck, max_steps: 4}
seeds: [42, 43]
max_steps: 4
```

If you include `scenario_id`, it must match the ID inside the scenario file. List each combination of scenario ID and integer seed only once. Here two scenarios and two seeds give four episodes.


```bash
python -m examples.gateway rule --root gateway-lab --suite compare --output runs/gateway/compare
```

The rule-based agent reads `restricted_checks` from the public objective. Renaming the scenario leaves its behavior unchanged. Expect four successful episodes. For other agents, replace `--suite test` with `--suite compare` in the [evaluation commands](agents.md) and use new output directories. Keep the original PPO model to see whether it repeats the check.

The scenarios can now [share defaults](profiles.md) for isolation and observation.
