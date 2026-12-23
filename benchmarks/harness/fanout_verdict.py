#!/usr/bin/env python3
"""Validate paired fan-out reports and render a non-gating experiment verdict."""

import argparse
import json
import math
import re
import statistics
import sys
from pathlib import Path

from fanout_experiment import JOB_LIMITS, MAX_BATCHES, REPEATS, TASK_COUNTS, is_profile_build, matching_settings

RUNTIMES = {"jvm": "Laret JVM", "native": "Laret native"}
CASES = [(runtime, tasks, jobs) for runtime in RUNTIMES for tasks in TASK_COUNTS for jobs in JOB_LIMITS]
ROLES = {"A/A": ("baseline-a", "baseline-b"), "A/B": ("baseline", "candidate")}
METRICS = ("wall_clock_ms", "peak_rss_kb")
PRIMARY = ("native", 10000, 4)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(value, lower_bound):
    return type(value) in (int, float) and math.isfinite(value) and value > lower_bound


def subject_names(mode, runtime):
    return tuple(f"{RUNTIMES[runtime]} {role}" for role in ROLES[mode])


def settings(report, mode):
    p = report["provenance"]
    record = p["targets"]
    fields = ("host", "kernel", "cpu", "pinned_cpus", "transparent_hugepage", "jdk", "laret_commit")
    environment = {field: p[field] for field in fields}
    require(all(environment[field] for field in fields if field != "transparent_hugepage"),
            f"{mode}: incomplete host or build identity")
    require(environment["pinned_cpus"] == "0-3", f"{mode}: expected affinity 0-3")
    require(set(record) == {name for runtime in RUNTIMES for name in subject_names(mode, runtime)},
            f"{mode}: missing or unexpected artifact role")
    for runtime in RUNTIMES:
        before, after = (record[name] for name in subject_names(mode, runtime))
        for i, subject in enumerate((before, after)):
            build = subject["build"]
            require(re.fullmatch(r"[a-f0-9]{64}", subject["sha256"]) and build["sha256"] == subject["sha256"],
                    f"{mode} {runtime}: invalid or mismatched artifact digest")
            source = build["source_at_build"]
            require(source["revision"] == environment["laret_commit"] and source["dirty"] is (mode == "A/B" and i == 1),
                    f"{mode} {runtime}: unexpected checkout revision or dirty state")
            require(bool(build["toolchain"] and build["build_command"] and build["build_inputs_sha256"]),
                    f"{mode} {runtime}: incomplete build record")
            require(not is_profile_build(subject), f"{mode} {runtime}: profiling image entered timing")
            if runtime == "jvm":
                require(re.fullmatch(r"[a-f0-9]{64}", subject["launcher_sha256"]),
                        f"{mode} {runtime}: missing Java launcher digest")
        require(matching_settings(before, after), f"{mode} {runtime}: build or runtime settings differ")
        require(runtime != "jvm" or before["launcher_sha256"] == after["launcher_sha256"],
                f"{mode} {runtime}: Java launchers differ")
        require((before["sha256"] == after["sha256"]) == (mode == "A/A"),
                f"{mode} {runtime}: artifact hashes do not match experiment mode")
    return environment


def check_case(case, mode, key):
    runtime, tasks, jobs = key
    label = f"{mode} {runtime}/{tasks}/{jobs}"
    names = subject_names(mode, runtime)
    expected = {f"{name}/{probe}" for name in names for probe in ("plain", "diagnostic")}
    rows = case["rows"]
    require(set(rows) == expected, f"{label}: missing or unexpected sample role")
    warmups = case["warmup"]
    require(sorted(s["target"] for s in warmups) == sorted(names) and all(s["valid"] is True for s in warmups),
            f"{label}: missing or invalid warm-up")
    counts = {len(row["samples"]) for row in rows.values()}
    require(len(counts) == 1 and counts <= {REPEATS * n for n in range(1, MAX_BATCHES + 1)},
            f"{label}: samples are not paired in complete batches")
    count = counts.pop()
    order = case["order"]
    first = order[:4]
    require(len(order) == 4 * count and set(first) == expected, f"{label}: missing measurement order")
    for i in range(count):
        rotation = i % 4
        require(order[4 * i:4 * i + 4] == first[rotation:] + first[:rotation],
                f"{label}: measurement order is not balanced")

    for name, row in rows.items():
        diagnostics = name.endswith("/diagnostic")
        required = ("workload", "completed", "sum") + (
            ("exactly_once", "concurrency_limit") if diagnostics else ("uninstrumented",)
        )
        require(row["passed"] is True, f"{label} {name}: failed row")
        for sample in row["samples"]:
            params = sample["parameters"]
            require(sample["valid"] is True and sample["target"] == name and sample["scenario"] == "A-fanout"
                    and params["tasks"] == tasks and params["jobs"] == jobs
                    and params["dispatch_diagnostics"] is diagnostics and sample["exit_code"] == 0
                    and all(sample["checks"].get(check) is True for check in required),
                    f"{label} {name}: invalid sample or failed correctness check")
            require(all(number(sample[metric], 0) for metric in METRICS),
                    f"{label} {name}: measurement must be positive and finite")
            if diagnostics:
                region = sample["dispatch_region_ms"]
                require(type(sample["peak_active_tasks"]) is int and 1 <= sample["peak_active_tasks"] <= (jobs or tasks)
                        and type(region) in (int, float) and math.isfinite(region) and region >= 0,
                        f"{label} {name}: invalid dispatch measurement")

    overhead = case["diagnostic_wall_delta_fraction"]
    require(set(overhead) == set(names) and all(
        number(overhead[name], -1) and math.isclose(overhead[name], statistics.median(
            ratios(case, name, name, "wall_clock_ms", second_probe="diagnostic")
        ), abs_tol=1e-12) for name in names
    ), f"{label}: missing or inconsistent diagnostic overhead")
    require(type(case["unresolved_variability"]) is bool, f"{label}: missing variability status")


def validate(report, mode):
    protocol = report["protocol"]
    require(protocol["mode"] == mode and list(protocol["tasks"]) == list(TASK_COUNTS)
            and list(protocol["jobs"]) == list(JOB_LIMITS) and protocol["repeats"] == REPEATS
            and protocol["max_sample_batches_per_case"] == MAX_BATCHES and protocol["relative_range_limit"] == 0.2,
            f"{mode}: unexpected sampling protocol")
    require(report["artifacts_unchanged"] is True, f"{mode}: artifacts changed during measurement")
    require(len(report["trials"]) == 2, f"{mode}: expected two trials")
    result = []
    for trial in report["trials"]:
        cases = {(row["runtime"], row["tasks"], row["jobs"]): row for row in trial}
        require(len(trial) == len(CASES) and set(cases) == set(CASES),
                f"{mode}: expected each runtime, task count, and job limit once per trial")
        for key, case in cases.items():
            check_case(case, mode, key)
        result.append(cases)
    return result


def ratios(case, before, after, metric, second_probe="plain"):
    left = case["rows"][f"{before}/plain"]["samples"]
    right = case["rows"][f"{after}/{second_probe}"]["samples"]
    return [(b[metric] - a[metric]) / a[metric] for a, b in zip(left, right)]


def evaluate(aa, ab):
    require(settings(aa, "A/A") == settings(ab, "A/B"), "A/A and A/B host/build identities differ")
    for runtime in RUNTIMES:
        control = aa["provenance"]["targets"][subject_names("A/A", runtime)[0]]
        baseline = ab["provenance"]["targets"][subject_names("A/B", runtime)[0]]
        require(control == baseline, f"{runtime}: A/A and A/B baseline records differ")
    controls, comparisons = validate(aa, "A/A"), validate(ab, "A/B")
    metrics, diagnostics = [], []
    for key in CASES:
        runtime, tasks, jobs = key
        for mode, trials in (("A/A", controls), ("A/B", comparisons)):
            for i, trial in enumerate(trials, 1):
                diagnostics.append({
                    "mode": mode, "trial": i, "runtime": runtime, "tasks": tasks, "jobs": jobs,
                    "wall_delta_fraction": trial[key]["diagnostic_wall_delta_fraction"],
                    "unresolved_variability": trial[key]["unresolved_variability"],
                })
        for metric in METRICS:
            noise = sorted(abs(delta) for trial in controls for delta in
                           ratios(trial[key], *subject_names("A/A", runtime), metric))
            band = noise[math.ceil(0.9 * len(noise)) - 1]
            changes = [statistics.median(ratios(trial[key], *subject_names("A/B", runtime), metric))
                       for trial in comparisons]
            metrics.append({
                "runtime": runtime, "tasks": tasks, "jobs": jobs, "metric": metric,
                "noise_band": band, "paired_changes": changes,
                "primary": key == PRIMARY and metric == "wall_clock_ms",
                "protected_regression": all(change > band for change in changes),
            })

    primary = next(row for row in metrics if row["primary"])
    if any(row["unresolved_variability"] for row in diagnostics):
        verdict, reason = "inconclusive", "Variability remained unresolved at the sampling cap."
    elif any(row["protected_regression"] for row in metrics):
        verdict, reason = "rejected", "A protected metric worsened beyond its band in both trials."
    elif not all(change < -primary["noise_band"] for change in primary["paired_changes"]):
        verdict, reason = "rejected", "Primary improvement did not exceed its noise band in both trials."
    else:
        verdict, reason = "retained", "Primary improvement repeated without a protected-metric regression."
    return {"verdict": verdict, "reason": reason, "metrics": metrics, "diagnostics": diagnostics}


def render(result):
    summary = (
        f"## Paired fan-out experiment: {result['verdict']}\n\n"
        f"{result['reason']} This verdict does not modify production code.\n\n"
        "See `fanout-experiment-evidence` for raw trials, provenance, and profiles.\n"
    )
    text = [
        summary, "Positive changes mean slower or larger. All measurements below are uninstrumented.",
        "", "| Runtime | Tasks | Jobs | Metric | A/A noise | A/B trial 1 | A/B trial 2 | Classification |",
        "| --- | ---: | ---: | --- | ---: | ---: | ---: | --- |",
    ]
    for row in result["metrics"]:
        first, second = row["paired_changes"]
        label = "primary and protected" if row["primary"] else "protected"
        if row["protected_regression"]:
            label += " (regressed)"
        text.append(
            f"| {row['runtime']} | {row['tasks']} | {row['jobs']} | {row['metric']} | "
            f"{row['noise_band']:.2%} | {first:+.2%} | {second:+.2%} | {label} |"
        )
    text += ["", "### Diagnostic overhead", "",
             "| Mode | Trial | Runtime | Tasks | Jobs | Role wall-time deltas | Unresolved |",
             "| --- | ---: | --- | ---: | ---: | --- | --- |"]
    for row in result["diagnostics"]:
        deltas = ", ".join(f"{role}: {delta:+.2%}" for role, delta in row["wall_delta_fraction"].items())
        text.append(f"| {row['mode']} | {row['trial']} | {row['runtime']} | {row['tasks']} | {row['jobs']} | "
                    f"{deltas} | {'yes' if row['unresolved_variability'] else 'no'} |")
    return "\n".join(text) + "\n", summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("aa", type=Path)
    parser.add_argument("ab", type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        result = evaluate(json.loads(args.aa.read_bytes()), json.loads(args.ab.read_bytes()))
        report, summary = render(result)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        for name, content in (("verdict.json", json.dumps(result, indent=2, allow_nan=False) + "\n"),
                              ("report.md", report), ("summary.md", summary)):
            (args.out_dir / name).write_text(content, encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        print(f"Invalid fan-out evidence: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
