# Fan-out baseline and result-storage experiment

This is the Linux protocol for OpenSpec tasks 2.2 and 2.3. Published nightly
artifacts are context, not paired runs. Use one otherwise-idle Linux host,
the same four pinned CPUs, Java/GraalVM versions, heap and scheduler settings,
and the same checkout path for both builds. Save the original binaries before
building the candidate. Do not mix profile builds into the timing data.

## Nightly collection

The `fanout-experiment` job runs on the nightly schedule and on manual
dispatch. It uses its own Linux runner alongside the existing concurrency
benchmark job. Push the workflow, harness, tests, and experiment patch
together before dispatching. In GitHub, choose **Actions > Nightly Native
Build > Run workflow** and select that branch. The scheduled job uses the
default branch once the change lands there. The job runs the Linux harness
and dispatcher checks before collecting evidence. To dispatch from the CLI
on the currently checked-out, pushed branch:

```bash
gh workflow run nightly.yml --ref "$(git branch --show-current)"
```

The **fanout-experiment-evidence** artifact is kept for 30 days. It contains
the raw `aa.json` and `ab.json` reports (including sample order, diagnostic
overhead, ranges and variability flags), `verdict.json`, `report.md`, the
applied patch and its SHA-256, command logs, and baseline, candidate and
profiling build provenance and flags. The `jfr/` directory holds 12
recordings with summaries, extracted events and availability reports.
Build artifacts themselves are ephemeral. The separate
**concurrency-benchmarks** artifact is unchanged.

A green job means the evidence was collected and passed deterministic
validation. It can say `retained` (eligible for review, not applied),
`rejected` (valid evidence did not support retention), or `inconclusive`
(unresolved variation leaves the experiment undecided). A bad patch,
incomparable or invalid evidence, failed extraction, or missing required file
fails the job. Any logs and reports already written remain available for
upload; the job summary identifies the failed stage.

## Capture build identities

Run from the repository root in an isolated checkout. Use the same command
and environment for both the baseline and the candidate. Set `variant=baseline`
first and `variant=candidate` only after applying the experimental patch.

```bash
variant=baseline
out="build/fanout-experiment/$variant"
mkdir -p "$out"
./gradlew --quiet --console=plain benchShadowJar nativeBenchCompile recordBenchNativeBuildArgs
jar=build/libs/laret-bench-fat.jar
native=build/native/nativeBenchCompile/laret-bench
python3 benchmarks/harness/build_provenance.py "$jar" "$PWD" java \
  ./gradlew --quiet --console=plain benchShadowJar nativeBenchCompile recordBenchNativeBuildArgs
BENCH_NATIVE_BUILD_ARGS=build/reports/benchmarks/native-build-args.txt \
  python3 benchmarks/harness/build_provenance.py "$native" "$PWD" "$GRAALVM_HOME/bin/native-image" \
  ./gradlew --quiet --console=plain benchShadowJar nativeBenchCompile recordBenchNativeBuildArgs
cp "$jar" "$jar.build-provenance.json" "$native" "$native.build-provenance.json" "$out/"
```

After saving and measuring the baseline, apply the
[bounded result-storage patch](../../openspec/changes/improve-native-benchmark-performance/experiments/bounded-result-storage.patch)
in the isolated checkout:

```bash
patch=openspec/changes/improve-native-benchmark-performance/experiments/bounded-result-storage.patch
git apply --unidiff-zero --check "$patch"
git apply --unidiff-zero "$patch"
./gradlew test --tests '*BoundedDispatcherTest' --tests '*ParallelDispatcherTest'
```

Rebuild with `variant=candidate` and the same build command. Do not retain the
patch in production until the acceptance rule below is met.

## Measure and decide

```bash
base=build/fanout-experiment/baseline
cand=build/fanout-experiment/candidate
python3 benchmarks/harness/fanout_experiment.py --cpus 0-3 \
  --jvm "$base/laret-bench-fat.jar" --native "$base/laret-bench" \
  --out build/fanout-experiment/aa.json
python3 benchmarks/harness/fanout_experiment.py --cpus 0-3 \
  --jvm "$base/laret-bench-fat.jar" "$cand/laret-bench-fat.jar" \
  --native "$base/laret-bench" "$cand/laret-bench" \
  --out build/fanout-experiment/ab.json
```

Each invocation runs two separate trials at 1,000 and 10,000 tasks with jobs
0, 1, and 4 for each runtime. Every case rotates the two roles and two probe
modes, with 12 samples per condition and up to three complete batches. Save
both JSON files, including run order, failed samples, discarded warm-ups,
build data, elapsed-time ranges, and the per-role diagnostic overhead.

Evaluate the two reports together:

```bash
folder=build/fanout-experiment
python3 benchmarks/harness/fanout_verdict.py "$folder/aa.json" "$folder/ab.json" --out-dir "$folder"
```

The evaluator writes per-case `noise_band`, `paired_changes`, protected
regressions, diagnostic deltas, and unresolved statuses to `verdict.json`.
It also writes `report.md` and the short `summary.md` used by GitHub Actions.
All three valid verdicts exit zero; malformed reports or mismatched settings
return a nonzero exit. To exercise the command without running a benchmark:

```bash
folder=build/synthetic-fanout
python3 benchmarks/harness/fixtures/fanout_reports.py "$folder"
python3 benchmarks/harness/fanout_verdict.py "$folder/aa.json" "$folder/ab.json" --out-dir "$folder"
python3 -c 'import json; d=json.load(open("build/synthetic-fanout/verdict.json")); assert d["verdict"]=="retained"'
```

Predeclare acceptance before building the candidate:

- The primary metric is uninstrumented native whole-process time at 10,000
  tasks and four jobs. Protected metrics are uninstrumented wall time and peak
  RSS at every JVM/native workload. Exactly-once checks and concurrency bounds
  must pass in diagnostic runs. No timing threshold gates pull requests.
- For each metric and case, pair the two A/A roles by round within a trial.
  The noise band is the nearest-rank 90th percentile of
  `abs((B - A) / A)` across both A/A trials. Use the median paired fractional
  change for each A/B trial. Require a primary improvement outside the band
  in both trials and no protected metric worsening outside its band in both
  trials. This is an empirical rule, not a significance test.
- Invalidate comparisons if artifacts, runtime settings, affinity, host,
  provenance or workload do not match where required, or if deterministic
  checks fail. Leave cases flagged for unresolved variability inconclusive
  after the sampling cap. Do not remove failed samples or use diagnostic wall
  time as the primary metric. A candidate with inconclusive evidence stays
  outside production and must not be reported as a speedup.

## Capture allocations and scheduler evidence separately

Use the JDK's Flight Recorder with profiling settings. On Native Image, build
a separate copy with `./gradlew nativeBenchCompile -PbenchJfr=true` before
passing `-XX:StartFlightRecording`; that image is for profiling only. See the
[GraalVM JFR documentation](https://www.graalvm.org/jdk25.5/reference-manual/native-image/debugging-and-diagnostics/JFR/).
Keep the profile image, recording configuration, commands, and raw recordings.
With the same affinity, repeat the following for each task count and job
limit, replacing `runtime`, `tasks`, and `jobs` in the output names:

```bash
tasks=10000 jobs=4
recording="build/fanout-experiment/jvm-$tasks-$jobs.jfr"
taskset -c 0-3 java "-XX:StartFlightRecording=filename=$recording,settings=profile" \
  -jar "$base/laret-bench-fat.jar" bench fanout --tasks "$tasks" --jobs "$jobs" --diagnostics
recording="build/fanout-experiment/native-$tasks-$jobs.jfr"
taskset -c 0-3 build/native/nativeBenchCompile/laret-bench \
  "-XX:StartFlightRecording=filename=$recording,settings=profile" \
  bench fanout --tasks "$tasks" --jobs "$jobs" --diagnostics
jfr summary "$recording"
jfr print --events jdk.ObjectAllocationSample,jdk.ExecutionSample,jdk.ThreadPark "$recording"
```

Report events whose stacks actually implicate dispatch and the coroutine
scheduler, separately from CLI startup. Allocation samples are not exact
byte counts; an empty profile on a short run or an event unavailable on
the runtime is insufficient evidence, not zero cost. If the sampling window
is too short, keep the short-run artifacts and collect a separate diagnostic
profile with a longer workload before attributing a bottleneck. Do not use
that longer workload for the primary comparison.
