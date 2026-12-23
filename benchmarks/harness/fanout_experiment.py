#!/usr/bin/env python3
"""Collect two interleaved Linux fan-out trials without changing the headline suite."""

import argparse
import json
import os
import statistics
import sys
from dataclasses import asdict
from pathlib import Path

import harness
from build_provenance import sha256

TASK_COUNTS = (1000, 10000)
JOB_LIMITS = (0, 1, 4)
REPEATS = 12  # Complete rotations of two binaries times two diagnostic modes.
MAX_BATCHES = 3


def collect_case(artifacts, cpus, tasks, jobs, run=harness.scenario_fanout):
    modes = {}
    targets = []
    for artifact in artifacts:
        for diagnostics in (False, True):
            mode = "diagnostic" if diagnostics else "plain"
            target = harness.Target(f"{artifact.name}/{mode}", artifact.argv)
            targets.append(target)
            modes[target.name] = diagnostics

    order = []

    def measure(target):
        order.append(target.name)
        return run(target, cpus, tasks, jobs, diagnostics=modes[target.name])

    samples, noisy = harness.collect_samples(targets, measure, REPEATS, False, MAX_BATCHES)
    rows = {name: asdict(harness.combine(runs)) for name, runs in samples.items()}
    overhead = {}
    for artifact in artifacts:
        plain, diagnostic = (rows[f"{artifact.name}/{mode}"] for mode in ("plain", "diagnostic"))
        pairs = list(zip(plain["samples"], diagnostic["samples"]))
        overhead[artifact.name] = statistics.median(
            (b["wall_clock_ms"] - a["wall_clock_ms"]) / a["wall_clock_ms"] for a, b in pairs
        ) if plain["passed"] and diagnostic["passed"] and all(a["wall_clock_ms"] > 0 for a, _ in pairs) else None
    return {
        "tasks": tasks, "jobs": jobs, "order": order, "rows": rows,
        "unresolved_variability": noisy, "diagnostic_wall_delta_fraction": overhead,
    }


def targets_for(java, jvm, native):
    roles = ("baseline", "candidate") if len(jvm) == 2 else ("baseline-a", "baseline-b")
    return {
        "jvm": [harness.Target(f"Laret JVM {role}", [java, "-jar", str(path.resolve())])
                for role, path in zip(roles, jvm if len(jvm) == 2 else jvm * 2)],
        "native": [harness.Target(f"Laret native {role}", [str(path.resolve())])
                   for role, path in zip(roles, native if len(native) == 2 else native * 2)],
    }


def matching_settings(before, after):
    build_keys = ("build_command", "toolchain", "declared_native_build_args", "build_inputs_sha256")
    runtime_keys = ("runtime", "available_processors", "max_heap_bytes", "coroutine_core_pool_override")
    return (
        before["runtime"] is not None
        and all(before[key] == after[key] for key in runtime_keys)
        and all(before["build"].get(key) == after["build"].get(key) for key in build_keys)
    )


def is_profile_build(subject):
    flags = subject["build"].get("declared_native_build_args") or []
    return any(flag.startswith("--enable-monitoring=") and
               "jfr" in flag.partition("=")[2].split(",") for flag in flags)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpus", required=True, help="Four or more dedicated Linux CPUs, e.g. 0-3")
    parser.add_argument("--java", default="java", help="Common Java launcher for both JVM artifacts")
    parser.add_argument("--jvm", nargs="+", required=True, type=Path, metavar="JAR")
    parser.add_argument("--native", nargs="+", required=True, type=Path, metavar="BINARY")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if len(args.jvm) not in (1, 2) or len(args.jvm) != len(args.native):
        parser.error("pass one baseline artifact or baseline and candidate for both runtimes")

    harness.require_linux()
    cpus = harness.parse_cpus(args.cpus)
    if len(cpus) < 4 or cpus - os.sched_getaffinity(0):
        parser.error("select at least four CPUs available to the process")
    targets = targets_for(args.java, args.jvm, args.native)
    all_targets = [target for pair in targets.values() for target in pair]
    if not all(path.is_file() for path in args.jvm + args.native) or not all(
        target.available() for target in all_targets
    ):
        parser.error("build all supplied benchmark artifacts first")
    if args.out.exists():
        parser.error(f"will not replace evidence at {args.out}")
    if any("StartFlightRecording" in os.environ.get(var, "") for var in
           ("JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS")):
        parser.error("disable startup flight recording for timed trials")

    provenance = harness.provenance(args.cpus, all_targets)
    subjects = provenance["targets"]
    if not all(subject.get("build") for subject in subjects.values()):
        parser.error("every artifact needs a build-provenance record matching its digest")
    if any(is_profile_build(subject) for subject in subjects.values()):
        parser.error("use an ordinary native image for timing; keep flight-recorder builds separate")
    if len(args.jvm) == 2 and any(
        subjects[a.name]["sha256"] == subjects[b.name]["sha256"] for a, b in targets.values()
    ):
        parser.error("baseline and candidate must be distinct binaries; provide one of each for an A/A run")
    for runtime, (before, after) in targets.items():
        if not matching_settings(subjects[before.name], subjects[after.name]):
            parser.error(f"{runtime} build/runtime settings differ or are unavailable")

    report = {
        "provenance": provenance,
        "protocol": {"mode": "A/B" if len(args.jvm) == 2 else "A/A", "repeats": REPEATS,
                     "max_sample_batches_per_case": MAX_BATCHES, "relative_range_limit": 0.2,
                     "tasks": TASK_COUNTS, "jobs": JOB_LIMITS},
        "trials": [],
    }
    for trial in (1, 2):
        order = list(targets.items())
        cases = []
        for runtime, pair in order if trial == 1 else reversed(order):
            for tasks in TASK_COUNTS:
                for jobs in JOB_LIMITS:
                    print(f"Trial {trial}: {runtime}, tasks={tasks}, jobs={jobs}", file=sys.stderr)
                    warmup = harness.warm_up(pair, cpus)
                    case = collect_case(pair if trial == 1 else pair[::-1], cpus, tasks, jobs)
                    cases.append({"runtime": runtime, "warmup": warmup, **case})
        report["trials"].append(cases)

    unchanged = all(sha256(subject["artifact"]) == subject["sha256"] for subject in subjects.values())
    report["artifacts_unchanged"] = unchanged
    with args.out.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2, allow_nan=False)
        file.write("\n")
    return int(not unchanged or any(
        not all(sample["valid"] for sample in case["warmup"])
        or not all(row["passed"] for row in case["rows"].values())
        for trial in report["trials"] for case in trial
    ))


if __name__ == "__main__":
    sys.exit(main())
