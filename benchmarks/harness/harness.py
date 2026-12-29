#!/usr/bin/env python3
"""Concurrency and parallel execution benchmark harness.

Runs the four scenarios of the concurrency contract against every configured
target and writes a schema-versioned results.json. See
.github/adr/concurrency-benchmark-suite.md.

Linux only: pinning uses sched_setaffinity and timing and peak RSS come from
wait4. Numbers are not comparable across operating systems, so the harness
refuses to pretend.

Every target is started by rusage_exec, a small C helper compiled on first
use, which forks the target, reaps it with wait4 and reports its exit code,
ru_maxrss and a monotonic elapsed time. That gives exact timings rather than
ones quantised to a polling interval, and the true peak RSS of the target.

Forking from the helper rather than from Python matters: the kernel carries a
process's pre-exec memory into ru_maxrss, so a child forked from the
interpreter can never report less than the interpreter's own footprint. An
earlier version polled every 10 ms and read /proc/<pid>/status, which put a
10.5 ms floor under every wall clock and reported taskset's memory for any
target that finished before the first sample.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Callable, Optional

from build_provenance import capture, read_record, sha256, source_state

# 2: timing and RSS from wait4, settle_ms in Scenario B, target_runtime in
#    provenance. Version 1 results were quantised and are not comparable.
SCHEMA_VERSION = 2
HERE = Path(__file__).resolve().parent
BENCHMARKS = HERE.parent
REPO = BENCHMARKS.parent

# Scenario D injects its signal this long after the process reports readiness.
SIGNAL_DELAY_SECONDS = 0.2
# A target gets this long to finish shutting down before the harness gives up.
SHUTDOWN_GRACE_SECONDS = 15.0
READY_TIMEOUT_SECONDS = 60.0
REAP_TIMEOUT_SECONDS = 5.0


@dataclass
class Target:
    """One benchmark subject: a name and the argv prefix that invokes it."""

    name: str
    argv: list[str]

    def available(self) -> bool:
        first = self.argv[0]
        if first in ("java",):
            return shutil.which(first) is not None and all(
                Path(a).exists() for a in self.argv if a.endswith(".jar")
            )
        return Path(first).exists() or shutil.which(first) is not None


@dataclass
class Measurement:
    target: str
    scenario: str
    parameters: dict
    wall_clock_ms: Optional[float] = None
    overhead_us_per_unit: Optional[float] = None
    peak_rss_kb: Optional[int] = None
    dispatch_region_ms: Optional[float] = None
    peak_active_tasks: Optional[int] = None
    cancellation_latency_ms: Optional[float] = None
    observation_to_cancel_ms: Optional[float] = None
    cancel_to_cleanup_ms: Optional[float] = None

    cancellation_latency_samples_ms: list = field(default_factory=list)
    settle_ms: Optional[float] = None

    rss_anon_kb: Optional[int] = None
    rss_file_kb: Optional[int] = None
    anon_huge_pages_kb: Optional[int] = None
    exit_code: Optional[int] = None
    checks: dict = field(default_factory=dict)
    passed: bool = True
    error: Optional[str] = None
    samples: list[dict] = field(default_factory=list)
    sample_counts: dict = field(default_factory=dict)
    metric_ranges: dict = field(default_factory=dict)


def require_linux() -> None:
    if platform.system() != "Linux":
        sys.exit(
            "This harness runs on Linux only: pinning uses sched_setaffinity and peak "
            "RSS comes from wait4's rusage. Results from different operating systems "
            "are not comparable, so there is no degraded mode.\n"
            f"Detected: {platform.system()}"
        )


def parse_cpus(spec: str) -> set[int]:
    """Parse a taskset-style list such as "0-3" or "0,2,4-5"."""
    cpus: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            low, high = part.split("-", 1)
            cpus.update(range(int(low), int(high) + 1))
        elif part:
            cpus.add(int(part))
    if not cpus:
        raise ValueError(f"empty CPU list: {spec!r}")
    return cpus


def pin_to(cpus: set[int]):
    """A preexec_fn that pins the child before exec, so the measured process
    is the target from its first instruction rather than a taskset wrapper."""
    def pin() -> None:
        os.sched_setaffinity(0, cpus)
        # A timeout can arrive before the helper sets up its signal wait.
        signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGUSR1})
    return pin


HELPER_SOURCE = HERE / "rusage_exec.c"
HELPER_BINARY = HERE / ".bin" / "rusage_exec"


def helper() -> Path:
    """Compile rusage_exec on first use, or again when its source changes."""
    if HELPER_BINARY.exists() and HELPER_BINARY.stat().st_mtime >= HELPER_SOURCE.stat().st_mtime:
        return HELPER_BINARY
    compiler = shutil.which("cc") or shutil.which("gcc")
    if compiler is None:
        sys.exit("A C compiler (cc or gcc) is needed to build the rusage_exec helper.")
    HELPER_BINARY.parent.mkdir(exist_ok=True)
    subprocess.run([compiler, "-O2", "-o", str(HELPER_BINARY), str(HELPER_SOURCE)], check=True)
    return HELPER_BINARY


def read_result(path: Path) -> dict:
    """Parse the exit=..., maxrss_kb=..., elapsed_ns=... line rusage_exec writes."""
    fields = dict(pair.split("=", 1) for pair in path.read_text().split() if "=" in pair)
    result = {
        "code": int(fields["exit"]),
        "rss": int(fields["maxrss_kb"]),
        "elapsed_ms": int(fields["elapsed_ns"]) / 1_000_000.0,
        "reaped_ns": int(fields["reaped_ns"]),
    }
    if not 0 <= result["code"] <= 255 or result["rss"] < 0 or result["elapsed_ms"] < 0 or result["reaped_ns"] <= 0:
        raise ValueError("invalid helper metrics")
    return result


def kill_group(process) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def helper_result(process, result_file: Path) -> dict:
    try:
        result = read_result(result_file)
        if result["code"] != process.returncode:
            raise ValueError("helper status does not match the recorded target status")
        return result
    except (OSError, ValueError, KeyError) as exc:
        kill_group(process)
        raise ValueError(f"invalid helper result; process-tree cleanup unconfirmed: {exc}") from exc


def stop_helper(process, result_file: Path) -> None:
    # Keep the subreaper alive to collect the target and its descendants.
    process.send_signal(signal.SIGUSR1)
    try:
        process.wait(timeout=REAP_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        kill_group(process)
        process.wait(timeout=REAP_TIMEOUT_SECONDS)
        raise RuntimeError("benchmark helper did not confirm process-tree cleanup")
    try:
        helper_result(process, result_file)
    except ValueError as exc:
        raise RuntimeError("benchmark helper did not confirm process-tree cleanup") from exc


def wait_for_readiness(stream, timeout: float) -> tuple[str, threading.Thread]:
    ready = threading.Event()
    found = []

    def consume() -> None:
        try:
            for line in stream:
                if not found and line.startswith("cancel ") and line.endswith("\n"):
                    found.append(line)
                    ready.set()
                # Continue draining without retaining chatty output.
        finally:
            ready.set()

    reader = threading.Thread(target=consume, daemon=True)
    reader.start()
    reported = ready.wait(timeout)
    return (found[0] if reported and found else ""), reader


def cleanup_order(tokens: list[str]) -> Optional[list[int]]:
    if any(not token.isascii() or not token.isdecimal() for token in tokens):
        return None
    try:
        return [int(token) for token in tokens]
    except ValueError:
        return None


def read_cleanup_order(marker: Path) -> Optional[list[int]]:
    try:
        return cleanup_order(marker.read_text(encoding="utf-8").splitlines())
    except (OSError, ValueError):
        return None


def run_once(argv: list[str], cpus: set[int], timeout: float = 300.0) -> tuple[int, str, str, float, Optional[int]]:
    """Run to completion and return exit code, stdout, stderr, elapsed ms and peak RSS KiB.

    Output goes to temporary files rather than pipes, so a chatty target can
    never block on a pipe nobody is reading.
    """
    with tempfile.TemporaryDirectory() as scratch, \
            tempfile.TemporaryFile("w+") as out, tempfile.TemporaryFile("w+") as err:
        result_file = Path(scratch) / "result"
        process = subprocess.Popen(
            [str(helper()), str(result_file), *argv],
            stdout=out, stderr=err, text=True, preexec_fn=pin_to(cpus),
            start_new_session=True,
        )
        try:
            process.wait(timeout)
        except subprocess.TimeoutExpired:
            stop_helper(process, result_file)
            out.seek(0)
            err.seek(0)
            return 124, out.read(), err.read() + "\ntarget timed out", float("nan"), None
        finally:
            if process.poll() is None:
                stop_helper(process, result_file)
        out.seek(0)
        err.seek(0)
        try:
            result = helper_result(process, result_file)
        except ValueError as exc:
            return process.returncode or 1, out.read(), err.read() + f"\n{exc}", float("nan"), None
        return result["code"], out.read(), err.read(), result["elapsed_ms"], result["rss"]


def summary_fields(stdout: str, prefix: str) -> dict:
    """Parse the one `prefix key=value ...` line every target prints."""
    for line in stdout.splitlines():
        if line.startswith(prefix + " "):
            return dict(
                pair.split("=", 1) for pair in line.strip().split(" ")[1:] if "=" in pair
            )
    return {}


def scenario_fanout(target: Target, cpus: set[int], tasks: int, jobs: int = 0,
                    diagnostics: bool = False) -> Measurement:
    params = {"tasks": tasks, "jobs": jobs, "dispatch_diagnostics": diagnostics}
    argv = [*target.argv, "bench", "fanout", "--tasks", str(tasks), "--jobs", str(jobs)]
    if diagnostics:
        argv.append("--diagnostics")
    code, stdout, stderr, elapsed, rss = run_once(argv, cpus)
    fields = summary_fields(stdout, "fanout")

    expected_sum = tasks * (tasks + 1) // 2
    checks = {
        "workload": fields.get("tasks") == str(tasks) and fields.get("jobs") == str(jobs),
        "completed": fields.get("completed") == str(tasks),
        "sum": fields.get("sum") == str(expected_sum),
    }
    dispatch_ms = peak = None
    if diagnostics:
        try:
            dispatch_ms = int(fields["dispatch_ns"]) / 1_000_000
            peak = int(fields["peak_active"])
        except (KeyError, ValueError, OverflowError):
            pass
        checks["exactly_once"] = fields.get("exactly_once") == "true"
        checks["concurrency_limit"] = peak is not None and min(1, tasks) <= peak <= min(tasks, jobs or tasks)
    else:
        checks["uninstrumented"] = not {"dispatch_ns", "peak_active", "exactly_once"}.intersection(fields)
    return Measurement(
        target=target.name,
        scenario="A-fanout",
        parameters=params,
        wall_clock_ms=elapsed,
        overhead_us_per_unit=(elapsed * 1000.0 / tasks) if tasks else None,
        peak_rss_kb=rss,
        dispatch_region_ms=dispatch_ms,
        peak_active_tasks=peak,
        exit_code=code,
        checks=checks,
        passed=code == 0 and all(checks.values()),
        error=stderr.strip()[-400:] or None if code != 0 else None,
    )


def fanout_cases(task_counts: list[int], job_limits: list[int], include_diagnostics: bool):
    for tasks in task_counts:
        for jobs in (0, *(j for j in dict.fromkeys(job_limits) if 0 < j < tasks)):
            yield tasks, jobs, False
            if include_diagnostics:
                yield tasks, jobs, True


def scenario_storm(target: Target, cpus: set[int], events: int, window: int, debounce: int) -> Measurement:
    params = {"events": events, "window_ms": window, "debounce_ms": debounce}
    argv = [
        *target.argv, "bench", "storm",
        "--events", str(events), "--window", str(window), "--debounce", str(debounce),
    ]
    code, stdout, stderr, elapsed, rss = run_once(argv, cpus)
    fields = summary_fields(stdout, "storm")

    # The wall clock is mostly the storm's own designed quiet period. settle_ms,
    # from the last event emitted to the coalesced run, is the part the
    # framework controls: at least the debounce window, plus its own overhead.
    try:
        settle = float(fields["settle_ms"])
    except (KeyError, ValueError):
        settle = None
    checks = {
        "events_delivered": fields.get("events") == str(events),
        "coalesced_to_one_run": fields.get("runs") == "1",
        "settle_reported": settle is not None,
        "settled_after_debounce": settle is not None and settle >= debounce,
    }
    return Measurement(
        target=target.name,
        scenario="B-storm",
        parameters=params,
        wall_clock_ms=elapsed,
        settle_ms=settle,
        peak_rss_kb=rss,
        exit_code=code,
        checks=checks,
        passed=code == 0 and all(checks.values()),
        error=stderr.strip()[-400:] or None if code != 0 else None,
    )


def scenario_pipeline(target: Target, cpus: set[int], lines: int, pattern: str) -> Measurement:
    params = {"lines": lines, "pattern": pattern}
    argv = [*target.argv, "bench", "pipeline", "--lines", str(lines), "--pattern", pattern]
    code, stdout, stderr, elapsed, rss = run_once(argv, cpus)
    fields = summary_fields(stdout, "pipeline")

    expected_kept = sum(1 for index in range(lines) if pattern in f"line-{index}")
    checks = {
        "all_stages_completed": fields.get("stages") == "3",
        "lines_correct": fields.get("kept") == str(expected_kept),
        "streaming": fields.get("mode") == "streaming",
    }
    return Measurement(
        target=target.name,
        scenario="C-pipeline",
        parameters=params,
        wall_clock_ms=elapsed,
        overhead_us_per_unit=(elapsed * 1000.0 / lines) if lines else None,
        peak_rss_kb=rss,
        exit_code=code,
        checks=checks,
        passed=code == 0 and all(checks.values()),
        error=stderr.strip()[-400:] or None if code != 0 else None,
    )


def cancellation_phases(stderr: str, signal_number: int) -> Optional[tuple[float, float]]:
    lines = [line for line in stderr.splitlines() if line.startswith("cancel_phase ")]
    if len(lines) != 1:
        return None
    match = re.fullmatch(
        rf"cancel_phase signal={signal_number} observed_to_cancel_ns=([0-9]{{1,19}}) cancel_to_cleanup_ns=([0-9]{{1,19}})",
        lines[0],
    )
    if match is None:
        return None
    observed_ns, cleanup_ns = map(int, match.groups())
    return observed_ns / 1_000_000, cleanup_ns / 1_000_000


def scenario_cancel(target: Target, cpus: set[int], workers: int, sig: signal.Signals, marker: Path,
                    diagnostics: bool = False) -> Measurement:
    """Measure signal send through the helper's observation of target reaping."""
    expected_code = 128 + int(sig)
    params = {"workers": workers, "signal": sig.name, "expected_exit_code": expected_code}
    marker.unlink(missing_ok=True)
    argv = [
        *target.argv, "bench", "cancel",
        "--workers", str(workers), "--marker", str(marker), "--seconds", "30",
    ]
    if diagnostics:
        params["cancellation_diagnostics"] = True
        argv.append("--diagnostics")

    with tempfile.TemporaryDirectory() as scratch, tempfile.TemporaryFile("w+") as err:
        result_file = Path(scratch) / "result"
        process = subprocess.Popen(
            [str(helper()), str(result_file), *argv],
            stdout=subprocess.PIPE,
            stderr=err,
            encoding="utf-8",
            errors="replace",
            preexec_fn=pin_to(cpus),
            # SIGINT is ignored by a backgrounded child of a non-interactive
            # shell, so the target gets its own process group and the signal
            # goes there. rusage_exec ignores it; the target does not.
            start_new_session=True,
        )

        drainer = None
        try:
            ready_line, drainer = wait_for_readiness(process.stdout, READY_TIMEOUT_SECONDS)
            ready = summary_fields(ready_line, "cancel")
            if ready.get("ready") != "true" or ready.get("workers") != str(workers):
                raise ValueError("target never reported valid readiness")
            pid = int(ready["pid"])
            if pid <= 0 or pid == process.pid or os.getpgid(pid) != process.pid:
                raise ValueError("ready pid is not in the benchmark target group")
            time.sleep(SIGNAL_DELAY_SECONDS)
            memory = resident_memory_kb(ready_line)
            signalled_at = time.clock_gettime_ns(time.CLOCK_MONOTONIC)
            os.killpg(process.pid, sig)
            process.wait(timeout=SHUTDOWN_GRACE_SECONDS)
            result = helper_result(process, result_file)
            latency_ms = (result["reaped_ns"] - signalled_at) / 1_000_000
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
            return Measurement(target.name, f"D-cancel-{sig.name}", params, passed=False, error=str(exc))
        finally:
            if process.poll() is None:
                stop_helper(process, result_file)
            elif not result_file.exists():
                kill_group(process)
            if drainer is not None:
                drainer.join(REAP_TIMEOUT_SECONDS)
                if drainer.is_alive():
                    raise RuntimeError("benchmark stdout still open after process-tree cleanup")
            process.stdout.close()
        err.seek(0)
        stderr = err.read()

    order = read_cleanup_order(marker)
    checks = {
        "exit_code": result["code"] == expected_code,
        "all_cleanups_ran": order is not None and len(order) == workers,
        "reverse_registration_order": order == list(range(workers - 1, -1, -1)),
        "within_grace_period": 0 <= latency_ms <= SHUTDOWN_GRACE_SECONDS * 1000,
    }
    observed_to_cancel = cancel_to_cleanup = None
    if diagnostics:
        phases = cancellation_phases(stderr, int(sig))
        checks["cancellation_phases"] = phases is not None
        if phases is not None:
            observed_to_cancel, cancel_to_cleanup = phases
    passed = all(checks.values())
    return Measurement(
        target=target.name,
        scenario=f"D-cancel-{sig.name}",
        parameters={**params, "expected_exit_code": expected_code},
        cancellation_latency_ms=latency_ms,
        observation_to_cancel_ms=observed_to_cancel,
        cancel_to_cleanup_ms=cancel_to_cleanup,
        rss_anon_kb=memory.get("RssAnon"),
        rss_file_kb=memory.get("RssFile"),
        anon_huge_pages_kb=memory.get("AnonHugePages"),
        peak_rss_kb=result["rss"],
        exit_code=result["code"],
        checks=checks,
        passed=passed,
        error=None if passed else (stderr.strip()[-400:] or None),
    )


def resident_memory_kb(ready_line: str) -> dict:
    """RssAnon, RssFile and AnonHugePages of the pid a ready line reports.

    Keys that cannot be read are left out.
    """
    fields = dict(pair.split("=", 1) for pair in ready_line.split() if "=" in pair)
    wanted = ("RssAnon:", "RssFile:", "AnonHugePages:")
    memory: dict = {}
    try:
        pid = int(fields["pid"])
    except (KeyError, ValueError):
        return memory
    for source in (f"/proc/{pid}/status", f"/proc/{pid}/smaps_rollup"):
        try:
            lines = Path(source).read_text().splitlines()
        except OSError:
            continue
        for line in lines:
            if line.startswith(wanted):
                memory.setdefault(line.split(":", 1)[0], int(line.split()[1]))
    return memory


def transparent_hugepage_mode() -> Optional[str]:
    """The selected value of the kernel's THP mode, such as "always" or "madvise"."""
    try:
        text = Path("/sys/kernel/mm/transparent_hugepage/enabled").read_text()
    except OSError:
        return None
    start, end = text.find("["), text.find("]")
    return text[start + 1:end] if 0 <= start < end else text.strip() or None


METRICS = (
    "wall_clock_ms", "overhead_us_per_unit", "peak_rss_kb",
    "cancellation_latency_ms", "settle_ms", "rss_anon_kb", "rss_file_kb",
    "anon_huge_pages_kb", "dispatch_region_ms", "peak_active_tasks",
    "observation_to_cancel_ms", "cancel_to_cleanup_ms",
)


def sample_record(run: Measurement) -> dict:
    record = asdict(run)
    for key in ("samples", "sample_counts", "metric_ranges"):
        record.pop(key)
    required = {"peak_rss_kb", "exit_code"}
    if run.scenario.startswith("D-cancel-"):
        required.add("cancellation_latency_ms")
        boundary = "signal-send to helper wait4 observation of target exit (CLOCK_MONOTONIC)"
        if run.parameters.get("cancellation_diagnostics"):
            required.update(("observation_to_cancel_ms", "cancel_to_cleanup_ms"))
            record["phase_measurement_boundary"] = "elapsed target nanoTime intervals; not on the helper clock"
    else:
        required.add("wall_clock_ms")
        boundary = "helper monotonic fork through target wait4 completion"
    if run.scenario == "B-storm":
        required.add("settle_ms")
    units = run.parameters.get("tasks", run.parameters.get("lines", 0))
    if run.scenario in ("A-fanout", "C-pipeline") and units:
        required.add("overhead_us_per_unit")
    if run.scenario == "A-fanout" and run.parameters.get("dispatch_diagnostics"):
        required.update(("dispatch_region_ms", "peak_active_tasks"))
        record["dispatch_measurement_boundary"] = "target monotonic clock, dispatch setup through all results"
    reasons = []
    for name in (*METRICS, "exit_code"):
        value = record[name]
        if value is None:
            if name in required:
                reasons.append(f"missing {name}")
        elif isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            reasons.append(f"invalid {name}")
            # Preserve the invalid observation without writing non-standard JSON NaN/Infinity.
            record[name] = repr(value)
        elif name != "exit_code" and value < 0:
            reasons.append(f"negative {name}")
    if not run.passed or run.error or not all(run.checks.values()):
        reasons.append("run or correctness check failed")
    expected_exit = (128 + (15 if run.scenario.endswith("SIGTERM") else 2)
                     if run.scenario.startswith("D-cancel-") else 0)
    if run.exit_code is not None and run.exit_code != expected_exit:
        reasons.append(f"unexpected exit_code (expected {expected_exit})")
    record.update(valid=not reasons, invalid_reasons=reasons, measurement_boundary=boundary)
    return record


def combine(runs: list[Measurement]) -> Measurement:
    """Fold repeated runs of one scenario into a single row.

    Timings and memory are the median, which one slow run cannot drag around
    the way it drags a mean. A check passes only if it passed on every run.
    """
    if not runs:
        raise ValueError("cannot combine an empty sample set")
    first = runs[0]
    if any((r.target, r.scenario, r.parameters) !=
           (first.target, first.scenario, first.parameters) for r in runs):
        raise ValueError("cannot combine different targets or workloads")
    records = [sample_record(run) for run in runs]
    valid = [r for r in records if r["valid"]]

    def values(field_name: str):
        return [r[field_name] for r in valid if r[field_name] is not None]

    def median(field_name: str):
        items = values(field_name)
        return statistics.median(items) if items else None

    names = set().union(*(r.checks for r in runs))
    checks = {name: all(r.checks.get(name, False) for r in runs) for name in sorted(names)}
    checks["measurement_valid"] = len(valid) == len(records)
    return Measurement(
        target=first.target,
        scenario=first.scenario,
        parameters={**first.parameters, "repeats": len(runs)},
        wall_clock_ms=median("wall_clock_ms"),
        overhead_us_per_unit=median("overhead_us_per_unit"),
        peak_rss_kb=median("peak_rss_kb"),
        dispatch_region_ms=median("dispatch_region_ms"),
        peak_active_tasks=median("peak_active_tasks"),
        cancellation_latency_ms=median("cancellation_latency_ms"),
        observation_to_cancel_ms=median("observation_to_cancel_ms"),
        cancel_to_cleanup_ms=median("cancel_to_cleanup_ms"),
        cancellation_latency_samples_ms=[
            r["cancellation_latency_ms"] for r in valid if r["cancellation_latency_ms"] is not None
        ],
        settle_ms=median("settle_ms"),
        rss_anon_kb=median("rss_anon_kb"),
        rss_file_kb=median("rss_file_kb"),
        anon_huge_pages_kb=median("anon_huge_pages_kb"),
        exit_code=first.exit_code if all(r.exit_code == first.exit_code for r in runs) else None,
        checks=checks,
        passed=all(checks.values()),
        error=next((r.error for r in runs if r.error), None) or
              ("invalid samples retained; comparison is incomplete" if len(valid) != len(records) else None),
        samples=records,
        sample_counts={"attempted": len(records), "valid": len(valid), "invalid": len(records) - len(valid)},
        metric_ranges={name: {"count": len(values(name)), "min": min(values(name)), "max": max(values(name))}
                       for name in METRICS if values(name)},
    )


def target_runtime(target: Target, cpus: set[int]) -> dict:
    """What a Laret target actually runs on, as reported by the binary itself.

    A native image reports the GraalVM that built it through
    java.vendor.version, which is the only reliable way to learn it when the
    binary was built in another job.
    """
    if not target.name.startswith("Laret"):
        return {}
    try:
        code, stdout, _, _, _ = run_once([*target.argv, "bench", "runtime"], cpus, timeout=60)
    except OSError:
        return {}
    return summary_fields(stdout, "runtime") if code == 0 else {}


def target_provenance(target: Target, cpus: set[int]) -> dict:
    executable = shutil.which(target.argv[0])
    artifact = Path(target.argv[target.argv.index("-jar") + 1] if "-jar" in target.argv
                    else executable or target.argv[0])
    digest = sha256(artifact)
    runtime = target_runtime(target, cpus)
    return {
        "argv": target.argv,
        "artifact": str(artifact),
        "sha256": digest,
        "launcher_sha256": sha256(executable) if executable is not None else None,
        "build": read_record(artifact, digest),
        "runtime": runtime or None,
        "available_processors": int(runtime["processors"]) if runtime.get("processors", "").isdecimal() else None,
        "max_heap_bytes": int(runtime["max_heap_bytes"]) if runtime.get("max_heap_bytes", "").isdecimal() else None,
        "coroutine_core_pool_override": runtime.get("coroutine_core_pool_override"),
    }


def provenance(cpus: str, targets: list[Target]) -> dict:
    source = source_state(REPO)
    subjects = {t.name: target_provenance(t, parse_cpus(cpus)) for t in targets}
    runtime = {}
    for name, subject in subjects.items():
        if name.startswith("Laret"):
            fields = subject["runtime"] or {}
            runtime[name] = fields.get("vendor_version", "").replace("_", " ") or fields.get("vm")
    return {
        "laret_commit": source["revision"],
        "source_at_measurement": source,
        "date": time.strftime("%Y-%m-%d %H:%M:%S %z"),
        "host": platform.node(),
        "kernel": platform.release(),
        "cpu": capture("bash", "-c", "grep -m1 'model name' /proc/cpuinfo | cut -d: -f2-"),
        "pinned_cpus": cpus,
        "transparent_hugepage": transparent_hugepage_mode(),
        # The toolchain that built the Cobra binary, which go.mod may have
        # switched away from whatever `go` is on the PATH.
        "go": capture("go", "version", str(BENCHMARKS / "cobra" / "bench-cobra")) or capture("go", "version"),
        "rust": capture("cargo", "--version"),
        "jdk": (capture("java", "-version", merge_stderr=True) or "").partition("\n")[0] or None,
        "graalvm": runtime.get("Laret native"),
        "target_runtime": runtime,
        "targets": subjects,
    }


def default_targets() -> list[Target]:
    return [
        Target("Cobra", [str(BENCHMARKS / "cobra" / "bench-cobra")]),
        Target("clap", [str(BENCHMARKS / "clap" / "target" / "release" / "bench-clap")]),
        Target("picocli", ["java", "-jar", str(BENCHMARKS / "picocli" / "build" / "libs" / "bench-picocli.jar")]),
        # Both Laret targets are the minimal bench app, not the demo CLI, so
        # they measure the framework in the same shape as the other three.
        Target("Laret JVM", ["java", "-jar", str(REPO / "build" / "libs" / "laret-bench-fat.jar")]),
        Target("Laret native", [str(REPO / "build" / "native" / "nativeBenchCompile" / "laret-bench")]),
    ]


def balanced_repeats(requested: int, target_count: int, quick: bool) -> int:
    if requested < 1 or target_count < 1:
        raise ValueError("sample and target counts must be positive")
    if quick:
        return requested
    # Every case measures RSS, so the ten-sample memory minimum applies to all cases.
    minimum = max(10, requested)
    return ((minimum + target_count - 1) // target_count) * target_count


def warm_up(targets: list[Target], cpus: set[int]) -> list[dict]:
    records = []
    for target in targets:
        print(f"== warm-up {target.name}", file=sys.stderr)
        records.append(sample_record(scenario_fanout(target, cpus, 100)))
    return records


def noisy_samples(runs: list[Measurement], relative_range: float = 0.2) -> bool:
    combined = combine(runs)
    if not combined.passed:
        return False
    for name, observed in combined.metric_ranges.items():
        if name == "peak_active_tasks":
            continue
        middle = getattr(combined, name)
        if middle > 0 and (observed["max"] - observed["min"]) / middle > relative_range:
            return True
    return False


def collect_samples(targets: list[Target], run: Callable[[Target], Measurement],
                    repeats: int, quick: bool, max_batches: int = 3) -> tuple[dict, bool]:
    if max_batches < 1:
        raise ValueError("max_batches must be positive")
    count = balanced_repeats(repeats, len(targets), quick)
    samples = {t.name: [] for t in targets}
    for batch in range(1 if quick else max_batches):
        for repeat in range(count):
            shift = repeat % len(targets)
            for target in targets[shift:] + targets[:shift]:
                samples[target.name].append(run(target))
        if quick or any(not combine(runs).passed for runs in samples.values()):
            return samples, False
        if not any(noisy_samples(runs) for runs in samples.values()):
            return samples, False
    return samples, True


def cancellation_probe_overhead(plain: list[Measurement], observed: list[Measurement]) -> Optional[float]:
    if not plain or len(plain) != len(observed):
        return None
    pairs = []
    for before, after in zip(plain, observed):
        latency = before.cancellation_latency_ms
        if not latency or not (sample_record(before)["valid"] and sample_record(after)["valid"]):
            return None
        pairs.append((after.cancellation_latency_ms - latency) / latency)
    return statistics.median(pairs)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default="results.json", help="where to write results")
    parser.add_argument("--cpus", default="0-3", help="CPU list, e.g. 0-3 or 0,2, to pin every target to")
    parser.add_argument("--tasks", type=int, nargs="+", default=[1000, 10000], help="Scenario A task counts")
    parser.add_argument("--fanout-jobs", type=int, nargs="+", default=[4],
                        help="additional positive concurrency limits, used when smaller than the task count")
    parser.add_argument("--fanout-diagnostics", action="store_true",
                        help="add separate instrumented fan-out samples to check task execution and time dispatch")
    parser.add_argument("--cancel-diagnostics", action="store_true",
                        help="interleave instrumented Laret cancellation with ordinary signal-to-wait4 samples")
    parser.add_argument("--events", type=int, default=10000, help="Scenario B event count")
    parser.add_argument("--window", type=int, default=50, help="Scenario B storm window in ms")
    parser.add_argument("--debounce", type=int, default=150, help="Scenario B debounce in ms")
    parser.add_argument("--lines", type=int, default=100000, help="Scenario C line count")
    parser.add_argument("--pattern", default="7", help="Scenario C filter substring")
    parser.add_argument("--workers", type=int, default=500, help="Scenario D worker count")
    parser.add_argument("--only", nargs="+", help="restrict to these target names")
    parser.add_argument("--quick", action="store_true", help="reduced scales, for the correctness gate in CI")
    parser.add_argument("--no-warmup", action="store_true", help="skip the discarded warm-up run")
    parser.add_argument("--repeat", type=int, default=None,
                        help="minimum samples per scenario (default 10; rounded to complete target rotations)")
    parser.add_argument("--repeat-cancel", type=int, default=None,
                        help="runs per Scenario D signal, whose night-to-night spread is wide "
                             "(default 10, or 1 with --quick)")
    parser.add_argument("--max-sample-batches", type=int, default=3,
                        help="maximum balanced batches for noisy cases (default 3)")
    args = parser.parse_args()

    require_linux()
    cpus = parse_cpus(args.cpus)
    unavailable = cpus - os.sched_getaffinity(0)
    if unavailable:
        sys.exit(f"CPUs {sorted(unavailable)} are not available to this process; cannot pin to {args.cpus}")

    if args.repeat is None:
        args.repeat = 1 if args.quick else 10
    if args.repeat < 1:
        sys.exit("--repeat must be at least 1")
    if args.repeat_cancel is None:
        args.repeat_cancel = 1 if args.quick else 10
    if args.repeat_cancel < 1:
        sys.exit("--repeat-cancel must be at least 1")
    if args.max_sample_batches < 1:
        sys.exit("--max-sample-batches must be at least 1")
    if any(jobs <= 0 for jobs in args.fanout_jobs):
        sys.exit("--fanout-jobs requires positive limits; jobs=0 always runs separately")
    if args.no_warmup and not args.quick:
        sys.exit("--no-warmup is permitted only for correctness smoke runs (--quick)")

    if args.quick:
        args.tasks = [100]
        args.events = 1000
        args.lines = 1000
        args.workers = 20

    all_names = [t.name for t in default_targets()]
    targets = [t for t in default_targets() if not args.only or t.name in args.only]
    # Targets excluded by --only were never asked for; targets that are simply
    # not built were asked for and could not run. The rendered table must be
    # able to tell those two apart, so they are recorded separately.
    not_requested = [name for name in all_names if name not in [t.name for t in targets]]
    missing = [t.name for t in targets if not t.available()]
    targets = [t for t in targets if t.available()]
    if not targets:
        sys.exit(f"No benchmark targets are built. Missing: {', '.join(missing) or 'all'}")
    if missing:
        print(f"Skipping targets that are not built: {', '.join(missing)}", file=sys.stderr)

    marker = HERE / "cleanup-order.txt"
    measurements: list[Measurement] = []

    # Separate processes warm filesystem caches, not the measured process's JIT.
    warmups = [] if args.no_warmup else warm_up(targets, cpus)

    # Scenario-major, with the target order rotated on every repeat. Running
    # each target's whole suite in turn put the same target last every time,
    # after minutes of sustained load; on a machine that throttles, that alone
    # made the last target's pipeline more than twice as slow as when it ran on
    # its own. Rotating keeps a scenario's samples for every target close
    # together in time and spreads every target across every position. Each
    # run is still its own process, so no scenario's memory leaks into another.
    scenarios: list[tuple[str, Callable[[Target], Measurement]]] = []
    for tasks, jobs, diagnostics in fanout_cases(args.tasks, args.fanout_jobs, args.fanout_diagnostics):
        label = f"A{tasks}-jobs{jobs}" + ("-diagnostic" if diagnostics else "")
        scenarios.append((label, lambda t, n=tasks, j=jobs, d=diagnostics: scenario_fanout(t, cpus, n, j, d)))
    scenarios.append(("B", lambda t: scenario_storm(t, cpus, args.events, args.window, args.debounce)))
    scenarios.append(("C", lambda t: scenario_pipeline(t, cpus, args.lines, args.pattern)))
    probes = {f"{t.name}/cancel-diagnostics": t for t in targets
              if args.cancel_diagnostics and t.name in {"Laret JVM", "Laret native"}}
    cancel_targets = targets + [Target(name, original.argv) for name, original in probes.items()]
    for sig in (signal.SIGTERM, signal.SIGINT):
        scenarios.append((f"D-{sig.name}", lambda t, s=sig: scenario_cancel(
            probes.get(t.name, t), cpus, args.workers, s, marker, diagnostics=t.name in probes,
        )))

    for key, run in scenarios:
        print(f"== scenario {key}", file=sys.stderr)
        repeats = args.repeat_cancel if key.startswith("D-") else args.repeat
        subjects = cancel_targets if key.startswith("D-") else targets
        samples, unresolved_noise = collect_samples(subjects, run, repeats, args.quick, args.max_sample_batches)
        for target in subjects:
            combined = combine(samples[target.name])
            combined.parameters["unresolved_variability"] = unresolved_noise
            if target.name in probes:
                plain = samples[probes[target.name].name]
                combined.parameters["diagnostic_latency_delta_fraction"] = cancellation_probe_overhead(
                    plain, samples[target.name],
                )
            measurements.append(combined)

    marker.unlink(missing_ok=True)

    document = {
        "schema_version": SCHEMA_VERSION,
        "provenance": provenance(args.cpus, targets),
        "requested_targets": [t.name for t in targets],
        "not_requested_targets": not_requested,
        "skipped_targets": missing,
        "quick": args.quick,
        "repeats": args.repeat,
        "repeats_cancel": args.repeat_cancel,
        "sampling_policy": {"max_batches": args.max_sample_batches, "relative_range_limit": 0.2,
                            "warmup_processes": warmups, "quick_is_smoke_only": args.quick},
        "measurements": [asdict(m) for m in measurements],
    }
    Path(args.out).write_text(json.dumps(document, indent=2, allow_nan=False) + "\n")

    failures = [m for m in measurements if not m.passed]
    warmup_failed = any(not r["valid"] for r in warmups)
    for measurement in failures:
        failed = [name for name, ok in measurement.checks.items() if not ok] or ["run"]
        print(
            f"FAIL {measurement.target} {measurement.scenario}: {', '.join(failed)}"
            + (f" ({measurement.error})" if measurement.error else ""),
            file=sys.stderr,
        )
    print(f"{len(measurements) - len(failures)}/{len(measurements)} measurements passed", file=sys.stderr)
    if warmup_failed:
        print("FAIL: discarded warm-up failed correctness or measurement validation", file=sys.stderr)
    return 1 if failures or warmup_failed else 0


if __name__ == "__main__":
    sys.exit(main())
