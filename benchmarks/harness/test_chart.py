import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from render import render_fanout_chart


SOURCE = Path(__file__).resolve().parents[1] / "results/2026-11-22/results.json"


class FanoutChartTest(unittest.TestCase):
    def setUp(self):
        self.document = json.loads(SOURCE.read_bytes())
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.svg = Path(tmp.name) / "fanout.svg"

    def test_artifact_identity(self):
        self.assertEqual(hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                         "b7fa00b9b1b7cb6c9b3c570326ced2382cf8cc045ffae4721b60eeffa4605c60")
        self.assertEqual(self.document["provenance"]["laret_commit"], "bf3ce3bc9783595c4e8a306a48b579e93ae41120")

    def test_chart_and_equivalent_table_use_the_same_unrounded_medians(self):
        values = {m["target"]: m["wall_clock_ms"] for m in self.document["measurements"]
                  if m["scenario"] == "A-fanout" and m["parameters"]["tasks"] == 10_000}
        figure = render_fanout_chart(self.document, self.svg)
        root = ET.parse(self.svg).getroot()
        labels = [label.text for label in root.findall("{*}text")]
        self.assertIn("Median whole-process wall time (ms)", labels)
        bars = [bar for bar in root.findall("{*}rect") if bar.get("x")]
        self.assertEqual(len(bars), len(values))
        scale = None
        for bar in bars:
            row = [t.text for t in root.findall("{*}text") if float(t.get("y")) == float(bar.get("y")) + 15]
            name, number = row
            value = values[name]
            self.assertEqual(float(number), value)
            self.assertIn(f"| {name} | {value} |", figure)
            self.assertEqual(bar.get("x"), bars[0].get("x"))
            ratio = float(bar.get("width")) / value
            if scale is not None:
                self.assertAlmostEqual(ratio, scale)
            scale = ratio
        initial = self.svg.read_bytes()
        self.document["measurements"].reverse()
        self.assertEqual(render_fanout_chart(self.document, self.svg), figure)
        self.assertEqual(self.svg.read_bytes(), initial)

    def test_invalid_or_duplicate_measurement_does_not_produce_chart(self):
        m = next(m for m in self.document["measurements"] if m["parameters"].get("tasks") == 10_000)
        m["passed"] = False
        with self.assertRaisesRegex(ValueError, "passing"):
            render_fanout_chart(self.document, self.svg)
        m["passed"] = True
        self.document["measurements"].append(m)
        with self.assertRaisesRegex(ValueError, "one passing"):
            render_fanout_chart(self.document, self.svg)
        self.assertFalse(self.svg.exists())
