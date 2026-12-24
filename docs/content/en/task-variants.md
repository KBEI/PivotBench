# Task variants and robustness

[简体中文](../zh/task-variants.md)

[Comparisons across paradigms and settings](compare-agents.md) vary the agent paradigm or interaction setting on `easy_train_00`. Here the policy stays fixed and the task changes. In the [gateway recheck](collections/suites.md), how many of the original requirements survive an extra confirmation?

## Prepare the paired report

Use `runs/gateway/compare/benchmark_report.json` from the [gateway comparison](collections/comparisons.md) to analyze the same rule-based policy in both simulated tasks.

The same policy reads `restricted_checks` from the public objective and checks once on the original task and twice on the variant. The tasks allow three and four steps respectively. The delta describes performance under both configurations. It cannot isolate the effect of the extra check.

## Calculate the common-event delta (Δ<sub>common</sub>)

Designate a comparison path in advance. Intersect the required event IDs on the two paths. On each side count shared events credited on the designated path and divide by the intersection size. Subtract the canonical fraction from the variant fraction, then average the deltas with equal weight per pair. Multiply by 100 to report the change in percentage points.

Save as `compare_tasks.py` at the source root and run `python compare_tasks.py`. The script assigns the same `pair_id` to corresponding tasks in copies of the episode records. The original report stays unchanged.

```python
import json
from pathlib import Path
from pivotbench.diagnostics.comparison import compare_suites

path = Path("runs/gateway/compare/benchmark_report.json")
episodes = json.loads(path.read_text(encoding="utf-8"))["episodes"]

def group(name):
    return [dict(e, pair_id="gateway_policy") for e in episodes
            if e["scenario_id"] == name]

result = compare_suites(group("gateway_access"), group("gateway_recheck"))
print(result["n_pairs"], result["delta_common_completion"])
for pair in result["pairs"]:
    print(pair["seed"], pair["n_common_events"],
          pair["canonical_common_completion"], pair["variant_common_completion"])
```

```text
2 0.0
42 3 1.0 1.0
43 3 1.0 1.0
```

Each seed has three shared events. The rule policy satisfied every requirement on both tasks. A zero delta establishes equal completion of the shared requirements only. The extra check is outside the denominator but can prevent later shared events from earning credit.

For example, take paths A → B and A → C → B. Both complete the first two requirements. The canonical path credits 2/2 shared events and the variant 1/2. The standalone example prints `-0.5`, a drop of 50 percentage points.

```python
from pivotbench.diagnostics.comparison import compare_suites

def episode(ids):
    return {
        "pair_id": "example", "seed": 42, "comparison_path_id": "main",
        "path_progress": {"main": {"required_event_ids": ids, "completed": 2}},
    }

result = compare_suites([episode(["A", "B"])], [episode(["A", "C", "B"])])
print(result["delta_common_completion"])
```

## Troubleshoot pairing

- `compare_suites` accepts decoded reports or episode lists. Use one method and difficulty per batch. Both sides must agree on `method`, `baseline_id` and `difficulty`. Verify missing labels yourself. Evaluation seeds and optional `model_seed` must match.
- For renamed tasks, different collections or versions, or collection identity on only one side, supply the same explicit `pair_id` on both sides. The episode field, `metadata.pair_id` and alias `canonical_pair_id` are supported. If both sides lack collection identity, check each collection ID and version against your [experiment records](reporting.md).
- Without explicit IDs, supply at least one of `scenario_id` and `instance_id`. Fields present and complete values must match. Similar numeric suffixes are insufficient.
- For multiple paths set `validation.comparison_path_id` in advance. Use stable, unique `event_id` values within each comparison path. Similar descriptions cannot align different IDs. Use `pivotbench.report.progress.common_event_delta` for an individual pair.
- By default both key sets must match. With `strict=False` only the intersection contributes. Inspect the `unmatched_canonical` and `unmatched_variant` lists. Duplicates, zero pairs, or a pair without comparison paths or common events still fail. Report `n_pairs` and per-pair `n_common_events`.

## Degradation within a report

`degradation.degradation_gap` pairs `canonical` and `perturbed` values of `instance_kind` within each task family using identity, seed and scoring policy. It uses EC over the entire selected path.

Family groups, the perturbation curve and degradation pairs all use `family_id` from the episode or its `metadata`. If absent, they use `scenario_id`, then `unknown` if neither ID is available. To pair different scenarios, give them the same `family_id` and `pair_id`. A shared `pair_id` alone cannot join different families.

Candidate pairs follow the same source checks described above. If collections or versions differ, or only one side records the collection identity, supply the same `pair_id` on both sides. The two gateway scenarios have different `scenario_id` values in the original report. The example uses `pair_id` only in the analysis copies for the common-event comparison. The original report’s degradation statistics stay unchanged.

| Field | Direction |
| --- | --- |
| `success_rate_gap` | Canonical minus perturbed success rate |
| `event_completion_gap` | Canonical minus perturbed mean EC |
| `step_increase` | Perturbed minus canonical mean steps |

Average the differences over complete pairs, then clamp negative results to zero. Improvements are hidden. Here `unmatched_canonical` and `unmatched_perturbed` are counts. Missing seeds prevent pairing and duplicates fail. All three changes are `null` without complete pairs. `degradation.perturbation_curve` retains every episode.
