# Implementation tasks

## 1. Establish comparison evidence

- [ ] 1.1 Reproduce the baseline table in the design from the identified artifact's valid raw samples; verify the archive digest, inputs, counts, units, measurement boundary and unresolved-variability labels. Record these alongside the Linux reproduction instructions.
- [ ] 1.2 Collect matched baseline-vs-baseline batches on the same host for native and JVM. Record binary identities, run order, wall-time and RSS noise bands before comparing candidates. In a separate diagnostic run, distinguish transport and encoder allocations from command-created strings; mark unavailable counters as unknown.

## 2. Bound and reuse inter-stage transport

- [ ] 2.1 Implement per-connection reusable transfer storage and split oversized byte writes. Document the maximum queued bytes, in-flight blocks and fixed working storage as functions of capacity. With deterministic test counters, assert the bound for a single oversized write, many short writes, and streams of increasing length.
- [ ] 2.2 Verify ownership and backpressure at capacity one using coordinated producer/consumer tests: mutate caller input after a completed write, read in fragments, pause at capacity, resume and compare output byte-for-byte. Exercise close and abandonment while full, final partial chunks, repeated EOF and failed-stage results; no sleeps as correctness assertions.
- [ ] 2.3 Benchmark the isolated transport candidate under the design's paired-run rule. Record both runtimes, raw results, diagnostic allocation counts and the retain/revise decision; do not describe a storage guarantee as an elapsed-time improvement.

## 3. Bound and reuse text encoding

- [ ] 3.1 Implement incremental UTF-8 encoding with bounded reusable working storage per intermediate writer; update the batching contract notes. Test oversized ASCII and multibyte writes, a split supplementary character, explicit flush and close, platform newlines and interleaved non-text bytes against expected bytes. Verify allocation bounds without including caller strings.
- [ ] 3.2 Evaluate the encoder separately against the accepted transport baseline, including short pipelines as a regression control. Record diagnostics separately from uninstrumented matched runs; revise a regressing implementation and report unresolved effects without claiming a speedup.

## 4. Verify integration

- [ ] 4.1 Run the existing pipeline and full JVM tests, Kotlin lint, and a native streaming smoke test. Verify buffered carry and dash substitution remain unchanged, streaming output goes directly to the sink, stderr stays separate, and process streams are restored after failure.
- [ ] 4.2 Run the unchanged full concurrency suite on pinned Linux CPUs. Record correctness checks, raw samples, medians, ranges and variability for both comparison batches; link each delta scenario to deterministic evidence. Keep performance thresholds out of PR gates.
