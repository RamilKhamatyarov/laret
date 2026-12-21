import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path

from fixtures.fanout_reports import report
from fanout_verdict import evaluate, main, render


class FanoutVerdictTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.aa = report("A/A")
        cls.ab = report("A/B")

    def test_retention_uses_both_trials_and_both_metrics(self):
        result = evaluate(self.aa, self.ab)
        self.assertEqual(result["verdict"], "retained")
        self.assertEqual(len(result["metrics"]), 24)
        primary = next(row for row in result["metrics"] if row["primary"])
        self.assertEqual(primary["noise_band"], .02)
        self.assertEqual(primary["paired_changes"], [-.20, -.15])

    def test_primary_must_improve_in_both_trials(self):
        self.assertEqual(evaluate(self.aa, report("A/B", primary=(80, 99)))["verdict"], "rejected")

    def test_protected_rss_or_wall_regression_blocks_retention(self):
        for ab in (report("A/B", rss=1100), report("A/B", wall=110)):
            with self.subTest():
                result = evaluate(self.aa, ab)
                self.assertEqual(result["verdict"], "rejected")
                self.assertIn("protected metric", result["reason"])

    def test_zero_width_band_and_trial_reordering(self):
        ab = copy.deepcopy(self.ab)
        for trial in ab["trials"]:
            trial.reverse()
        ab["trials"].reverse()
        result = evaluate(report("A/A", control=100), ab)
        self.assertEqual(result["verdict"], "retained")
        self.assertTrue(all(row["noise_band"] == 0 for row in result["metrics"]))

    def test_unresolved_variability_is_inconclusive(self):
        ab = copy.deepcopy(self.ab)
        ab["trials"][0][0]["unresolved_variability"] = True
        result = evaluate(self.aa, ab)
        self.assertEqual(result["verdict"], "inconclusive")
        self.assertIn("inconclusive", render(result)[1])

    def test_diagnostic_time_does_not_change_metrics(self):
        ab = copy.deepcopy(self.ab)
        case = ab["trials"][0][0]
        role = "Laret JVM candidate"
        row = case["rows"][role + "/diagnostic"]
        for sample in row["samples"]:
            sample["wall_clock_ms"] = 5000
        case["diagnostic_wall_delta_fraction"][role] = 49
        result = evaluate(self.aa, ab)
        self.assertEqual(result["metrics"], evaluate(self.aa, self.ab)["metrics"])
        self.assertIn("+4900.00%", render(result)[0])

    def test_failed_probe_is_invalid_evidence(self):
        ab = copy.deepcopy(self.ab)
        ab["trials"][0][0]["rows"]["Laret JVM candidate/diagnostic"]["samples"][0]["checks"]["exactly_once"] = False
        with self.assertRaisesRegex(ValueError, "failed correctness"):
            evaluate(self.aa, ab)

    def test_invalid_cli_returns_nonzero_without_success_artifacts(self):
        failures = (
            lambda ab: ab["trials"].pop(),
            lambda ab: ab["trials"][0].pop(),
            lambda ab: ab["trials"][0][0]["rows"].pop("Laret JVM candidate/plain"),
            lambda ab: ab["provenance"]["targets"]["Laret native candidate"]["build"].update(toolchain="wrong"),
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            aa, ab, out = root / "aa.json", root / "ab.json", root / "out"
            aa.write_text(json.dumps(self.aa), encoding="utf-8")
            for fail in failures:
                data = copy.deepcopy(self.ab)
                fail(data)
                ab.write_text(json.dumps(data), encoding="utf-8")
                with contextlib.redirect_stderr(io.StringIO()) as errors:
                    self.assertEqual(main([str(aa), str(ab), "--out-dir", str(out)]), 2)
                self.assertIn("Invalid fan-out evidence", errors.getvalue())
                self.assertFalse(out.exists())

    def test_all_verdicts_render_without_a_failing_timing_gate(self):
        inconclusive = copy.deepcopy(self.ab)
        inconclusive["trials"][0][0]["unresolved_variability"] = True
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            aa, ab, out = root / "aa.json", root / "ab.json", root / "out"
            aa.write_text(json.dumps(self.aa), encoding="utf-8")
            for expected, data in (("retained", self.ab), ("rejected", report("A/B", wall=110)),
                                   ("inconclusive", inconclusive)):
                ab.write_text(json.dumps(data), encoding="utf-8")
                self.assertEqual(main([str(aa), str(ab), "--out-dir", str(out)]), 0)
                self.assertEqual(json.loads((out / "verdict.json").read_bytes())["verdict"], expected)
                self.assertIn(expected, (out / "report.md").read_text(encoding="utf-8"))
