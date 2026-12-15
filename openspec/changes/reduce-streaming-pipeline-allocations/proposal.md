# Reduce allocations in streaming pipelines

## Why

In the December 12 Linux run, Laret native streamed 100,000 lines in a median 25.85 ms with 40.42 MiB peak RSS. The same run put it between Cobra and clap on elapsed time. The streaming transport still creates short-lived buffers as bytes pass between stages; the run does not show how much of the elapsed time or RSS those allocations explain. See the [baseline and source evidence](design.md#baseline).

## What Changes

- Give the streaming transport a byte-storage bound that holds for oversized writes as well as many small ones. Reuse storage as downstream stages consume it instead of allocating payload storage in proportion to stream length.
- Evaluate bounded text encoding separately from buffer reuse. Preserve byte order, UTF-8 output, explicit flushes and downstream-close behavior.
- Compare each candidate against the unchanged Laret binary on matched Linux runs. Retain the correctness improvements independently of any timing claim; publish inconclusive results as such.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `command-piping`: guarantee bounded, reusable framework-owned transfer storage and byte-faithful handoff for streaming execution, including a write larger than the pipe budget.

## Impact

Affects the streaming path in `StreamPlumbing.kt` and its integration with `CommandPipeline.kt`. No new dependency, public option, change to default buffered execution, or change to the benchmark workload. The active `improve-native-benchmark-performance` change retains ownership of fan-out, cancellation, general native memory attribution and harness policy; its proposal treats pipeline performance as a regression check, not an optimization target.
