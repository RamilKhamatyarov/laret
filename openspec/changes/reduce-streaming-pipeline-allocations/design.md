# Bounded streaming pipeline transport

## Context

### Baseline

Source: `results.json` inside `concurrency-benchmarks.zip`, SHA-256 `6e263371654c53c01843dc5948f12ff03bdb3806bc62c40fe2f2ec4971141c61`. ZIP integrity checked; the digest identifies these bytes, not independent publisher authentication. Artifact provenance: commit `635ad53e13e216af1930c0958c6ab021a21fda5c`, 2026-12-12 18:10:13 UTC, Intel Xeon 6973P-C, Linux 7.0.0-1020-azure, CPUs 0-3, GraalVM CE 25.0.2+10.1. The input is not the November AMD run.

**Measured:** Filtering `measurements` to `scenario=C-pipeline`, `lines=100000`, `pattern=7` gives the following medians of valid samples. Times are helper fork through child completion, not time spent inside a pipe. Memory is process peak RSS in KiB divided by 1024, not allocated bytes.

| Target | Wall median ms | Wall min-max ms | Peak RSS median MiB |
| --- | ---: | ---: | ---: |
| Cobra | 18.76 | 16.96-20.49 | 7.74 |
| clap | 31.66 | 27.27-35.85 | 3.54 |
| picocli | 273.67 | 254.10-301.68 | 135.97 |
| Laret JVM | 292.77 | 264.64-320.70 | 153.74 |
| Laret native | 25.85 | 23.01-30.47 | 40.42 |

Each pipeline row had 30 valid samples and passed the streaming, completed-stages and kept-count checks. All five carry the unresolved-variability flag. The sampling policy permits three batches and uses a relative-range limit of 0.20; the native wall-time range alone is about 29% of its median. Native took 1.38 times Cobra's median and 0.82 times clap's. Neither ratio identifies an encoding bottleneck. The pipeline row has no anonymous/file RSS breakdown. Across the whole artifact all 30 rows passed; 25 carry the variability flag.

**Scope choice:** The same JSON shows Laret native at 18.59 ms for 10,000 fan-out tasks and at 3.86/3.78 ms for SIGTERM/SIGINT. Those are material but already owned by `improve-native-benchmark-performance`. The native storm settled at 150.248 ms against a requested 150 ms debounce; reducing the debounce would change the workload rather than improve it.

## Goals / Non-Goals

Reduce allocation churn attributable to inter-stage transfer and enforce a bound even for a single oversized write. Preserve the existing buffered executor, stream routing, public capacities, last-stage sink, CLI and comparison payloads. No change to native-image flags, dispatcher, signal policy, benchmark reference targets or published performance claims. No hard wall-time, RSS or throughput threshold in CI.

## Decisions

1. **Transfer storage first (runtime; medium effort, main risk: buffer ownership).** Evidence: `StreamPlumbing.kt:33` copies the caller's entire write into a new array before enqueueing; the queue bounds entries, not individual write size. `StreamPlumbing.kt:94` and `CommandPipeline.kt:203` establish the default 32 slots and 8 KiB transfer size. Use lazily acquired fixed-size reusable blocks per connection, splitting oversized writes. Copy from caller-owned memory; do not recycle a block while a reader still holds it. Bound all queue and in-flight blocks explicitly; closure/abandonment must wake waiters even with capacity one. Do not retain a pool across invocations. Hypothesis: fewer temporary arrays may lower allocation volume and GC work. Test allocation bounds directly; do not infer them from RSS.
2. **Encode into reusable bounded scratch separately (runtime; medium effort, main risk: Unicode/flush parity).** Evidence: `StreamPlumbing.kt:213` appends the entire text before testing batch size; line 223 materializes a substring and UTF-8 bytes at each drain. Process long text incrementally, keep an incomplete surrogate between text batches, and retain the established behavior at raw-write, explicit flush and close boundaries. Do not increase batch sizes to hide allocations. Hypothesis: reusable encoding storage helps text-heavy workloads; it might cost more CPU. Evaluate it independently of the transport change.
3. **Attribute before claiming a gain (measurement; small to medium effort).** The payload prints numbered lines and runs three real stages (`BenchCommands.kt:194,254`); the harness measures the whole process (`benchmarks/harness/harness.py:307`). Command-created strings, matching, JVM startup and scheduling are not costs that a pipe can necessarily remove. Use deterministic test-only buffer counters for capacity, an allocation profile for attribution, and the unchanged end-to-end workload for impact. Run diagnostics separately from uninstrumented measurements.

## Risks / Trade-offs

- A borrowed caller array or prematurely reused block can change bytes after a write returns. A slow reader that verifies a byte oracle while the producer overwrites its input distinguishes safe ownership from accidental zero-copy.
- Holding a lock while waiting for capacity can prevent a reader from closing the pipe. Coordinate deterministic close-while-full and final-partial-read cases, not sleep-based timing tests.
- Eagerly reserving full capacity for tiny pipelines can trade allocation churn for worse footprint. Compare short, single-stage and sustained transfers; never pool per-process or enlarge the default capacity to win the benchmark.
- A lower allocation count may not improve wall time or peak RSS. Record buffer reuse as a storage property; call it a performance improvement only when matched runs support it.

## Verification and rollback

Use the existing pinned Linux harness. Interleave baseline and candidate binaries on the same host, affinity, toolchain, build flags, capacity, payload and sampling policy; retain binary digests, raw samples, medians, ranges, failed samples and variability flags. Run two independent paired batches per candidate, not two slices of the same artifact. Predeclare a noise band from interleaved baseline-vs-baseline runs before examining candidate results. Report native and JVM separately. A wall-time gain is reportable only if both paired comparisons improve beyond that band without an out-of-band RSS regression; otherwise label it inconclusive or regressed. Gate CI only on deterministic behavior, including the storage bound and workload output. The bounded-transfer guarantee stands even without a speedup; if a candidate regresses, replace it with a simpler bounded implementation or defer that implementation, rather than weakening the contract. No migration of user data or configuration is needed.
