import unittest
from pathlib import Path

import fanout_experiment
import harness


class FanoutExperimentTest(unittest.TestCase):
    def test_control_uses_the_same_binary_for_both_roles(self):
        pair = fanout_experiment.targets_for("java", [Path("bench.jar")], [Path("bench-native")])
        for before, after in pair.values():
            self.assertNotEqual(before.name, after.name)
            self.assertEqual(before.argv, after.argv)

    def test_each_condition_rotates_and_diagnostic_overhead_is_separate(self):
        targets = [harness.Target(name, [name]) for name in ("before", "after")]

        def fake(target, cpus, tasks, jobs, diagnostics):
            return harness.Measurement(
                target.name, "A-fanout", {"tasks": tasks, "jobs": jobs, "dispatch_diagnostics": diagnostics},
                wall_clock_ms=12 if diagnostics else 10, peak_rss_kb=2048, overhead_us_per_unit=10.0,
                dispatch_region_ms=1.5 if diagnostics else None, peak_active_tasks=4 if diagnostics else None,
                exit_code=0, checks={"completed": True, "sum": True},
            )

        case = fanout_experiment.collect_case(targets, {0, 1, 2, 3}, 1000, 4, run=fake)
        first = ["before/plain", "before/diagnostic", "after/plain", "after/diagnostic"]
        self.assertEqual(case["order"][:4], first)
        self.assertEqual(case["order"][4:8], first[1:] + first[:1])
        self.assertFalse(case["unresolved_variability"])
        self.assertEqual(case["rows"]["before/plain"]["sample_counts"]["valid"], fanout_experiment.REPEATS)
        self.assertEqual(case["diagnostic_wall_delta_fraction"], {"before": 0.2, "after": 0.2})

    def test_settings_validate_without_requiring_equal_binary_identity(self):
        before = {
            "runtime": {"vm": "vm"}, "available_processors": 4, "max_heap_bytes": 1000,
            "coroutine_core_pool_override": "unset",
            "build": {"toolchain": "tool", "declared_native_build_args": ["--gc=serial"]},
            "sha256": "before",
        }
        after = {**before, "sha256": "after"}
        self.assertTrue(fanout_experiment.matching_settings(before, after))
        after["build"] = {**before["build"], "declared_native_build_args": ["--gc=epsilon"]}
        self.assertFalse(fanout_experiment.matching_settings(before, after))

    def test_jfr_image_is_recognized_as_profile_only(self):
        before = {"build": {"declared_native_build_args": ["--gc=serial"]}}
        after = {"build": {"declared_native_build_args": ["--enable-monitoring=jfr,nmt"]}}
        self.assertFalse(fanout_experiment.is_profile_build(before))
        self.assertTrue(fanout_experiment.is_profile_build(after))
