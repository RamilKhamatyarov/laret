"""Generate compact, deterministic raw A/A and A/B reports for evaluator tests."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fanout_experiment as experiment
import fanout_verdict as verdict
import harness


def report(mode, primary=(80, 85), rss=1000, wall=100, control=102):
    subjects = {}
    trials = []
    for runtime in verdict.RUNTIMES:
        for i, name in enumerate(verdict.subject_names(mode, runtime)):
            candidate = mode == "A/B" and i == 1
            digest = ("b" if candidate else "a") * 64
            subjects[name] = {
                "sha256": digest, "launcher_sha256": "c" * 64, "runtime": {"vm": runtime},
                "available_processors": 4, "max_heap_bytes": 1000, "coroutine_core_pool_override": "unset",
                "build": {"sha256": digest, "source_at_build": {"revision": "head", "dirty": candidate},
                          "build_command": ["build"], "toolchain": "toolchain",
                          "build_inputs_sha256": {"build.gradle.kts": "d" * 64},
                          "declared_native_build_args": ["--gc=serial"] if runtime == "native" else None},
            }

    for trial in range(2):
        cases = []
        for runtime, tasks, jobs in verdict.CASES:
            names = verdict.subject_names(mode, runtime)
            targets = [harness.Target(name, [name]) for name in names]
            def measure(target, cpus, tasks, jobs, diagnostics):
                second = target.name.rsplit("/", 1)[0] == names[1]
                elapsed, peak = 100, 1000
                if second and mode == "A/A":
                    elapsed, peak = control, 1000 + (control - 100) * 10
                if second and mode == "A/B":
                    elapsed = primary[trial] if (runtime, tasks, jobs) == verdict.PRIMARY else wall
                    peak = rss
                return harness.Measurement(
                    target.name, "A-fanout", {"tasks": tasks, "jobs": jobs, "dispatch_diagnostics": diagnostics},
                    wall_clock_ms=elapsed * (1.25 if diagnostics else 1), peak_rss_kb=peak,
                    overhead_us_per_unit=1, dispatch_region_ms=1 if diagnostics else None,
                    peak_active_tasks=1 if diagnostics else None, exit_code=0,
                    checks={"completed": True, "sum": True, "workload": True,
                            **({"exactly_once": True, "concurrency_limit": True} if diagnostics else {"uninstrumented": True})},
                )
            result = experiment.collect_case(targets, {0, 1, 2, 3}, tasks, jobs, run=measure)
            cases.append({"runtime": runtime, "warmup": [{"target": name, "valid": True} for name in names], **result})
        trials.append(cases)
    return {
        "artifacts_unchanged": True, "trials": trials,
        "provenance": {"host": "synthetic", "kernel": "linux", "cpu": "cpu", "pinned_cpus": "0-3",
                       "transparent_hugepage": "madvise", "jdk": "25", "laret_commit": "head", "targets": subjects},
        "protocol": {"mode": mode, "repeats": experiment.REPEATS, "max_sample_batches_per_case": experiment.MAX_BATCHES,
                     "relative_range_limit": 0.2, "tasks": experiment.TASK_COUNTS, "jobs": experiment.JOB_LIMITS},
    }


if __name__ == "__main__":
    root = Path(sys.argv[1])
    root.mkdir(parents=True, exist_ok=True)
    for filename, mode in (("aa.json", "A/A"), ("ab.json", "A/B")):
        (root / filename).write_text(json.dumps(report(mode)), encoding="utf-8")
