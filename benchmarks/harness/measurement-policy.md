# Measurement records

Schema 2 retains its existing aggregate field names. New harness output adds
`samples`, `sample_counts` and `metric_ranges` to each measurement, so existing
aggregate readers remain compatible. Historical schema-2 records without these
fields remain readable but cannot establish current policy compliance.

Each sample retains target, workload parameters, checks, exit status, error,
measurement boundary and every available metric. Missing values remain null,
not zero. Non-finite observations are retained as explicit strings such as
`nan` or `inf`, with an invalid reason; output is strict JSON, not JSON containing
NaN tokens. A missing required metric, negative measurement, failed check or
unexpected exit makes the sample invalid. Optional resident-memory diagnostics
may be unavailable without invalidating the timed run.

Summaries use valid samples only, report their actual count, median and observed
range, and preserve all invalid records. Any invalid sample fails the combined
measurement and suppresses performance target verdicts. A subset median does
not rescue a failed comparison. Observed ranges are not confidence intervals.

Whole-process timing is the helper's monotonic fork-to-wait4 interval. Peak RSS
is wait4 ru_maxrss for the measured child. Cancellation latency currently ends
when Python observes the helper exiting; it includes observer/helper overhead
and must not be interpreted as pure cleanup latency. Resident snapshots and
peak RSS are different observations and must not be added together.

Run deterministic unit tests on any platform:

```sh
python -m unittest discover benchmarks/harness -v
```

The actual measurement harness remains Linux-only. Reading or rendering a saved
artifact on Windows does not reproduce its benchmark results.

## Sampling

Full runs default to ten timed samples for every case because every case also
measures memory. Requested counts are raised to at least ten and rounded up to
complete target-order rotations. Cancellation uses its separately requested
minimum with the same policy. Quick runs remain reduced-scale smoke checks and
may have one sample. Skipping warm-up is allowed only for quick runs.

The discarded warm-up is a separate process per target, recorded with its
correctness/validity results outside timed samples. A failed warm-up fails the
harness. It does not initialize the measured JVM's JIT or thread pools.

If an observed metric range divided by its positive median exceeds 0.2, another
complete balanced batch is collected for all targets in that case. The default
cap is three batches, configurable by `--max-sample-batches`. No outlier is
trimmed; failures do not trigger replacement batches. At the cap, unresolved
variability is reported as inconclusive and target verdicts are suppressed.
Variability never fails correctness or a PR. Zero medians are not used as ratio
denominators. The range rule is a declared sampling heuristic, not a statistical
significance test. Actual per-case sample counts, not requested counts, govern
the report.
