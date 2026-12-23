import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BASH = os.environ.get("LARET_TEST_BASH") or (shutil.which("bash") if sys.platform == "linux" else None)
SCRIPT = Path(__file__).with_name("run-fanout-experiment.sh")


@unittest.skipUnless(BASH, "requires Linux Bash or LARET_TEST_BASH for command simulation")
class ExperimentDriverTest(unittest.TestCase):
    def run_driver(self, *, failure="", verdict="inconclusive"):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)

        def script(path, body):
            file = root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("#!/usr/bin/env bash\nset -eu\n" + body.strip() + "\n", encoding="utf-8", newline="\n")
            file.chmod(0o755)
            return file

        script("fake-bin/uname", "echo Linux")
        for tool in ("cc", "java"):
            script(f"fake-bin/{tool}", "exit 0")
        script("graal/bin/native-image", "exit 0")
        script("fake-bin/git", r"""
echo "git $*" >> trace
if [[ "$1" == status ]]; then
    [[ ! -f .patched || -f .restored ]] || echo ' M dispatcher'
elif [[ " $* " == *' --check '* ]]; then
    [[ "$FAILURE" != check-patch ]] || exit 17
elif [[ " $* " == *' --reverse '* ]]; then
    [[ "$FAILURE" != restore-patch ]] || exit 19
    touch .restored
else
    [[ "$FAILURE" != apply-patch ]] || exit 18
    touch .patched
fi
""")
        script("gradlew", r"""
echo "gradle $*" >> trace
if [[ "$FAILURE" == baseline-build && ! -f .patched ]]; then exit 13; fi
if [[ "$FAILURE" == candidate-build && -f .patched && ! -f .restored ]]; then exit 23; fi
mkdir -p build/libs build/native/nativeBenchCompile build/reports/benchmarks
echo jar > build/libs/laret-bench-fat.jar
echo native > build/native/nativeBenchCompile/laret-bench
file=build/reports/benchmarks/native-build-args.txt
echo '--gc=serial' > "$file"
if [[ " $* " == *' -PbenchJfr=true '* ]]; then
    [[ -f .restored ]] || exit 1
    echo '--enable-monitoring=jfr' >> "$file"
fi
""")
        script("fake-bin/python3", r"""
echo "python $*" >> trace
case "$1" in
    */build_provenance.py) echo '{}' > "$2.build-provenance.json" ;;
    */fanout_experiment.py) echo '{}' > "${@: -1}" ;;
    */fanout_verdict.py)
        dest="${@: -1}"
        printf '{"verdict":"%s"}\n' "$VERDICT" > "$dest/verdict.json"
        echo "$VERDICT" > "$dest/report.md"
        echo "$VERDICT" > "$dest/summary.md"
        ;;
    */fanout_evidence.py) echo evidence ;;
    *) exit 88 ;;
esac
""")
        script("fake-bin/taskset", r"""
echo "taskset $*" >> trace
for arg in "$@"; do
    if [[ "$arg" == -XX:StartFlightRecording=* ]]; then
        path=${arg#*filename=}
        echo recording > "${path%%,*}"
    fi
done
echo 'fanout tasks=1000 jobs=0 completed=1000 sum=500500 dispatch_ns=10 peak_active=1 exactly_once=true'
""")
        script("graal/bin/jfr", "echo '{\"recording\":{\"events\":[]}}'")
        patch = root / "openspec/changes/improve-native-benchmark-performance/experiments/bounded-result-storage.patch"
        patch.parent.mkdir(parents=True)
        patch.write_text("test patch\n", encoding="utf-8")
        driver = root / "benchmarks/harness" / SCRIPT.name
        driver.parent.mkdir(parents=True)
        shutil.copyfile(SCRIPT, driver)

        env = dict(os.environ, FAILURE=failure, VERDICT=verdict)
        launch = 'export PATH="$PWD/fake-bin:/usr/bin:$PATH" GRAALVM_HOME="$PWD/graal"; exec bash "$1"'
        finished = subprocess.run([BASH, "-c", launch, "driver-fixture", driver.relative_to(root).as_posix()],
                                  cwd=root, env=env,
                                  text=True, capture_output=True, timeout=60)
        return root, root / "build/fanout-experiment/evidence", finished

    def test_control_candidate_and_profiles_run_in_order(self):
        for verdict in ("rejected", "inconclusive"):
            with self.subTest(verdict=verdict):
                root, evidence, finished = self.run_driver(verdict=verdict)
                self.assertEqual(finished.returncode, 0, finished.stdout + finished.stderr)
                trace = (root / "trace").read_text()
                self.assertLess(trace.index("aa.json"), trace.index("git apply --unidiff-zero --check"))
                self.assertLess(trace.index("ab.json"), trace.index("git apply --reverse"))
                self.assertLess(trace.index("git apply --reverse"), trace.index("-PbenchJfr=true"))
                self.assertEqual(trace.count("fanout_experiment.py --cpus 0-3"), 2)
                self.assertIn("--jvm build/fanout-experiment/baseline/laret-bench-fat.jar "
                              "build/fanout-experiment/candidate/laret-bench-fat.jar", trace)
                self.assertEqual(len(list((evidence / "jfr").glob("*.jfr"))), 12)
                self.assertEqual(len(list((evidence / "jfr").glob("*.summary.txt"))), 12)
                self.assertTrue((evidence / "logs/build-baseline.log").stat().st_size)
                self.assertTrue((evidence / "provenance/candidate/laret-bench.build-provenance.json").is_file())
                self.assertTrue((root / ".restored").exists())

    def test_failed_build_and_patch_fail_before_timing_candidate(self):
        for failure, status in (("baseline-build", 13), ("check-patch", 17), ("apply-patch", 18), ("candidate-build", 23)):
            with self.subTest(failure=failure):
                root, evidence, finished = self.run_driver(failure=failure)
                self.assertEqual(finished.returncode, status, finished.stdout + finished.stderr)
                self.assertFalse((evidence / "ab.json").exists())
                self.assertIn("failed at", (evidence / "failure.txt").read_text())
                self.assertEqual((root / ".restored").exists(), failure == "candidate-build")
