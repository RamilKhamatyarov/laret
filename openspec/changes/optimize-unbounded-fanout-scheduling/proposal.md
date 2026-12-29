# Optimize Unbounded Fan-Out Scheduling

## Why

The paired fan-out experiment exercised a bounded result-storage candidate and could not distinguish its measured change from noise. Task 2.4 of [improve-native-benchmark-performance](../improve-native-benchmark-performance/tasks.md) still needs a concrete unbounded candidate and an acceptance metric that measures unbounded work.

## What Changes

- Evaluate a single scheduling change: submit unbounded children from the dispatcher's CPU context instead of submitting each one from the caller's context. Apply the same strategy to both programmatic overloads.
- Preserve one coroutine per task, the indexed result buffer, ordered results, and structured cancellation. Keep the bounded path, external process execution, and the benchmark's yielding workload unchanged.
- Run a separate paired evaluation with native unbounded wall time as the primary metric. Keep bounded and JVM cases as protected measurements. Publish the evidence and retain the change only on repeatable benefit.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `native-image-and-performance`: require candidate-specific evidence and a matching primary metric when evaluating a change to unbounded fan-out scheduling.

## Impact

Future implementation affects the unbounded branch of the programmatic dispatcher, its tests, and an opt-in benchmark evaluation. It adds no dependencies or public configuration and does not change the existing nightly experiment or benchmarks. This is the concrete follow-up for task 2.4, not a second optimization program. Task 2.3, cancellation, memory attribution, and pipeline optimization remain with their current changes.
