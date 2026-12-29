## ADDED Requirements

### Requirement: Candidate-specific unbounded fan-out comparison

An unbounded scheduling candidate MUST be evaluated independently of bounded result-storage changes. Its primary metric MUST be uninstrumented native whole-process wall time at 10,000 tasks and jobs 0. Uninstrumented wall time and peak RSS MUST be protected across JVM and native at 1,000 and 10,000 tasks with jobs 0, 1, and 4.

#### Scenario: An unbounded candidate is evaluated

- **WHEN** a scheduling candidate is built and evaluated
- **THEN** the report identifies its patch and binaries, matches the A/A control with the A/B comparison on one Linux host and runtime configuration, and labels the unbounded native case as primary and all twelve workload cases as protected

#### Scenario: The bounded experiment still runs

- **WHEN** the existing nightly bounded result-storage experiment is run
- **THEN** its input patch, primary metric, workload, and output artifact contract remain unchanged

### Requirement: Unbounded fan-out optimization acceptance

An unbounded scheduling candidate MUST keep the ordered results, concurrency, failure, and cancellation contracts of both programmatic overloads. It MUST NOT be retained unless both independent paired trials improve the primary metric beyond its A/A noise band and no protected metric worsens beyond its own band in both trials.

#### Scenario: A valid scheduling improvement repeats

- **WHEN** both trials are valid, variability is resolved, and the candidate passes the improvement and protected-metric rules
- **THEN** it qualifies for retention only after the dispatcher correctness checks pass, and the evidence identifies the improvement measured by the primary metric

#### Scenario: Evidence does not justify retention

- **WHEN** the candidate fails a correctness check, misses the improvement rule, regresses a protected metric in both trials, or remains inconclusive at the sampling cap
- **THEN** the report preserves the disposition and its evidence, the baseline remains in production, and no speedup is claimed
- **AND** timing, memory, or unresolved variability alone does not fail a PR correctness gate

#### Scenario: Diagnostic attribution is limited

- **WHEN** dispatch-region timings or profiles are collected
- **THEN** the report separates them from uninstrumented whole-process timing, discloses instrumentation overhead and unavailable signals, and does not infer a scheduling mechanism from wall time alone
