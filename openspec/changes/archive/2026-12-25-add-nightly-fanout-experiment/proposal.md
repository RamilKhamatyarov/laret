# Proposal

## Why

The nightly Linux job runs the full comparison suite and publishes one report.
That report mixes hosts across nights and carries no paired baseline/candidate
runs or allocation and scheduler profiles, so tasks 2.2 and 2.3 of
`improve-native-benchmark-performance` stay open. The experiment protocol and
runner exist in the working tree; the nightly workflow still never invokes them.

## What Changes

- Add a separate `fanout-experiment` job to the nightly Linux workflow, started
  by schedule and manual dispatch. It builds the baseline and patched candidate
  on the same runner and runs the existing A/A and A/B protocol at 1,000 and
  10,000 tasks with jobs 0, 1, and 4.
- Publish raw experiment JSON, build provenance, the applied patch, logs,
  diagnostic overhead measurements, and an explicit verdict of retained,
  rejected, or inconclusive without changing the existing full-suite artifact.
- Build a separate profiling-only native image with `-PbenchJfr=true` and
  collect JFR allocation and scheduler profiles for the same task and job
  matrix.
- Commit the experiment protocol, runner, focused tests, JFR build switch, and
  bounded result-storage patch that currently exist only as untracked or local
  edits. The production dispatcher stays unchanged until paired evidence
  supports the candidate.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `native-image-and-performance`: requires the nightly matched fan-out
  experiment, its separate profiling build, retained evidence, and reported
  acceptance outcome alongside the existing full-suite benchmark.

## Impact

Affected files are `.github/workflows/nightly.yml`, benchmark harness tooling
and tests under `benchmarks/harness`, the benchmark build in `build.gradle.kts`,
and the experiment artifacts under `openspec/changes/improve-native-benchmark-performance`.
Public APIs, runtime dependencies, default concurrency, release artifacts, and
the existing full-suite benchmark are unchanged. Timing results remain
non-gating; deterministic checks, provenance mismatches, and upload or
extraction failures are reported explicitly.
