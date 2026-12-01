# Implementation evidence

## Artifact inspected

The local concurrency ZIP on November 26 has SHA-256
`3da39b3c4c016071f39354ea4be00a789b6ac20eec5320d23b18ff685f6052e0`.
Its schema-2 JSON identifies revision `81ddfb7387acc1ed74cf13e4f51ee15f594941b2`,
an Intel Xeon Platinum 8370C hosted runner, three ordinary repetitions and nine
cancellation repetitions. It differs from the older EPYC artifact used in the
design. No cross-host code-speedup conclusion is drawn.

## Completed

- 1.1: additive complete sample records, explicit invalidity, strict JSON,
  counts/ranges and historical report limitations. Offline parsing/rendering
  of the current ZIP succeeds without running its benchmark.
- 1.2: ten-sample memory minimum, complete target rotations, bounded additional
  noisy batches, separately recorded discarded warm-ups and smoke-only quick
  runs. Variability is informational, never a correctness failure.

Verification: `python -m unittest discover benchmarks/harness` passes 27 tests;
`openspec validate improve-native-benchmark-performance --strict` passes;
`git diff --check` passes.

## In progress and blocked verification

Task 1.3 has deadline-aware readiness/draining, process-group cleanup and strict
cleanup-token parsing, with portable unit tests. It remains unchecked: controlled
Linux tests for actual helper failure, timeout, descendants and reaping are not
implemented/verified. No benchmark was executed on Windows. This task is not
accepted based on mocked process-group tests.

Tasks 1.4 through 5.3 remain open. In particular no comparable new baseline,
allocation profile, cancellation phase attribution or private-memory mapping
measurement exists, and no Kotlin/runtime optimization or measured improvement
is claimed. The full Gradle/native quality gates were not run for these
Python-only changes. Nothing was committed.
