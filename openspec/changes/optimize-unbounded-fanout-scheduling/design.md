# Design

## Context

The [dispatcher](../../../src/main/kotlin/io/github/laretframework/core/ParallelDispatcher.kt) currently creates one `Dispatchers.Default` child per unbounded unit from a scope running in the caller's context. Each child stores one result in its assigned array slot; the scope joins the children before exposing the results. The [bench command](../../../src/bench/kotlin/io/github/laretframework/bench/BenchCommands.kt) already uses the indexed overload and performs a `yield()` per unit.

**Evidence:** The [manual run recorded under task 2.3](../improve-native-benchmark-performance/tasks.md#2-fan-out-optimization) used a bounded candidate. Its `verdict.json` gives paired changes of -2.05% and -2.51% against a 20.30% A/A noise band on the primary native 10,000-task, four-job case. That comparison neither supports retaining the bounded candidate nor tests a change to unbounded submission.

**Hypothesis:** Entering the CPU dispatcher once for the launch loop may reduce the cost of handing off a burst of unbounded children. The extra dispatch or changed scheduling order could instead slow small or nested calls. The current profiles do not establish which effect dominates.

## Goals / Non-Goals

**Goals:** Implement a single scheduling candidate that reduces the measured unbounded cost without weakening structured concurrency. Obtain a reproducible decision that also protects small, bounded, and JVM cases.

**Non-Goals:** A bounded or chunked replacement for `jobs = 0`, result-storage changes, dispatcher prewarming, coroutine runtime tuning, changes to `yield()` or benchmark aggregation, startup and cancellation tuning, or new public APIs.

## Decisions

### Submit the unbounded launch loop from the CPU context

Evaluate moving the structured launch scope onto `Dispatchers.Default` so its children inherit the dispatcher. Keep normal child start semantics and retain the existing result buffer, per-index writes, and join boundary. Share the strategy across both public overloads; keep their indexed iteration and validation behavior. Do not copy the caller's list or materialize a per-index input list.

This changes submission placement while keeping the work the same. A worker pool would remove most child creation, making it a different execution contract. Undispatched child start could execute the user block on the submitter before launch returns. Neither is a valid alternative here. The bounded worker pool and external-process path stay out of the candidate patch.

### Reuse the paired protocol with a separate primary case

Use the isolated patch-and-restore workflow and paired harness, but select this patch and primary case explicitly in a separate opt-in mode. Keep the existing bounded mode as the default. Use one Linux runner, the same source revision, build inputs, CPU affinity, and runtime parallelism for both binaries; treat the candidate patch as the only intentional difference. Use the existing complete rotations, distinct trial records, 12-sample starting count, and three-batch cap.

Compare median paired fractional differences against the 90th percentile of absolute A/A paired differences for the same metric and case, as in the [existing verdict evaluator](../../../benchmarks/harness/fanout_verdict.py). Predeclare the native 10,000-task jobs-0 whole-process wall time as primary. Report all protected cells and keep unresolved evidence inconclusive. Keep diagnostic dispatch timings and scheduler or allocation profiles separate from verdict inputs. Evidence that the candidate is faster is not evidence that local scheduling caused the improvement.

## Risks / Trade-offs

- **An extra dispatcher hop harms small or nested calls.** Protect the smaller scale in paired evidence and verify dispatch completes from both non-Default and Default callers. Do not prewarm the dispatcher or hide the hop from whole-process timing.
- **Changing scope ownership changes failure or cancellation.** Use coordinated test barriers rather than sleeps to verify sibling cancellation, cancellation during submission, and complete ordered publication only after success.
- **The runner cannot resolve a small change.** Keep raw observations and signed differences; do not extend or weaken the sampling policy after seeing the result. Record inconclusive evidence instead of promoting the candidate.

## Migration Plan

No migration or flag is needed for users. Evaluate the candidate outside the production source state and restore the baseline on completion or failure. Promote it only after the performance evidence and correctness checks pass. Record its disposition as evidence for parent task 2.4 without declaring any other parent task complete.
