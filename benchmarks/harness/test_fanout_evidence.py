import json
import tempfile
import unittest
from pathlib import Path

from build_provenance import sha256
from fanout_evidence import event_availability, required_paths, verify


class FanoutEvidenceTest(unittest.TestCase):
    def test_complete_inventory_and_every_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in required_paths():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
            (root / "verdict.json").write_text(json.dumps({
                "verdict": "inconclusive", "reason": "noisy", "metrics": [{}], "diagnostics": [{}],
            }), encoding="utf-8")
            (root / "applied.patch.sha256").write_text(f"{sha256(root / 'applied.patch')}  applied.patch\n")
            verify(root)
            for name in required_paths():
                with self.subTest(name=name):
                    path = root / name
                    content = path.read_bytes()
                    path.unlink()
                    with self.assertRaisesRegex(ValueError, "missing or empty evidence") as error:
                        verify(root)
                    self.assertIn(name, str(error.exception))
                    path.write_bytes(content)
            (root / "applied.patch").write_bytes(b"wrong patch")
            with self.assertRaisesRegex(ValueError, "patch digest"):
                verify(root)

    def test_absent_events_are_explicitly_insufficient(self):
        result = event_availability({"recording": {"events": [{"type": "jdk.ExecutionSample"}]}})
        self.assertEqual(result["counts"]["jdk.ExecutionSample"], 1)
        self.assertIn("jdk.ThreadPark: no events recorded; cost is unknown", result["insufficient_evidence"])
        self.assertEqual(len(result["insufficient_evidence"]), 2)

    def test_workflow_publishes_separate_evidence_even_on_failure(self):
        workflows = Path(__file__).resolve().parents[2] / ".github/workflows"
        suite, job = (workflows / "nightly.yml").read_text(encoding="utf-8").split("\n  fanout-experiment:")
        self.assertIn("  schedule:", suite)
        self.assertIn("  workflow_dispatch:", suite)
        self.assertNotIn("  pull_request:", suite)
        self.assertIn("harness.py --out results.json --cpus 0-3 --fanout-diagnostics", suite)
        self.assertIn("name: concurrency-benchmarks", suite)
        for expected in (
            "runs-on: ubuntu-latest", "timeout-minutes: 120", "run: bash benchmarks/harness/run-fanout-experiment.sh",
            "name: Upload experiment evidence\n        if: always()", "name: fanout-experiment-evidence",
            "path: build/fanout-experiment/evidence", "retention-days: 30", "if-no-files-found: error",
        ):
            self.assertIn(expected, job)
        self.assertNotIn("fanout-experiment", (workflows / "ci.yml").read_text(encoding="utf-8"))
