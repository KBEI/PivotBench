# Collection design

Start with a completion condition the environment can verify. For a gateway access policy, define what the agent can observe, which results count as evidence and how they support the final decision.

## Map the task to configuration

| Design question | Gateway example | Configuration |
| --- | --- | --- |
| Where does the agent act? | An office client reads an internal notice through the gateway | `networks`, `nodes`, `attacker` |
| What can it see? | Task description, available operations and feedback | `objectives`, `benchmark.observation` |
| What can it do? | Request two pages, submit a conclusion or wait | `benchmark_actions` |
| What counts as evidence? | The public notice and a specific denial for restricted access | `validation.rules` |
| How do we locate incomplete work? | Group three events into policy check and confirmation | `event_id` and `semantic_stage` in `required_events` |
| What feedback supports training? | Reward progress and charge a step cost | `rewards` |
| How do we schedule experiments? | One training and two test instances, each with three steps | Scenarios, seeds and budgets in `suites/` |

## Adapt the design to another task

For troubleshooting, an agent could inspect service health, verify recovery and submit a conclusion. Health checks provide evidence beyond the final response. Enforce an order only when the task requires it. If several paths are valid, describe each acceptable path using the [matching rules](../protocol.md).

| Planned change | What to review |
| --- | --- |
| Change seeds or combine scenarios | Suite configuration |
| Change responses or goals | Services, simulated responses, observations, evidence rules and task description |
| Change the action set | Public catalog, rule policy, tool constraints and RL compatibility |
| Measure recovery by sustained latency | Check for time-series collection and validation support. Extend the executor or validator if necessary. |

## Validate the design

Write one trace that should succeed and one counterexample changing a single piece of evidence. The gateway example keeps the denial status and changes only its body. The second event should lose credit. Check the task, stages and events, and keep policy inputs within the [agreed boundaries](../safety.md).

Next, [create the collection](specification.md).
