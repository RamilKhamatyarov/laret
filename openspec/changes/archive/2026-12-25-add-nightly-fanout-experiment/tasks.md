# Tasks

## 1. Land the experiment inputs

- [x] 1.1 Put the existing fan-out protocol, experiment runner, focused tests,
  bounded result-storage patch, and `-PbenchJfr=true` build switch under version
  control with the workflow change. Verify `python3 -m unittest discover
  benchmarks/harness -p 'test_fanout_experiment.py' -v` passes, the patch
  applies with `git apply --check`, and `BoundedDispatcherTest` and
  `ParallelDispatcherTest` pass with it applied temporarily.

## 2. Acceptance evaluator

- [x] 2.1 Add `benchmarks/harness/fanout_verdict.py` with a pure report loader
  and validator for one A/A and one A/B report: modes, two trials, both runtimes,
  all six task/job cases, expected roles, paired samples, unchanged artifacts,
  and matching build/runtime settings. Verify focused unit tests accept a
  minimal valid report and reject a missing trial, role, case, or mismatched
  setting with a non-zero exit.
- [x] 2.2 Compute each metric/case noise band as the nearest-rank 90th
  percentile of absolute paired A/A change across both trials, the per-trial
  A/B median paired fractional change, and the primary/protected verdict.
  Verify synthetic reports cover `retained`, `rejected`, protected RSS or wall
  regression, a zero-width band, reversed runtime/trial order, and
  `inconclusive` from unresolved variability.
- [x] 2.3 Render `verdict.json` and `report.md` with per-case bands, A/B changes,
  diagnostic wall deltas, unresolved flags, and the primary/protected
  classification; write a concise `GITHUB_STEP_SUMMARY` section. Verify tests
  check all three verdict strings, that diagnostic rows never affect the
  verdict, and that a missing required case produces invalid evidence rather
  than an empty success.
- [x] 2.4 Document the evaluator command, inputs, outputs, and verdict meaning
  in `benchmarks/harness/fanout-experiment.md`. Verify the documented command
  runs against a checked-in synthetic fixture and regenerates the expected
  `verdict.json`.

## 3. Experiment driver and profiles

- [x] 3.1 Add the checked-in Linux driver under `benchmarks/harness` that
  builds the plain baseline jar and native image, records both provenance files,
  saves them beside the binaries under `build/fanout-experiment/baseline`, and
  invokes A/A with `--cpus 0-3`. Verify a fake-command unit test covers build
  order, provenance copies, log capture, and propagation of a failed build.
- [x] 3.2 Add candidate handling to the driver: copy the recorded patch and
  digest, run `git apply --check`, apply it, rebuild both candidate artifacts,
  save their provenance under `build/fanout-experiment/candidate`, and invoke
  A/B before restoring the patched source. Verify fake-command tests cover the
  apply failure path and the exact matrix arguments, and a manual Linux dry
  sequence confirms the working tree returns to its starting state.
- [x] 3.3 Add the evidence gate and verdict step: require both reports, both
  artifact provenance sets, patch digest, logs, and the populated verdict;
  generate `report.md`; fail without uploading green evidence when a required
  file is absent. Verify the gate with a complete temporary fixture and with
  each required path removed.
- [x] 3.4 After timed runs, restore the baseline source and build the
  profiling-only native image with `-PbenchJfr=true`; verify the captured build
  args contain `--enable-monitoring=jfr` and the timing runner rejects that
  image. Capture and summarize JVM and native JFR recordings for tasks 1,000 and
  10,000 with jobs 0, 1, and 4; verify the evidence contains six recordings per
  runtime and explicit insufficient-evidence text when an event or recording
  is unavailable.

## 4. Nightly workflow integration

- [x] 4.1 Add a `fanout-experiment` job to `.github/workflows/nightly.yml` on
  `ubuntu-latest`, with the same schedule and manual-dispatch triggers, GraalVM
  25 and build prerequisites, `timeout-minutes: 120`, and an invocation of the
  driver for CPUs 0-3. Verify the workflow YAML parses, the job is present for
  both triggers, no trigger is added to pull requests, and the existing
  `benchmarks` job still runs the full suite with its original command.
- [x] 4.2 Add the job summary and an `if: always()` upload of
  `build/fanout-experiment/evidence` as `fanout-experiment-evidence` with
  30-day retention. Verify a focused test inspects the job for the upload path,
  condition, artifact name, and retention, and that the job publishes the
  rejected and inconclusive verdicts without a failing timing gate.
- [x] 4.3 Update `benchmarks/harness/fanout-experiment.md` with the nightly job
  trigger, artifact names, verdict fields, failure meanings, and rerun command,
  including the distinction between complete evidence with a rejected candidate
  and a green nightly run with an inconclusive verdict. Verify the document
  names every uploaded evidence category and the existing manual protocol
  commands remain valid.

## 5. Integration and task hand-off

- [x] 5.1 Run the full harness Python test suite on Linux, the focused
  dispatcher JVM tests and `ktlintCheck`, `bash -n` on the new shell driver, and
  `git diff --check`. Verify the new tests run in the ordinary test discovery
  and the existing benchmark job's commands are byte-for-byte unchanged.
- [x] 5.2 Dispatch the nightly workflow manually and verify the uploaded
  `fanout-experiment-evidence` artifact contains `aa.json`, `ab.json`,
  `verdict.json`, `report.md`, baseline and candidate provenance, applied patch
  and digest, command logs, and all 12 JFR recordings with summaries. Verify
  the existing `concurrency-benchmarks` artifact still contains only
  `results.json` and `benchmarks-table.md`.
- [x] 5.3 Read the qualifying verdict and update
  `improve-native-benchmark-performance` accordingly: check 2.2 once its
  baseline and profile evidence exists; check 2.3 for a retained candidate
  after applying the patch in production and passing its tests, or for a
  rejected candidate with the rejection recorded. An inconclusive candidate
  verdict leaves 2.3 unchecked and supports no speedup claim; leave
  2.4 for its own candidate against the new baseline.

## Workflow follow-up

- Hosted verification: [run 50871314064](https://github.com/RamilKhamatyarov/laret/actions/runs/50871314064)
  passed all four jobs on `abd87b2`, which is feature commit `819fc69a` plus a
  `push` trigger on temporary branch `run/fanout-experiment-20261221`. The
  fanout job log reports `Ran 62 tests` with `OK`, `BUILD SUCCESSFUL` for the
  focused dispatcher tests and `ktlintCheck`, and a successful evidence gate.
  `bash -n` and `git diff --check` passed locally.
- The uploaded `fanout-experiment-evidence` archive has 85 files and SHA-256
  `935f19bb7648ea1fb72830548535c17b029d9456d12107522a076061ba510c63`.
  It contains both reports, `verdict.json`, `report.md`, `summary.md`, the
  applied patch and digest, command logs, baseline/candidate/profile
  provenance and build args, and all 12 JFR recordings with summaries,
  extracted events, and availability reports. Six recordings flag at least
  one unavailable event as insufficient evidence. Revalidating the downloaded
  files reproduces the three verdict outputs after normalizing local Windows
  newlines. The same run's `concurrency-benchmarks` archive contains only
  `results.json` and `benchmarks-table.md`.
- The verdict is `inconclusive`: 38 of 48 case/mode/trial entries retained
  unresolved variability at the sampling cap. The primary native wall-time
  changes at 10,000 tasks and four jobs were -6.16% and -5.29% against a
  23.68% A/A noise band; no protected metric worsened beyond its band. The
  candidate stays out of production and no speedup is claimed. Baseline and
  profile evidence closes 2.2; 2.3 and 2.4 remain open.
- Manual `workflow_dispatch` [run 51818672519](https://github.com/RamilKhamatyarov/laret/actions/runs/51818672519)
  on `606779e` passed both Linux benchmark jobs. The separate macOS Intel
  native build failed. Both local artifact digests match GitHub:
  `fanout-experiment-evidence-3.zip` is SHA-256
  `902ea92a3bcdd75113d5d1f70b86e1ff3a432e70397e2222bc31fa7f3a5d3d51`;
  `concurrency-benchmarks-4.zip` is
  `9c70036e82d0a8c95bd5ed1580b2627ab8bbbd1abc66ee140f12f6816f5a0f9a`.
  The first contains all 85 files and 12 JFR recordings; the second contains
  only `results.json` and `benchmarks-table.md`. Recomputed verdict and
  reports match. The verdict is inconclusive: 47 of 48 entries retained
  unresolved variability; the primary changes were -2.05% and -2.51% against
  a 20.30% A/A noise band. No production candidate is retained.
- Archive this change after the workflow-dispatch run and its evidence meet
  the capability contract.
