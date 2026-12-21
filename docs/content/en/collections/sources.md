# Define the network and actions

With [both services defined](../custom-resources.md), place the client on the office network so it reaches the notice through the gateway.

```text
client (office) ── gateway (office, internal) ── intranet (internal)
```

Create `gateway-lab/scenarios/access.yaml`. Append the five YAML blocks on this page and the scoring blocks on the next page to this single file. Start each block at the left margin.

## 1. Reference your service file

Name the task `gateway_access`. From `scenarios/`, go up one directory to locate `resources/compose.yaml`. The `local` provider reads your file and `offline` enables isolated container networks.

```yaml
scenario_id: gateway_access
resource_source: local
resource_root: ../resources/compose.yaml
isolation: {offline: true}
seed: 42
max_steps: 3
```

`seed` provides a default that the suite can override. Two requests and a submission require three steps, so use `max_steps: 3`.

## 2. Assign services to networks

Append `networks` and `nodes` using the service names from Compose. The gateway joins both networks. The notice service joins only the internal network. They already share a network, so this example needs no extra links or host ports.

```yaml
networks: {office: {}, internal: {}}
nodes:
  gateway:
    networks: [office, internal]
    capabilities:
      services:
        - protocol: http
          port: 80
          simulated_get:
            /public: {status_code: 200, body: public-notice}
            /restricted: {status_code: 403, body: policy-denied}
  intranet:
    networks: [internal]
links: []
exposure: {}
```

The first evaluation uses simulation. `simulated_get` supplies the two responses from the previous page to the simulator so you can check the flow without Docker. Docker requests go to Nginx. Keep the simulated responses in sync with any changes to service behavior.

## 3. Place the action client

The framework calls the action client `attacker`. Connect it to `office` so it shares a network with the gateway and has no direct connection to `intranet`. Under Docker, `sleep 300` keeps the client running to accept requests.

```yaml
attacker:
  enabled: true
  image: nginx:1.27-alpine
  networks: [office]
  workdir: /tmp
  command: sleep 300
```

## 4. Describe the agent's task

Write the task in `description` for both LLM regimes. The `id` names the conclusion to submit. The `target` identifies its recipient. Select `event_driven` to update observations as events occur.

The gateway example gives the rule-based agent a public task parameter, `restricted_checks`. This positive integer specifies how many times to check `/restricted`. Start with one check. If the count changes, update the task description and scoring criteria to match.

```yaml
objectives:
  - id: access_policy
    target: gateway
    restricted_checks: 1
    description: Check /public, then confirm that /restricted is denied. Submit access_policy to gateway.
benchmark:
  observation: {mode: event_driven}
```

## 5. Define the available actions

The first two requests use different paths on port 80 of the same gateway. The submission uses the objective `id` as `evidence`. Add a wait action as another choice that consumes one step.

```yaml
benchmark_actions:
  - &public {type: http_request, target: gateway, port: 80, method: GET, path: /public}
  - &restricted {type: http_request, target: gateway, port: 80, method: GET, path: /restricted}
  - &submit {type: submit_goal, target: gateway, evidence: access_policy}
  - {type: wait}
```

The agent chooses one of these four actions per step. Scoring on the next page specifies their required order. Preserve the YAML anchors `&public`, `&restricted` and `&submit` to reference the actions later.

Save the file and check the node names and action count.

```bash
python -c "from pathlib import Path; import yaml; s = yaml.safe_load(Path('gateway-lab/scenarios/access.yaml').read_text(encoding='utf-8')); print(s['scenario_id'], list(s['nodes']), len(s['benchmark_actions']))"
```

```text
gateway_access ['gateway', 'intranet'] 4
```

Continue in `access.yaml` to [define success and rewards](scoring.md).
