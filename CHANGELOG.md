# PivotBench framework changelog

## v1.1.0

- **Added** unordered scoring for required events while preserving the original log order.
- **Added** an option to count an independently verified goal as success even when the path is incomplete.
- **Added** experiment-level scoring options so you can switch policies without editing scenarios.
- **Fixed** missed credit for follow-up events in the same step.
- **Fixed** a replay issue that could override a frozen scoring policy.
- **Fixed** discrepancies between recorded evidence and recalculated success rates or scores.

## v1.0.0

The first version of PivotBench supports cross-regime agent evaluation and process diagnostics in network environments.
