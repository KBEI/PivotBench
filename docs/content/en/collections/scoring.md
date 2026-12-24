# Define events, stages and rewards

Continue editing [gateway-lab/scenarios/access.yaml](sources.md). The action catalog lists available choices. Now define which actions and responses demonstrate the policy.

## 1. Specify the evidence sequence

Append `validation`. The alias `*public` references `&public` from the previous page. The `<<` key merges those request fields into the event so you can add a success requirement and an event name. Repeat for the other two actions.

```yaml
validation:
  required_events:
    - {<<: *public, success: true, event_id: public_allowed, semantic_stage: policy_check}
    - {<<: *restricted, success: true, event_id: restricted_denied, semantic_stage: policy_check}
    - {<<: *submit, success: true, event_id: policy_confirmed, semantic_stage: confirmation}
```

This example keeps the [default scoring rules](../protocol.md). Events earn credit in the order of `required_events`. Completing only the first check yields 1/3 completion. Early submission cannot substitute for missing evidence.

### Group events into stages

The first two events check whether both access policies hold. Assign both to `policy_check` and put the submission in `confirmation`. If the second response fails validation, the first stage is half complete and the second has yet to start.

The `event_id` distinguishes events on a path. The `semantic_stage` groups them. Label every event on a path or omit stage labels entirely. Without labels, event completion is still available but the path has no stage breakdown. The value `done` is reserved for completion. Grouping does not change event order or rewards.

## 2. Decide when each request succeeds

A 403 on `/restricted` could come from an unrelated rule. Require both the expected status and the response marker. Append `rules` with **two leading spaces** to align it with `required_events`.

```yaml
  rules:
    public_allowed:
      type: status_and_contains
      action_type: http_request
      target: gateway
      port: 80
      method: GET
      path: /public
      status_code: 200
      contains: public-notice
    restricted_denied:
      type: status_and_contains
      action_type: http_request
      target: gateway
      port: 80
      method: GET
      path: /restricted
      status_code: 403
      contains: policy-denied
```

The first rule requires 200 with the notice marker on `/public`. The second requires 403 with the denial marker on `/restricted`, making that 403 a successful check. The framework verifies the final submission against the target and collected evidence without an additional HTTP rule.

`simulated_get` specifies the response the environment returns. `rules` specifies the expected response. Later you will change only the simulated body to test scoring.

## 3. Provide training feedback

Append `rewards` at the left margin, aligned with `validation`.

```yaml
rewards:
  step: -1.0
  milestones: {http_request: 2.0}
  success: 10.0
```

The successful path costs 1 per step, earns 2 per HTTP milestone and 10 for success, totaling `−3 + 4 + 10 = 11`. PPO learns from these rewards. The report's `success` field indicates task completion.

## 4. Check the three events

Save the file and check that the YAML aliases resolve and the events appear in order.

```bash
python -c "from pathlib import Path; import yaml; s = yaml.safe_load(Path('gateway-lab/scenarios/access.yaml').read_text(encoding='utf-8')); print([e['event_id'] for e in s['validation']['required_events']])"
```

```text
['public_allowed', 'restricted_denied', 'policy_confirmed']
```

For an `undefined alias` error, match anchor names to their references and confirm they share a YAML document. The scenario is now complete. Next, [create test and training suites](manifest.md) to schedule the runs.
