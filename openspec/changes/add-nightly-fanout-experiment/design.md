# Design

## Context

The Linux benchmark job in `.github/workflows/nightly.yml` builds every target
and runs `harness.py --out results.json --cpus 0-3 --fanout-diagnostics`. It is
a whole-suite ranking run on shared hosts, and its JSON and rendered table are
the only benchmark artifacts. The pull-request benchmark job is a reduced-scale
correctness check.

The workspace already contains the uncommitted pieces for tasks 2.2 and 2.3 of
`improve-native-benchmark-performance`:

- [fanout-experiment.md](../../../benchmarks/harness/fanout-experiment.md) is
  the manual Linux protocol: A/A control, A/B candidate, fixed matrix, paired
  noise rule, and separate JFR profiling.
- `benchmarks/harness/fanout_experiment.py` collects two trials of that matrix
  and stores raw rows, provenance, diagnostic wall delta, and sample counts.
  It accepts one baseline artifact pair (A/A) or baseline and candidate pairs
  (A/B), validates build provenance and matching settings, requires four or
  more available CPUs, and refuses to overwrite an output file.
- `benchmarks/harness/test_fanout_experiment.py` covers role handling, rotations,
  diagnostic overhead separation, setting validation, and profile-image
  detection. The bounded result-storage candidate is a patch under
  `improve-native-benchmark-performance/experiments`; the production dispatcher
  matches HEAD. `build.gradle.kts` has a local `-PbenchJfr=true` switch that adds
  `--enable-monitoring=jfr` to the benchmark native image.

No workflow invokes any of this. The protocol still describes commands for an
operator, and no code computes the acceptance verdict.

## Goals / Non-Goals

**Goals:**

- Produce matched A/A and A/B evidence in CI on one Linux runner per run, with
  raw artifacts and an explicit acceptance verdict for the bounded
  result-storage candidate.
- Produce separate allocation and scheduler profiles for the unchanged baseline.
- Keep the existing full-suite benchmark job and artifact independent.

**Non-Goals:**

- No dispatcher, cancellation, memory, or native-image change. The production
  dispatcher stays at HEAD unless a later change retains the candidate.
- No new benchmark metrics, faster sampling, or changed acceptance thresholds.
- No automatic commit, merge, OpenSpec checkbox update, or production patch
  application. The job ends with evidence and a verdict for review.
- No experiment in pull-request CI. Hosted-runner noise is handled by the A/A
  band and can still make a night inconclusive.

## Decisions

### One separate nightly job

Add `fanout-experiment` as a new job in `nightly.yml`, on `ubuntu-latest`, next
to the existing `benchmarks` job. Both inherit `schedule` and
`workflow_dispatch`; the experiment has `timeout-minutes: 120`. A fresh runner
per job gives the experiment its own VM and disk, so the full suite and its
artifact cannot be disturbed by the longer run or by the profiling rebuild.
The existing job stays untouched.

The alternatives were appending steps to the existing job and adding a new
workflow. Appending would reuse one build but would put the experiment between
the suite and its uploaded report, let a JFR rebuild overwrite the timed native
binary, and mix two failure modes. A separate workflow would duplicate the
nightly schedule and could drift from the benchmark job's runner setup. One
additional job in the existing workflow keeps the trigger and setup together.

The job repeats the existing GraalVM, Go, and Rust setup needed by benchmark
helpers only where it builds them. It needs Python 3, a C compiler, and the
GraalVM 25 JDK. It does not build Cobra, clap, or picocli.

### A checked-in runner drives the protocol

Add a shell entry point under `benchmarks/harness` for the job and keep its
workflow YAML limited to checkout, toolchain setup, invocation, summary, and
upload. The entry point follows the protocol's exact commands: build the plain
baseline jar and native image, record both provenance files, copy them under
`build/fanout-experiment/baseline`, run A/A against those copies, apply the
recorded candidate patch, rebuild and record the same two candidate artifacts,
run A/B, then restore the patch.

The sequence runs A/A before the candidate build, so the control uses the
unchanged source tree. A/B runs after both binary sets are saved. The patch is
applied with `git apply --check` first; a rejected hunk fails the job before
measurement. Both `fanout_experiment.py` invocations use `--cpus 0-3` and a
new output path (`aa.json`, `ab.json`). Command output is captured to log files
while preserving the exit code. Existing runner exit status already covers
invalid warm-ups, failed rows, and changed artifact bytes.

### Evidence layout and provenance

`build/fanout-experiment/` holds:

- `baseline/` and `candidate/`: the fat jar, native binary, and each matching
  `.build-provenance.json`; provenance records travel beside the artifacts.
- `evidence/aa.json`, `evidence/ab.json`: raw runner reports.
- `evidence/verdict.json`, `evidence/report.md`: machine-readable and readable
  decisions.
- `evidence/logs/`, `evidence/build-args/`: command logs and native build-arg
  files; `evidence/applied.patch` and its SHA-256.
- `evidence/jfr/`: JVM and native recordings, event summaries, and the commands
  and profile-build identity used to produce them.

The nightly workflow uploads `build/fanout-experiment/evidence` as the
`fanout-experiment-evidence` artifact with 30-day retention, using `if: always()`
so failed measurements keep usable logs. Binaries remain ephemeral; revision,
patch, build commands, flags, input hashes, and artifact hashes make a rebuild
possible. The final pre-upload check lists the required files, so a missing
report or profile fails the job before a green upload.

The baseline build must report a clean source state. The candidate record will
report the applied patch via its dirty state and distinct binary hash. The
runner compares runtime settings, toolchain, declared native flags, and build
input hashes; the source tree path and artifact bytes are expected to be
shared or distinct as the protocol says. Profile records include the JFR build
argument and are never passed to timing.

### Verdict is computed from both reports

Add a small standard-library Python evaluator and focused tests. It consumes
the A/A and A/B JSON documents plus their expected mode and matrix, and writes
`verdict.json` and `report.md`. The evaluator owns validation of report shape,
two trials, both runtimes and all six task/job cases, role names, sample
pairing, and unchanged build/runtime settings; a structural mismatch is an
invalid experiment, not a candidate result.

For each protected or primary metric and case, the noise band is the
nearest-rank 90th percentile of `abs((B - A) / A)` over the paired A/A roles in
both trials. For A/B, pair baseline and candidate rounds within each trial and
take the median fractional change. Positive change means slower or larger.
The primary is uninstrumented native `wall_clock_ms` at 10,000 tasks and
`jobs=4`. Protected metrics are uninstrumented `wall_clock_ms` and
`peak_rss_kb` for every runtime/tasks/jobs case in the matrix.

The verdict is:

- `retained` only when the primary improves beyond its band in both A/B trials
  and no protected metric worsens beyond its band in both trials;
- `rejected` when both trials are complete and valid and that rule fails,
  including a protected-metric regression;
- `inconclusive` when unresolved variability remains after the sampling cap or
  paired evidence is missing.

Diagnostic rows and their wall delta stay beside each case in the report. They
never enter the primary or protected calculation. The evaluator exits zero for
all three verdicts; invalid arguments or malformed reports exit non-zero. The
workflow writes summary lines to `GITHUB_STEP_SUMMARY` and never changes source
or task checkboxes.

### Profiles come from the unchanged baseline

After the timed runs, revert the candidate patch and build the baseline native
image with a `-PbenchJfr=true` GraalVM build. Save that image separately and
capture the build-args report showing `--enable-monitoring=jfr`. The timing
runner already rejects a profile image.

For each runtime, task count (1,000 and 10,000), and job limit (0, 1, 4), run
the baseline binary with `-XX:StartFlightRecording=...settings=profile` under
`taskset -c 0-3` and the fan-out diagnostics mode. Produce a JFR recording per
case and `jfr summary` plus event output for allocation samples, execution
samples, and thread parks. Empty or unavailable events are recorded as
insufficient evidence. The primary and protected wall/RSS figures come only
from the ordinary artifacts.

### Nightly noise handling

The experiment uses the existing protocol unchanged: 12 samples per condition,
up to three complete batches when the range exceeds 20%, two trials with
reversed runtime order and rotated roles. GitHub-hosted runner noise can widen
the A/A band or leave a case unresolved. The evaluator reports that outcome,
and the workflow still succeeds with `inconclusive`. A maintainer can rerun
with `workflow_dispatch`; a self-hosted runner is out of scope until the hosted
evidence repeatedly proves unusable.

## Risks / Trade-offs

- Shared-runner noise may make many nights inconclusive → keep the A/A band and
  raw unresolved flags, allow manual reruns, and avoid claiming a speedup from
  an inconclusive record.
- Nightly wall time and Actions usage grow → separate bounded job with a
  120-minute timeout, no pull-request trigger, and evidence-only artifacts;
  binaries and Gradle caches stay outside retention.
- The candidate patch can stop applying when production code changes → the
  explicit `git apply --check` failure is visible; maintain the recorded patch
  with the candidate, do not auto-rebase it.
- Adding `-PbenchJfr=true` could accidentally contaminate timed artifacts →
  build the profiling image last, save it separately, inspect build args, and
  rely on the runner's profile-image rejection.
- GitHub-hosted `ubuntu-latest` can change CPU model between nights → all
  comparisons within a run share one runner; provenance records CPU, kernel,
  and affinity; only A/A-derived bands decide, never cross-night absolute
  values.

## Migration Plan

1. Commit the experiment protocol, runner, focused tests, bounded
   result-storage patch, `benchJfr` build switch, evaluator, and its tests
   together with the nightly workflow job.
2. Run one `workflow_dispatch` of the nightly workflow and verify both raw
   reports, verdict, logs, build provenance, and all JFR recordings upload.
3. Use the first complete qualifying evidence set to update
   `improve-native-benchmark-performance`: close 2.2 when the baseline and
   profiles meet its text, then close 2.3 only for a retained candidate applied
   separately or a rejected candidate with its recorded evidence.
4. Rollback is removing the `fanout-experiment` job and its helper script;
   stored artifacts remain. The production dispatcher is unchanged throughout.
