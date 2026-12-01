"""Unit tests for render.py and harness.combine: python3 -m unittest discover benchmarks/harness"""

import sys
import json
import io
import threading
import unittest
from unittest.mock import patch, Mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import harness  # noqa: E402
import render  # noqa: E402


def measurement(target, scenario, **fields):
    base = {
        "target": target, "scenario": scenario, "parameters": {}, "wall_clock_ms": None,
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

    def test_group_cleanup_handles_already_exited_process(self):
        process = Mock(pid=123)
        with patch.object(harness.os, "killpg", create=True, side_effect=ProcessLookupError) as kill, \
                patch.object(harness.signal, "SIGKILL", 9, create=True):
            harness.kill_group(process)
        kill.assert_called_once_with(123, 9)


if __name__ == "__main__":
    unittest.main()
