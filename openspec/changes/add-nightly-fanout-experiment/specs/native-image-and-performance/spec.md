## ADDED Requirements

### Requirement: Nightly paired fan-out experiment

The nightly Linux workflow MUST run a separate fan-out experiment job on its schedule and on manual dispatch. The existing full-suite benchmark job MUST keep its behavior and artifacts. All observations of one experiment run MUST share one runner, host, runtime configuration, and CPU affinity.

#### Scenario: Scheduled experiment

- **WHEN** the nightly schedule starts the workflow
- **THEN** the Linux experiment job runs beside the existing benchmark job and publishes separately named artifacts

#### Scenario: Manual experiment

- **WHEN** a maintainer dispatches the nightly workflow manually
- **THEN** the same experiment job runs with the same workload and acceptance protocol

### Requirement: Paired fan-out workload coverage

The experiment MUST collect an A/A control with two roles backed by the same baseline artifacts and an A/B comparison of that baseline against a candidate built after applying the recorded bounded result-storage patch. Both Laret JVM and Laret native MUST run at 1,000 and 10,000 tasks with jobs 0, 1, and 4 in two trials.

#### Scenario: A/A control

- **WHEN** the control report is produced
- **THEN** its two roles use byte-identical baseline artifacts and rotate through both diagnostic modes in every case

#### Scenario: A/B candidate

- **WHEN** the comparison report is produced
- **THEN** the candidate differs from the baseline by the recorded patch, uses distinct artifact hashes, and runs the same matrix

#### Scenario: Positive concurrency limits

- **WHEN** diagnostic rows are validated for jobs 1 or 4
- **THEN** exactly-once execution holds and the observed active task count stays within the requested positive limit

### Requirement: Candidate isolation and provenance

Every timed artifact MUST have a build-provenance record matching its bytes, with source revision and dirty state, toolchain, build flags, build inputs, and binary hash. Baseline and candidate MUST match on runtime and build settings. The workflow MUST apply the candidate patch only in its runner checkout and leave the production dispatcher and default concurrency unchanged.

#### Scenario: Comparable builds

- **WHEN** baseline and candidate artifacts enter a timed trial
- **THEN** their recorded runtime and build settings match and each record matches the artifact digest

#### Scenario: Mismatched evidence

- **WHEN** a provenance record is missing or indicates different toolchain, flags, build inputs, or runtime settings
- **THEN** the experiment fails before drawing a conclusion from those artifacts

#### Scenario: No production retention

- **WHEN** the job completes with any verdict
- **THEN** the production dispatcher remains as checked out and the job does not commit, push, or check OpenSpec tasks

### Requirement: Separate allocation and scheduler profiles

The experiment MUST build a profiling-only native image with JFR monitoring enabled and collect JVM and native profiles at 1,000 and 10,000 tasks with jobs 0, 1, and 4. Raw recordings MUST be published. Profile images MUST stay outside timed trials, and empty or unavailable profile events MUST be reported as insufficient evidence rather than zero cost.

#### Scenario: Profile image is excluded from timing

- **WHEN** an artifact was built with JFR monitoring enabled
- **THEN** the timing runner rejects it and the profiling report alone names it as the profile image

#### Scenario: Allocation and scheduler evidence

- **WHEN** profiling completes for a runtime, task count, and job limit
- **THEN** the raw JFR recording and its event summary are uploaded with the command and build identity

### Requirement: Diagnostic perturbation accounting

The experiment MUST keep diagnostic runs out of uninstrumented wall-time and peak-RSS metrics. The report MUST include the observed wall-time change from diagnostics for every artifact and case, and diagnostic runs MUST pass exactly-once and concurrency-limit checks before their overhead is reported.

#### Scenario: Overhead is reported separately

- **WHEN** a case has both plain and diagnostic rows
- **THEN** its report includes the paired wall-time delta beside the uninstrumented primary and protected metrics

#### Scenario: Instrumented check fails

- **WHEN** an instrumented row fails exactly-once or the concurrency-limit check
- **THEN** the evidence is marked invalid and does not support an acceptance verdict

### Requirement: Empirical acceptance verdict

The report MUST compute each metric's noise band from both A/A trials and apply the predeclared paired acceptance rule to both A/B trials. The primary metric is uninstrumented native wall time at 10,000 tasks with four jobs. Protected metrics are uninstrumented wall time and peak RSS across the complete workload matrix.

#### Scenario: Repeatable improvement

- **WHEN** the primary metric improves beyond its noise band in both A/B trials and no protected metric worsens beyond its band in both trials
- **THEN** the report marks the candidate eligible for retention and lists the affected metric, protected metrics, and raw evidence

#### Scenario: Rejected candidate

- **WHEN** both trials are complete and valid and the primary improvement does not exceed its noise band in both
- **THEN** the report marks the candidate rejected and claims no speedup

#### Scenario: Inconclusive candidate

- **WHEN** unresolved variability or missing evidence prevents the acceptance rule from deciding
- **THEN** the report marks the result inconclusive and claims no speedup

#### Scenario: Protected metric regression

- **WHEN** a protected metric worsens beyond its noise band in both A/B trials
- **THEN** the candidate is not eligible for retention regardless of the primary metric

### Requirement: Published evidence and failure boundaries

The experiment job MUST publish raw A/A and A/B reports, provenance, the applied patch and its digest, logs, profiles, diagnostic overhead, unresolved-variability flags, and the verdict whenever those artifacts exist. Timing outcomes, rejected candidates, and inconclusive verdicts MUST NOT fail the job or gate pull requests. Patch application errors, invalid provenance, failed deterministic checks, and missing required evidence MUST fail visibly.

#### Scenario: Complete reporting on unsuccessful candidate

- **WHEN** collection completes with a rejected or inconclusive candidate
- **THEN** the job publishes the full evidence set and its verdict without a failing timing gate

#### Scenario: Invalid experiment

- **WHEN** the candidate patch cannot be applied, an artifact fails its checks, or required evidence is absent
- **THEN** the job fails and the report identifies the invalid stage

#### Scenario: Pull requests stay unaffected

- **WHEN** a pull request runs the ordinary CI workflow
- **THEN** the nightly experiment does not run there and no timing or RSS threshold decides its status
