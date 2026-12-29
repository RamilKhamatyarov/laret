"""Unit tests for render.py and harness.combine: python3 -m unittest discover benchmarks/harness"""

import sys
import json
import io
import os
import signal
import tempfile
import threading
import unittest
from unittest.mock import patch, Mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import harness  # noqa: E402
import render  # noqa: E402
from build_provenance import read_record, sha256, write_record  # noqa: E402


def measurement(target, scenario, **fields):
    base = {
        "target": target, "scenario": scenario, "parameters": {}, "wall_clock_ms": None, "overhead_us_per_unit": None,
        "peak_rss_kb": None, "cancellation_latency_ms": None, "settle_ms": None,
        "exit_code": None, "checks": {}, "passed": True, "error": None,
    }
    base.update(fields)
    return base


def storm(target, settle_ms):
    return measurement(target, "B-storm", parameters={"debounce_ms": 150}, settle_ms=settle_ms)


def document(measurements, **extra):
    return {"provenance": {}, "measurements": measurements, "repeats": 3, **extra}


def picocli_cell(rendered, label):
    row = next(line for line in rendered.splitlines() if line.startswith(f"| {label} "))
    return row.rstrip(" |").rsplit("|", 1)[1].strip()


class VersusTest(unittest.TestCase):

    def test_a_gap_under_the_absolute_floor_is_level(self):
        self.assertEqual(render.versus(0.16, 0.15, "wall"), "level")
        self.assertEqual(render.versus(0.15, 0.15, "wall"), "level")

    def test_a_gap_under_ten_percent_is_level(self):
        self.assertEqual(render.versus(105.0, 100.0, "wall"), "level")

    def test_a_clear_gap_is_ahead_or_behind(self):
        self.assertEqual(render.versus(0.15, 0.96, "wall"), "ahead")
        self.assertEqual(render.versus(0.31, 0.19, "wall"), "**behind**")

    def test_rss_rows_use_only_the_relative_tolerance(self):
        self.assertEqual(render.versus(40.0, 40.04, "rss"), "level")
        self.assertEqual(render.versus(33.0, 130.0, "rss"), "ahead")


class RenderTest(unittest.TestCase):

    def test_a_settle_time_within_noise_of_picocli_is_level(self):
        rendered = render.render(document([
            storm("Laret native", 150.16), storm("picocli", 150.15),
            storm("Cobra", 150.5), storm("clap", 151.4),
        ]))

        self.assertEqual(picocli_cell(rendered, "B settle above debounce"), "level")
        self.assertIn("level on 1", rendered)
        self.assertIn("meets it on 1 of 1 measured rows", rendered)

    def test_cancellation_latency_shows_the_range_of_its_runs(self):
        rendered = render.render(document([
            measurement("Laret native", "D-cancel-SIGTERM", cancellation_latency_ms=6.8,
                        cancellation_latency_samples_ms=[4.9, 6.8, 8.1], exit_code=143),
        ], repeats_cancel=9))

        self.assertIn("6.8 ms (4.9-8.1)", rendered)
        self.assertIn("median of 9 runs, with the range", rendered)

    def test_results_without_samples_still_render_the_median(self):
        rendered = render.render(document([
            measurement("Laret native", "D-cancel-SIGTERM", cancellation_latency_ms=6.8, exit_code=143),
        ]))

        self.assertIn("| 6.8 ms |", rendered)


class CombineTest(unittest.TestCase):

    def test_combine_keeps_every_latency_and_reports_the_median(self):
        runs = [
            harness.Measurement(target="t", scenario="D-cancel-SIGTERM", parameters={},
                                cancellation_latency_ms=value, peak_rss_kb=100, exit_code=143)
            for value in (8.0, 2.0, 5.0)
        ]

        combined = harness.combine(runs)

        self.assertEqual(combined.cancellation_latency_ms, 5.0)
        self.assertEqual(combined.cancellation_latency_samples_ms, [8.0, 2.0, 5.0])

    def sample(self, **changes):
        fields = dict(target="t", scenario="A-fanout", parameters={"tasks": 10},
                      wall_clock_ms=2.0, overhead_us_per_unit=200.0, peak_rss_kb=100,
                      exit_code=0, checks={"sum": True})
        fields.update(changes)
        return harness.Measurement(**fields)

    def test_retains_each_sample_and_all_metric_ranges(self):
        result = harness.combine([self.sample(), self.sample(wall_clock_ms=4.0)])
        self.assertEqual(result.sample_counts, {"attempted": 2, "valid": 2, "invalid": 0})
        self.assertEqual(result.metric_ranges["wall_clock_ms"], {"count": 2, "min": 2.0, "max": 4.0})
        self.assertEqual(result.samples[1]["wall_clock_ms"], 4.0)
        self.assertIn("wait4", result.samples[0]["measurement_boundary"])

    def test_missing_measurements_never_become_a_successful_comparison(self):
        result = harness.combine([self.sample(), self.sample(wall_clock_ms=None)])
        self.assertFalse(result.passed)
        self.assertEqual(result.sample_counts["invalid"], 1)
        self.assertIn("missing wall_clock_ms", result.samples[1]["invalid_reasons"])

    def test_nonfinite_values_are_preserved_as_explicit_invalid_observations(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                result = harness.combine([self.sample(wall_clock_ms=value)])
                self.assertFalse(result.passed)
                self.assertIsNone(result.wall_clock_ms)
                json.dumps(harness.asdict(result), allow_nan=False)
                self.assertIsInstance(result.samples[0]["wall_clock_ms"], str)

    def test_failed_runs_and_union_of_checks_remain_visible(self):
        result = harness.combine([self.sample(), self.sample(
            passed=False, exit_code=1, error="target failed", checks={"sum": True, "extra": False})])
        self.assertFalse(result.passed)
        self.assertFalse(result.checks["extra"])
        self.assertIsNone(result.exit_code)
        self.assertEqual(result.samples[1]["error"], "target failed")

    def test_optional_unavailable_memory_is_not_zero(self):
        result = harness.combine([self.sample()])
        self.assertTrue(result.passed)
        self.assertIsNone(result.rss_file_kb)
        self.assertNotIn("rss_file_kb", result.metric_ranges)

    def test_empty_or_different_workloads_are_rejected(self):
        for runs in ([], [self.sample(), self.sample(parameters={"tasks": 20})]):
            with self.assertRaises(ValueError):
                harness.combine(runs)

    def test_incomplete_comparison_reports_actual_counts_and_no_target_verdicts(self):
        combined = harness.combine([self.sample(target="Laret native"), self.sample(
            target="Laret native", peak_rss_kb=None)])
        rendered = render.render(document([harness.asdict(combined)]))
        self.assertIn("Comparison incomplete", rendered)
        self.assertIn("| 2 | 1 | 1 |", rendered)
        self.assertIn("Median", rendered)

    def test_historical_rows_are_readable_but_not_policy_compliant(self):
        rendered = render.render(document([measurement("Laret native", "A-fanout")]))
        self.assertIn("Historical/incomplete sample evidence", rendered)


class SamplingTest(unittest.TestCase):

    def run_sample(self, target, value=1.0):
        return harness.Measurement(target.name, "A-fanout", {"tasks": 1},
                                   wall_clock_ms=value, overhead_us_per_unit=value * 1000,
                                   peak_rss_kb=100, exit_code=0, checks={"sum": True})

    def test_minimum_counts_and_rotations(self):
        self.assertEqual(harness.balanced_repeats(5, 5, False), 10)
        self.assertEqual(harness.balanced_repeats(10, 3, False), 12)
        self.assertEqual(harness.balanced_repeats(1, 5, True), 1)
        with self.assertRaises(ValueError):
            harness.balanced_repeats(0, 5, False)

    def test_balanced_order_and_exact_samples(self):
        targets = [harness.Target(name, []) for name in ("a", "b", "c")]
        order = []

        def run(target):
            order.append(target.name)
            return self.run_sample(target)

        samples, noisy = harness.collect_samples(targets, run, 5, False)
        self.assertFalse(noisy)
        self.assertTrue(all(len(items) == 12 for items in samples.values()))
        for position in range(3):
            self.assertEqual([order[position::3].count(t.name) for t in targets], [4, 4, 4])

    def test_noisy_cases_stop_at_declared_cap_without_failing_correctness(self):
        target = harness.Target("a", [])
        calls = []

        def run(target):
            calls.append(1)
            return self.run_sample(target, float(1 + len(calls) % 2))

        samples, noisy = harness.collect_samples([target], run, 10, False, max_batches=2)
        self.assertTrue(noisy)
        self.assertEqual(len(samples["a"]), 20)
        self.assertTrue(harness.combine(samples["a"]).passed)

    def test_failed_samples_do_not_trigger_replacement_batches(self):
        target = harness.Target("a", [])

        def run(target):
            result = self.run_sample(target)
            result.passed = False
            return result

        samples, _ = harness.collect_samples([target], run, 10, False)
        self.assertEqual(len(samples["a"]), 10)
        self.assertFalse(harness.combine(samples["a"]).passed)

    def test_quick_runs_remain_single_sample_smoke_checks(self):
        samples, _ = harness.collect_samples([harness.Target("a", [])], self.run_sample, 1, True)
        self.assertEqual(len(samples["a"]), 1)

    def test_warmup_is_recorded_separately_from_timed_samples(self):
        target = harness.Target("a", [])
        with patch.object(harness, "scenario_fanout", return_value=self.run_sample(target)) as run:
            warmups = harness.warm_up([target], {0})
        run.assert_called_once_with(target, {0}, 100)
        samples, _ = harness.collect_samples([target], self.run_sample, 1, True)
        self.assertEqual(len(warmups), 1)
        self.assertEqual(len(samples["a"]), 1)
        self.assertTrue(warmups[0]["valid"])


class LifecycleTest(unittest.TestCase):

    def test_reader_reports_readiness_and_drains_following_output(self):
        stream = io.StringIO("startup\ncancel workers=2 pid=42 ready=true\nextra\n")
        line, reader = harness.wait_for_readiness(stream, 1)
        reader.join()
        self.assertIn("ready=true", line)
        self.assertEqual(stream.read(), "")

    def test_partial_line_or_silent_stream_cannot_block_the_caller(self):
        released = threading.Event()

        class SilentStream:
            def __iter__(self):
                released.wait()
                return iter(["partial line"])

        try:
            line, reader = harness.wait_for_readiness(SilentStream(), 0)
            self.assertEqual(line, "")
        finally:
            released.set()
        reader.join()

    def test_early_eof_is_not_readiness(self):
        line, reader = harness.wait_for_readiness(io.StringIO("startup\n"), 1)
        reader.join()
        self.assertEqual(line, "")

    def test_cleanup_marker_rejects_every_malformed_token(self):
        self.assertEqual(harness.cleanup_order(["2", "1", "0"]), [2, 1, 0])
        for token in ("oops", "-1", "1.0", "\u0661"):
            self.assertIsNone(harness.cleanup_order(["1", "0", token]))

    def test_cleanup_marker_requires_readable_one_index_per_line(self):
        with tempfile.TemporaryDirectory() as scratch:
            marker = Path(scratch) / "marker"
            self.assertIsNone(harness.read_cleanup_order(marker))
            for content in (b"\xff", b"2 1 0\n", b"2\n1\n\n0\n"):
                marker.write_bytes(content)
                self.assertIsNone(harness.read_cleanup_order(marker))
            marker.write_bytes(b"2\n1\n0\n")
            self.assertEqual(harness.read_cleanup_order(marker), [2, 1, 0])

    def test_corrupt_helper_results_fail_and_trigger_fallback(self):
        with tempfile.TemporaryDirectory() as scratch:
            result = Path(scratch) / "result"
            process = Mock(returncode=0)
            for record in ("", "exit=0 maxrss_kb=broken elapsed_ns=20 reaped_ns=40",
                           "exit=1 maxrss_kb=100 elapsed_ns=20 reaped_ns=40"):
                result.write_text(record)
                with patch.object(harness, "kill_group") as kill:
                    with self.assertRaisesRegex(ValueError, "cleanup unconfirmed"):
                        harness.helper_result(process, result)
                    kill.assert_called_once_with(process)

    def test_group_cleanup_handles_already_exited_process(self):
        process = Mock(pid=123)
        with patch.object(harness.os, "killpg", create=True, side_effect=ProcessLookupError) as kill, \
                patch.object(harness.signal, "SIGKILL", 9, create=True):
            harness.kill_group(process)
        kill.assert_called_once_with(123, 9)


class ProvenanceTest(unittest.TestCase):
    def test_build_record_is_tied_to_the_exact_artifact_bytes(self):
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch) / "target.jar"
            path.write_bytes(b"initial")
            flags = path.with_suffix(".txt")
            flags.write_text("--gc=serial\n-R:MaxNewSize=8m\n", encoding="utf-8")
            with patch.dict(os.environ, {"BENCH_NATIVE_BUILD_ARGS": str(flags)}):
                write_record(path, Path(scratch), sys.executable, ["./gradlew", "nativeBenchCompile"])
            record = read_record(path, sha256(path))
            self.assertEqual(record["build_command"], ["./gradlew", "nativeBenchCompile"])
            self.assertEqual(record["declared_native_build_args"], ["--gc=serial", "-R:MaxNewSize=8m"])
            self.assertIn("Python", record["toolchain"])
            path.write_bytes(b"changed")
            self.assertIsNone(read_record(path, sha256(path)))

    def test_runtime_probe_fields_and_jar_hash_are_distinct_from_launcher(self):
        with tempfile.TemporaryDirectory() as scratch:
            jar = Path(scratch) / "target.jar"
            java = Path(scratch) / "java"
            jar.write_bytes(b"jar")
            java.write_bytes(b"launcher")
            target = harness.Target("Laret JVM", ["java", "-jar", str(jar)])
            with patch.object(harness.shutil, "which", return_value=str(java)), \
                    patch.object(harness, "run_once", return_value=(
                        0, "runtime vm=VM processors=4 max_heap_bytes=1024", "", 0, 0,
                    )) as run:
                details = harness.target_provenance(target, {2, 3, 4, 5})
            run.assert_called_once_with([*target.argv, "bench", "runtime"], {2, 3, 4, 5}, timeout=60)
            self.assertEqual(details["available_processors"], 4)
            self.assertEqual(details["max_heap_bytes"], 1024)
            self.assertEqual(details["sha256"], sha256(jar))
            self.assertEqual(details["launcher_sha256"], sha256(java))
            self.assertIsNone(details["build"])

    def test_report_distinguishes_boundaries_and_displays_missing_build_facts(self):
        report = render.render(document([], provenance={
            "targets": {"Laret native": {"sha256": "abc", "available_processors": 4}},
            "source_at_measurement": {"dirty": False},
        }))
        self.assertIn("abc | unknown | unknown", report)
        self.assertIn("| Measurement checkout dirty | False |", report)
        self.assertIn("not the measured JVM's JIT", report)
        self.assertIn("`wait4` `ru_maxrss`", report)
        self.assertIn("not evidence of statistical equivalence", report)
        self.assertNotIn("VmHWM", report)


class FanoutDiagnosticsTest(unittest.TestCase):
    def test_schedule_includes_bounded_and_unbounded_workloads(self):
        self.assertEqual(list(harness.fanout_cases([1000], [1, 4, 4, 1000], True)),
                         [(1000, jobs, diagnostics) for jobs in (0, 1, 4) for diagnostics in (False, True)])
        self.assertEqual(list(harness.fanout_cases([1], [4], False)), [(1, 0, False)])

    def test_diagnostics_keep_dispatch_distinct_from_wall_time(self):
        target = harness.Target("fixture", ["fixture"])
        stdout = "fanout tasks=100 jobs=4 completed=100 sum=5050 dispatch_ns=2000000 peak_active=3 exactly_once=true"
        with patch.object(harness, "run_once", return_value=(0, stdout, "", 12.0, 2048)) as run:
            row = harness.scenario_fanout(target, {0, 1}, 100, 4, True)
        run.assert_called_once_with(["fixture", "bench", "fanout", "--tasks", "100", "--jobs", "4", "--diagnostics"],
                                    {0, 1})
        combined = harness.combine([row])
        self.assertTrue(combined.passed)
        self.assertEqual(combined.wall_clock_ms, 12.0)
        self.assertEqual(combined.dispatch_region_ms, 2.0)
        self.assertEqual(combined.metric_ranges["peak_active_tasks"]["max"], 3)
        self.assertIn("dispatch setup", combined.samples[0]["dispatch_measurement_boundary"])

    def test_diagnostics_reject_bad_execution_even_when_sum_matches(self):
        target = harness.Target("fixture", ["fixture"])
        prefix = "fanout tasks=100 jobs=4 completed=100 sum=5050"
        for extra in ("", " dispatch_ns=10 peak_active=5 exactly_once=true",
                      " dispatch_ns=10 peak_active=4 exactly_once=false",
                      " dispatch_ns=-2 peak_active=4 exactly_once=true",
                      " dispatch_ns=invalid peak_active=4 exactly_once=true"):
            with self.subTest(extra=extra), patch.object(harness, "run_once",
                                                        return_value=(0, prefix + extra, "", 2.0, 2048)):
                self.assertFalse(harness.sample_record(harness.scenario_fanout(target, {0}, 100, 4, True))["valid"])

    def test_renderer_keeps_instrumented_and_bounded_rows_out_of_headline_ratios(self):
        rows = [
            measurement("Laret native", "A-fanout", parameters={"tasks": 1000}, wall_clock_ms=5, peak_rss_kb=2048),
            measurement("Laret native", "A-fanout", parameters={"tasks": 1000, "dispatch_diagnostics": True},
                        wall_clock_ms=60, peak_rss_kb=9096, dispatch_region_ms=20, peak_active_tasks=10,
                        checks={"exactly_once": True, "concurrency_limit": True}),
            measurement("Laret native", "A-fanout", parameters={"tasks": 1000, "jobs": 4},
                        wall_clock_ms=15, peak_rss_kb=8192),
        ]
        report = render.render(document(rows))
        self.assertIn("### N = 1,000 (diagnostic)", report)
        self.assertIn("### N = 1,000, jobs = 4", report)
        self.assertIn("20.000 ms | 10 | pass | pass", report)
        metrics = {name: value("Laret native") for name, _, value in render.target_metrics(rows)}
        self.assertEqual(metrics["A fan-out N=1,000 wall"], 5)
        self.assertEqual(metrics["A peak RSS"], 2)


class CancellationDiagnosticsTest(unittest.TestCase):
    def test_complete_phase_record_is_required(self):
        record = "cancel_phase signal=15 observed_to_cancel_ns=1200 cancel_to_cleanup_ns=5000000"
        self.assertEqual(harness.cancellation_phases(f"warning\n{record}\n", 15), (0.0012, 5.0))
        for invalid in ("", f"{record}\n{record}", record.replace("signal=15", "signal=2"),
                        record.replace("=1200", "=-1200"), record + " cancel_to_cleanup_ns=1",
                        record.replace("=5000000", "=NaN")):
            with self.subTest(invalid=invalid):
                self.assertIsNone(harness.cancellation_phases(invalid, 15))

    def test_matched_overhead_keeps_phases_off_helper_clock(self):
        def case(latency, **phases):
            return harness.Measurement(
                "Laret native", "D-cancel-SIGTERM", {"cancellation_diagnostics": bool(phases)},
                cancellation_latency_ms=latency, peak_rss_kb=2048, exit_code=143, passed=True, **phases,
            )

        plain = [case(4), case(5), case(8)]
        observed = [case(t, observation_to_cancel_ms=0.1, cancel_to_cleanup_ms=3) for t in (5, 6, 8)]
        self.assertAlmostEqual(harness.cancellation_probe_overhead(plain, observed), 0.2)
        self.assertIsNone(harness.cancellation_probe_overhead(plain, observed[1:]))
        combined = harness.combine(observed)
        self.assertEqual(combined.cancel_to_cleanup_ms, 3)
        self.assertIn("wait4", combined.samples[0]["measurement_boundary"])
        self.assertIn("not on the helper clock", combined.samples[0]["phase_measurement_boundary"])
        observed[0].cancel_to_cleanup_ms = None
        self.assertFalse(harness.sample_record(observed[0])["valid"])
        self.assertIsNone(harness.cancellation_probe_overhead(plain, observed))

    def test_renderer_never_uses_diagnostic_rows_for_headlines(self):
        plain = measurement("Laret native", "D-cancel-SIGTERM", cancellation_latency_ms=4, peak_rss_kb=2048)
        diagnostic = measurement(
            "Laret native", "D-cancel-SIGTERM", cancellation_latency_ms=6, peak_rss_kb=3072,
            observation_to_cancel_ms=0.012, cancel_to_cleanup_ms=2, parameters={
                "signal": "SIGTERM", "cancellation_diagnostics": True,
                "diagnostic_latency_delta_fraction": 0.5, "unresolved_variability": True,
            },
        )
        rows = [diagnostic, plain]
        report = render.render(document(rows))
        self.assertIn("Laret native | 4.0 ms", report)
        self.assertIn("Laret native | SIGTERM | 0.012 ms | 2.000 ms | 6.0 ms | +50.0% | unresolved", report)
        metrics = {name: value("Laret native") for name, _, value in render.target_metrics(rows)}
        self.assertEqual(metrics["D SIGTERM latency"], 4)
        self.assertEqual(metrics["D peak RSS"], 2)


@unittest.skipUnless(sys.platform == "linux", "the wait4 subreaper requires Linux")
class ProcessTreeTest(unittest.TestCase):
    def setUp(self):
        self.cpus = os.sched_getaffinity(0)
        harness.helper()
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.pidfile = self.root / "descendant"
        self.marker = self.root / "marker"

    def fixture(self, tail):
        return [
            sys.executable, "-c",
            "import os, pathlib, signal, subprocess, sys, time\n"
            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(20)'],"
            " start_new_session=True)\n"
            f"pathlib.Path({str(self.pidfile)!r}).write_text(str(child.pid))\n"
            + tail,
        ]

    def assertReaped(self):
        pid = int(self.pidfile.read_text())
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)

    def test_completion_timeout_reaps_detached_descendants(self):
        argv = self.fixture("time.sleep(20)\n")
        code, _, diagnostic, _, rss = harness.run_once(argv, self.cpus, timeout=1)
        self.assertEqual(code, 124)
        self.assertIn("timed out", diagnostic)
        self.assertIsNone(rss)
        self.assertReaped()

    def test_silent_and_partial_readiness_reap_detached_descendants(self):
        for prefix in ("", "print('cancel workers=1', end='', flush=True)\n"):
            with self.subTest(prefix=prefix), patch.object(harness, "READY_TIMEOUT_SECONDS", 1):
                self.pidfile.unlink(missing_ok=True)
                target = harness.Target("fixture", self.fixture(prefix + "time.sleep(20)\n"))
                report = harness.scenario_cancel(target, self.cpus, 1, signal.SIGTERM, self.marker)
                self.assertFalse(report.passed)
                self.assertIn("never reported valid readiness", report.error)
                self.assertReaped()

    def test_shutdown_timeout_reaps_detached_descendants(self):
        argv = self.fixture(
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            "print(f'cancel workers=1 pid={os.getpid()} ready=true', flush=True)\n"
            "time.sleep(20)\n",
        )
        with patch.object(harness, "SHUTDOWN_GRACE_SECONDS", 1):
            report = harness.scenario_cancel(harness.Target("fixture", argv), self.cpus, 1, signal.SIGTERM, self.marker)
        self.assertFalse(report.passed)
        self.assertIn("timed out", report.error)
        self.assertReaped()

    def test_target_exec_failure_is_not_a_successful_measurement(self):
        code, _, diagnostic, _, _ = harness.run_once([str(self.root / "missing")], self.cpus)
        self.assertEqual(code, 127)
        self.assertIn("execvp", diagnostic)

    def test_expected_signal_status_does_not_hide_a_corrupt_marker(self):
        argv = self.fixture(
            f"pathlib.Path({str(self.marker)!r}).write_bytes(b'0\\n\\xff')\n"
            "print(f'cancel workers=1 pid={os.getpid()} ready=true', flush=True)\n"
            "time.sleep(20)\n",
        )
        report = harness.scenario_cancel(harness.Target("fixture", argv), self.cpus, 1, signal.SIGTERM, self.marker)
        self.assertTrue(report.checks["exit_code"])
        self.assertFalse(report.checks["all_cleanups_ran"])
        self.assertFalse(report.passed)
        self.assertReaped()


if __name__ == "__main__":
    unittest.main()
