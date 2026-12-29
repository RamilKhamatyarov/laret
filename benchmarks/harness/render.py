#!/usr/bin/env python3
"""Render a harness results.json into docs/benchmarks.md.

Writes only what was measured. A cell with no data says "not measured" rather
than being left blank or guessed at, and the provenance block always names the
machine and commit the numbers came from.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Callable, Optional
from xml.etree import ElementTree as ET

TARGET_ORDER = ["Cobra", "clap", "picocli", "Laret JVM", "Laret native"]
# The Targets table labels a target by language; results.json names it by target.
TARGET_NAMES = {
    "Cobra (Go)": "Cobra",
    "clap (Rust)": "clap",
    "picocli (Java)": "picocli",
    "Laret JVM": "Laret JVM",
    "Laret native": "Laret native",
}
NOT_MEASURED = "not measured"

BUILDS = [
    ("Cobra (Go)", '`go build -trimpath -ldflags="-s -w"`'),
    ("clap (Rust)", "`cargo build --release`"),
    ("picocli (Java)", "`java -jar`"),
    ("Laret JVM", "`java -jar` (shadow jar)"),
    ("Laret native", "GraalVM Native Image"),
]


def ms(value: Optional[float], precision: int = 1) -> str:
    return f"{value:.{precision}f} ms" if value is not None else NOT_MEASURED


def us(value: Optional[float]) -> str:
    return f"{value:.2f} µs" if value is not None else NOT_MEASURED


def mib(value: Optional[int]) -> str:
    return f"{value / 1024:.1f} MiB" if value is not None else NOT_MEASURED


def latency(measurement: dict) -> str:
    median = ms(measurement.get("cancellation_latency_ms"))
    samples = measurement.get("cancellation_latency_samples_ms") or []
    if len(samples) < 2:
        return median
    return f"{median} ({min(samples):.1f}-{max(samples):.1f})"


def resident(measurement: dict) -> str:
    parts = [measurement.get(k) for k in ("rss_anon_kb", "rss_file_kb", "anon_huge_pages_kb")]
    if all(p is None for p in parts):
        return NOT_MEASURED
    return " / ".join(mib(p) for p in parts)


def verdict(measurement: dict, check: str) -> str:
    if check not in measurement.get("checks", {}):
        return NOT_MEASURED
    return "pass" if measurement["checks"][check] else "**fail**"


def index(measurements: list[dict]) -> dict:
    return {(m["target"], m["scenario"], json.dumps(m["parameters"], sort_keys=True)): m for m in measurements}


def find(measurements: list[dict], target: str, scenario: str, **params) -> Optional[dict]:
    for m in measurements:
        if m["target"] != target or m["scenario"] != scenario:
            continue
        if all(m["parameters"].get(key) == value for key, value in params.items()):
            return m
    return None


def table(header: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * len(header)) + "|"]
    out += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(out)


def display(value) -> str:
    if value is None or value == "":
        return "unknown"
    if isinstance(value, dict):
        value = json.dumps(value, sort_keys=True)
    return " ".join(str(value).splitlines()).replace("|", "\\|")


def targets_present(measurements: list[dict]) -> list[str]:
    seen = {m["target"] for m in measurements}
    ordered = [t for t in TARGET_ORDER if t in seen]
    return ordered + sorted(seen - set(ordered))


WALL_TARGET = 2.0
RSS_TARGET = 5.0
# Presentation tolerances only; these do not estimate benchmark variance.
TIE_ABSOLUTE_MS = 0.05
TIE_RELATIVE = 0.10


def versus(laret: float, other: float, kind: str) -> str:
    tolerance = max(TIE_RELATIVE * max(laret, other), TIE_ABSOLUTE_MS if kind == "wall" else 0.0)
    if abs(laret - other) < tolerance:
        return "level"
    return "ahead" if laret < other else "**behind**"


def fanout_case(measurement: dict) -> tuple:
    params = measurement["parameters"]
    return params.get("tasks"), params.get("jobs", 0), bool(params.get("dispatch_diagnostics"))


def headline_case(measurement: dict) -> bool:
    if measurement["parameters"].get("cancellation_diagnostics"):
        return False
    return measurement["scenario"] != "A-fanout" or fanout_case(measurement)[1:] == (0, False)


def target_metrics(measurements: list[dict]) -> list[tuple[str, str, Callable[[str], Optional[float]]]]:
    """(label, kind, value-of-measurement-set) for every metric the ADR targets."""
    measurements = [m for m in measurements if headline_case(m)]
    rows = []
    for tasks in sorted({m["parameters"].get("tasks") for m in measurements if m["scenario"] == "A-fanout"} - {None}):
        rows.append((f"A fan-out N={tasks:,} wall", "wall",
                     lambda target, n=tasks: (find(measurements, target, "A-fanout", tasks=n) or {}).get("wall_clock_ms")))

    def settle_excess(target: str) -> Optional[float]:
        m = find(measurements, target, "B-storm")
        if not m or m.get("settle_ms") is None:
            return None
        return max(m["settle_ms"] - m["parameters"]["debounce_ms"], 0.0)

    rows.append(("B settle above debounce", "wall", settle_excess))
    rows.append(("C pipeline wall", "wall",
                 lambda target: (find(measurements, target, "C-pipeline") or {}).get("wall_clock_ms")))
    for signal_name in ("SIGTERM", "SIGINT"):
        rows.append((f"D {signal_name} latency", "wall",
                     lambda target, s=signal_name: (find(measurements, target, f"D-cancel-{s}") or {}).get("cancellation_latency_ms")))
    for scenario, label in (("A-fanout", "A"), ("B-storm", "B"), ("C-pipeline", "C"), ("D-cancel-SIGTERM", "D")):
        def rss(target: str, sc=scenario) -> Optional[float]:
            values = [m["peak_rss_kb"] for m in measurements
                      if m["target"] == target and m["scenario"] == sc and m.get("peak_rss_kb")]
            return max(values) / 1024 if values else None
        rows.append((f"{label} peak RSS", "rss", rss))
    return rows


def render_targets(document: dict) -> list[str]:
    measurements = document["measurements"]
    out = ["## Laret native against its targets", ""]
    if document.get("quick"):
        out += ["Targets are evaluated on full-scale runs only. This run was `--quick`.", ""]
        return out
    present = {m["target"] for m in measurements}
    if "Laret native" not in present:
        out += ["Laret native was not measured in this run.", ""]
        return out
    if any(m.get("samples") and not m.get("passed", False) for m in measurements):
        return out + ["Comparison incomplete: invalid samples were retained. No target verdicts are issued.", ""]
    if any(m.get("parameters", {}).get("unresolved_variability") for m in measurements if headline_case(m)):
        return out + ["Comparison inconclusive: variability remained above the declared limit at the sampling cap. "
                      "Measurements are reported without target verdicts; correctness remains independent.", ""]
    rows = []
    met_rows = 0
    measured_rows = 0
    picocli_verdicts: list[str] = []
    for label, kind, value in target_metrics(measurements):
        laret = value("Laret native")
        if laret is None:
            continue
        limit = WALL_TARGET if kind == "wall" else RSS_TARGET
        unit = (lambda v: f"{v:.1f} MiB") if kind == "rss" else (lambda v: f"{v:.2f} ms")
        cells = [label, unit(laret)]
        verdicts = []
        for reference in ("Cobra", "clap"):
            ref = value(reference) if reference in present else None
            if ref is None:
                cells.append(NOT_MEASURED)
                continue
            ratio = laret / ref if ref > 0 else float("inf")
            ok = ratio <= limit
            verdicts.append(ok)
            cells.append(f"{unit(ref)} ({ratio:.1f}x {'met' if ok else '**missed**'})")
        pico = value("picocli") if "picocli" in present else None
        if pico is None:
            cells.append(NOT_MEASURED)
        else:
            verdict = versus(laret, pico, kind)
            picocli_verdicts.append(verdict)
            cells.append(verdict)
        rows.append(cells)
        if verdicts:
            measured_rows += 1
            if all(verdicts):
                met_rows += 1
    out += [
        f"Target: wall clock and latency within {WALL_TARGET:g}x of Cobra and of clap, and peak",
        f"RSS within {RSS_TARGET:g}x of each. A row counts as met only when both references pass,",
        f"so Laret native meets it on {met_rows} of {measured_rows} measured rows and the table",
        "marks every row that misses. Level means within "
        f"{TIE_RELATIVE:.0%} or, for times, {TIE_ABSOLUTE_MS:g} ms. Reported, never enforced.",
        "",
    ]
    if picocli_verdicts:
        ahead = picocli_verdicts.count("ahead")
        level = picocli_verdicts.count("level")
        behind = picocli_verdicts.count("**behind**")
        if behind == 0 and level == 0:
            out += ["Against picocli, Laret native is ahead on every measured row.", ""]
        else:
            out += [
                f"Against picocli: ahead on {ahead} of {len(picocli_verdicts)} measured rows, level on "
                f"{level}, behind on {behind}.",
                "",
            ]
    out.append(table(
        ["Metric", "Laret native", f"vs Cobra (≤{WALL_TARGET:g}x / ≤{RSS_TARGET:g}x)", "vs clap", "vs picocli"],
        rows,
    ))
    out.append("")
    return out


def render(document: dict) -> str:
    measurements = document["measurements"]
    targets = targets_present(measurements)
    provenance = document.get("provenance", {})

    out: list[str] = []
    add = out.append

    add("# Concurrency and Parallel Execution Benchmarks")
    add("")
    add(
        "Application-stack comparisons of fan-out, event coalescing, streaming pipelines\n"
        "and cancellation. Whole-process figures include startup and exit; standalone\n"
        "startup and isolated framework overhead are not measured here."
    )
    add("")
    add(
        "This file is generated by `benchmarks/harness/render.py`. It is not generated\n"
        "into `site/docs`, because `laret doc generate` overwrites that tree."
    )
    add("")

    unbuilt = document.get("skipped_targets") or []
    if unbuilt:
        add(f"> Requested but not built, so not measured: {', '.join(unbuilt)}.")
        add("")

    add("## Provenance")
    add("")
    add("Numbers are only meaningful next to the machine that produced them.")
    retained = [m for m in measurements if m.get("samples")]
    if len(retained) != len(measurements):
        add("Historical/incomplete sample evidence: raw samples are unavailable for some rows; "
            "declared repetition counts do not establish current measurement-policy compliance.")
    if not retained and document.get("repeats", 1) > 1:
        add(f"Every figure is the median of {document['repeats']} runs.")
    if not retained and document.get("repeats_cancel", 1) > 1:
        add(f"Scenario D latencies are the median of {document['repeats_cancel']} runs, with the range.")
    add("")
    if retained:
        add("### Retained samples")
        add("")
        add("Ranges are observed minima/maxima, not confidence intervals. Invalid runs remain in JSON; "
            "summaries below use valid samples only and cannot rescue a failed comparison.")
        rows = []
        for m in retained:
            records = m["samples"]
            valid_count = sum(bool(r["valid"]) for r in records)
            label = f"{m['target']} / {m['scenario']} / {json.dumps(m['parameters'], sort_keys=True)}"
            rows.append([label, str(len(records)), str(valid_count), str(len(records) - valid_count)])
        add(table(["Case", "Attempted", "Valid", "Invalid"], rows))
        add("")
        for m in retained:
            add(f"#### {m['target']} / {m['scenario']} / {json.dumps(m['parameters'], sort_keys=True)}")
            add(table(["Metric (JSON units)", "Samples", "Median", "Minimum", "Maximum"], [
                [name, str(r["count"]), str(m.get(name)), str(r["min"]), str(r["max"])]
                for name, r in m.get("metric_ranges", {}).items()
            ]))
            add("")
    add(table(
        ["Field", "Value"],
        [
            ["Laret commit", provenance.get("laret_commit") or NOT_MEASURED],
            ["Measurement checkout dirty",
             display((provenance.get("source_at_measurement") or {}).get("dirty"))],
            ["Date", provenance.get("date") or NOT_MEASURED],
            ["Host", provenance.get("host") or NOT_MEASURED],
            ["Kernel", provenance.get("kernel") or NOT_MEASURED],
            ["CPU", (provenance.get("cpu") or NOT_MEASURED).strip()],
            ["Pinned cores", provenance.get("pinned_cpus") or NOT_MEASURED],
            ["Transparent huge pages", provenance.get("transparent_hugepage") or NOT_MEASURED],
            ["Go toolchain", provenance.get("go") or NOT_MEASURED],
            ["Rust toolchain", provenance.get("rust") or NOT_MEASURED],
            ["JDK", provenance.get("jdk") or NOT_MEASURED],
            ["GraalVM", provenance.get("graalvm") or NOT_MEASURED],
        ],
    ))
    add("")
    subjects = provenance.get("targets") or {}
    if subjects:
        add(table(["Measured target", "Artifact SHA-256", "Build revision", "Build dirty", "Build command",
                   "Toolchain", "Runtime probe", "Available CPUs", "Max heap (bytes)", "Coroutine core-pool override"], [
            [target, display(subject.get("sha256")), display(source.get("revision")), display(source.get("dirty")),
             display(" ".join(build.get("build_command") or [])), display(build.get("toolchain")),
             display(subject.get("runtime")), display(subject.get("available_processors")),
             display(subject.get("max_heap_bytes")), display(subject.get("coroutine_core_pool_override"))]
            for target, subject in subjects.items()
            for build in [subject.get("build") or {}]
            for source in [build.get("source_at_build") or {}]
        ]))
        add("")
        add("The build command is the recorded invocation, not an expansion of all compiler settings. "
            "The raw JSON includes launcher and build input fingerprints, and declared Native Image flags when available. "
            "CPU availability does not establish a scheduler's worker count.")
    else:
        add("Binary hashes and matching build records were not captured in this artifact.")
    add("")

    add("## Targets")
    add("")
    measured = set(targets)
    not_requested = set(document.get("not_requested_targets") or [])
    unbuilt_set = set(unbuilt)

    def status(label: str) -> str:
        name = TARGET_NAMES.get(label, label)
        if name in measured:
            return "measured"
        if name in not_requested:
            return "not run in this configuration"
        if name in unbuilt_set:
            return "not built"
        return NOT_MEASURED

    add(table(
        ["Target", "Build", "This run"],
        [[label, build, status(label)] for label, build in BUILDS],
    ))
    add("")
    add(
        "All five implement the same four commands with the same flags and the same\n"
        "stdout contract, so the harness invokes them identically."
    )
    add("")
    if not_requested:
        add(
            f"> This run measured only {', '.join(sorted(measured))}. "
            f"{', '.join(sorted(not_requested))} were not requested, so the tables\n"
            "> below have no row for them. The pull-request gate restricts the suite to\n"
            "> the Laret targets at reduced scale; the full five-target comparison runs\n"
            "> nightly."
        )
        add("")
    if document.get("quick"):
        add(
            "> Reduced scale (`--quick`): these are correctness parameters, not the\n"
            "> scales the contract names. Do not read the timings as a comparison."
        )
        add("")

    out.extend(render_targets(document))

    add("## Rules")
    add("")
    add("- **No external I/O.** Payloads are CPU or memory bound.")
    add("- **Pinned.** Measured processes inherit Linux CPU affinity; each scenario")
    add("  finishes and releases its memory before the next begins.")
    add("- **Warm-up.** Discarded separate processes can prime system caches, not the measured JVM's JIT.")
    add("- **Linux only.** Peak RSS is the target's `wait4` `ru_maxrss` high-water mark,")
    add("  not a current reading or a sum of the separately sampled resident components.")
    add("- **Display only.** A 'level' label uses a 10% relative tolerance and a 0.05 ms")
    add("  absolute floor for time metrics. It is not evidence of statistical equivalence.")
    add("- **Native abstractions.** Where a framework has its own parallel dispatch or")
    add("  pipeline, that is what is measured.")
    add("")

    add("## Scenario A - Parallel fan-out and fan-in")
    add("")
    add(
        "Dispatch N independent sub-tasks concurrently, join them, aggregate the results.\n"
        "Each task yields briefly and returns a token. Each stack uses its own scheduler.\n"
        "Cost per task amortizes whole-process time and does not isolate dispatcher cost."
    )
    add("")
    fanout = [m for m in measurements if m["scenario"] == "A-fanout" and fanout_case(m)[0] is not None]
    cases = sorted({fanout_case(m) for m in fanout})
    if any(diagnostics for _, _, diagnostics in cases):
        add("Diagnostic rows time dispatch setup through all results, before summation and output. "
            "They include verification counters and are not headline comparisons. "
            "Peak active tasks counts in-flight task bodies, including across yields, not CPU threads.")
        add("")
    for tasks, jobs, diagnostics in cases:
        title = f"### N = {tasks:,}"
        if jobs:
            title += f", jobs = {jobs}"
        if diagnostics:
            title += " (diagnostic)"
        add(title)
        add("")
        rows = []
        for target in targets:
            m = next((sample for sample in fanout if sample["target"] == target
                      and fanout_case(sample) == (tasks, jobs, diagnostics)), None)
            row = [
                target,
                ms(m["wall_clock_ms"]) if m else NOT_MEASURED,
                us(m["overhead_us_per_unit"]) if m else NOT_MEASURED,
                mib(m["peak_rss_kb"]) if m else NOT_MEASURED,
                verdict(m, "sum") if m else NOT_MEASURED,
            ]
            if diagnostics:
                region = m.get("dispatch_region_ms") if m else None
                peak = m.get("peak_active_tasks") if m else None
                row.extend([f"{region:.3f} ms" if region is not None else NOT_MEASURED,
                            str(peak) if peak is not None else NOT_MEASURED,
                            verdict(m, "exactly_once") if m else NOT_MEASURED,
                            verdict(m, "concurrency_limit") if m else NOT_MEASURED])
            rows.append(row)
        header = ["Target", "Wall clock", "Amortized whole-process cost/task", "Peak RSS", "Aggregate"]
        if diagnostics:
            header += ["Dispatch region", "Peak active tasks (median)", "Exactly once", "Concurrency limit"]
        add(table(header, rows))
        add("")

    add("## Scenario B - Event storm")
    add("")
    add(
        "The CLI enters watch mode and a storm of events is fired into it. The framework\n"
        "must filter, debounce and coalesce them into exactly one execution of the target\n"
        "command. Coalescing is strict pass/fail."
    )
    add("")
    add(
        "Wall clock is mostly the storm's own designed quiet period, identical for every\n"
        "target. *Settle* is the time from the last event to the coalesced run, and\n"
        "*above debounce* is the part of it the framework adds on top of the window."
    )
    add("")
    rows = []
    for target in targets:
        m = find(measurements, target, "B-storm")
        settle = m.get("settle_ms") if m else None
        debounce = m["parameters"].get("debounce_ms") if m else None
        rows.append([
            target,
            ms(settle),
            ms(settle - debounce) if settle is not None and debounce is not None else NOT_MEASURED,
            ms(m["wall_clock_ms"]) if m else NOT_MEASURED,
            mib(m["peak_rss_kb"]) if m else NOT_MEASURED,
            verdict(m, "coalesced_to_one_run") if m else NOT_MEASURED,
        ])
    add(table(["Target", "Settle", "Above debounce", "Wall clock", "Peak RSS", "Coalescing"], rows))
    add("")

    add("## Scenario C - Concurrent streaming pipeline")
    add("")
    add(
        "A three-stage pipeline with every stage live at once: stage one emits lines,\n"
        "stage two filters and transforms concurrently, stage three aggregates a count.\n"
        "This measures I/O multiplexing and whether the pipeline stays synchronised\n"
        "without deadlocking, dropping lines or exhausting memory."
    )
    add("")
    rows = []
    for target in targets:
        m = find(measurements, target, "C-pipeline")
        rows.append([
            target,
            ms(m["wall_clock_ms"]) if m else NOT_MEASURED,
            us(m["overhead_us_per_unit"]) if m else NOT_MEASURED,
            mib(m["peak_rss_kb"]) if m else NOT_MEASURED,
            verdict(m, "lines_correct") if m else NOT_MEASURED,
        ])
    add(table(["Target", "Wall clock", "Amortized whole-process cost/line", "Peak RSS", "Lines correct"], rows))
    add("")

    add("## Scenario D - Cancellation storm")
    add("")
    add(
        "A long-running command spawns background workers; a termination signal arrives\n"
        "200 ms after readiness. Latency ends at the helper's wait4 observation of target exit,\n"
        "not at the end of application cleanup. The framework must propagate cancellation, run every\n"
        "cleanup hook in reverse registration order, and exit with `128 + signal`."
    )
    add("")
    headline = [m for m in measurements if headline_case(m)]
    for scenario, signal_name in (("D-cancel-SIGTERM", "SIGTERM"), ("D-cancel-SIGINT", "SIGINT")):
        add(f"### {signal_name}")
        add("")
        rows = []
        for target in targets:
            m = find(headline, target, scenario)
            rows.append([
                target,
                latency(m) if m else NOT_MEASURED,
                str(m["exit_code"]) if m and m["exit_code"] is not None else NOT_MEASURED,
                verdict(m, "reverse_registration_order") if m else NOT_MEASURED,
                mib(m["peak_rss_kb"]) if m else NOT_MEASURED,
                resident(m) if m else NOT_MEASURED,
            ])
        add(table(
            ["Target", "Cancellation latency", "Exit code", "Cleanup order", "Peak RSS",
             "Anon / file / huge pages at signal"],
            rows,
        ))
        add("")

    diagnostic_rows = []
    for m in measurements:
        params = m["parameters"]
        if not params.get("cancellation_diagnostics"):
            continue
        delta = params.get("diagnostic_latency_delta_fraction")
        diagnostic_rows.append([
            m["target"], params["signal"], ms(m.get("observation_to_cancel_ms"), 3), ms(m.get("cancel_to_cleanup_ms"), 3),
            latency(m), f"{delta:+.1%}" if delta is not None else NOT_MEASURED,
            "unresolved" if params.get("unresolved_variability") else "smoke" if document.get("quick") else "resolved",
        ])
    if diagnostic_rows:
        add("### Target-side cancellation phases")
        add("")
        add("Target intervals use a separate monotonic clock. Cleanup includes marker writing, but not the "
            "diagnostic output, subsequent flush or process exit. The paired change is the median relative "
            "difference in helper latency versus uninstrumented runs from the same rounds. "
            "It is descriptive, not a significance test.")
        add("")
        add(table(["Target", "Signal", "Observation to cancel", "Cancel to cleanup", "Diagnostic signal to wait4",
                   "Paired latency change", "Sampling"], diagnostic_rows))
        add("")

    add("## Reproducing")
    add("")
    add("```bash")
    add("# Linux only.")
    add("benchmarks/harness/build.sh")
    add("python3 benchmarks/harness/harness.py --out results.json --fanout-diagnostics")
    add("python3 benchmarks/harness/render.py results.json > docs/benchmarks.md")
    add("```")
    add("")
    add(
        "CI does not gate on any timing. Pull requests run the scenarios once at reduced\n"
        "scale and assert only the deterministic properties. The full five-target suite\n"
        "runs nightly and uploads `results.json` and this table as artifacts."
    )
    return "\n".join(out) + "\n"


def render_fanout_chart(document: dict, svg_path: Path) -> str:
    """Write a linear, zero-based chart; return its Markdown figure and data table."""
    measurements = document["measurements"]
    rows = []
    for target in targets_present(measurements):
        matches = [m for m in measurements if m["target"] == target and m["scenario"] == "A-fanout"
                   and fanout_case(m) == (10000, 0, False)]
        if len(matches) != 1 or not matches[0]["passed"]:
            raise ValueError(f"{target}: expected one passing default-jobs, 10,000-task fan-out measurement")
        ms_value = matches[0]["wall_clock_ms"]
        if not isinstance(ms_value, (int, float)) or not math.isfinite(ms_value) or ms_value <= 0:
            raise ValueError(f"{target}: invalid wall_clock_ms: {ms_value}")
        rows.append((target, ms_value, matches[0]["parameters"]["repeats"]))
    if not rows:
        raise ValueError("No targets were measured")

    left, width, row_height = 110, 340, 32
    axis_y = 32 + row_height * len(rows)
    maximum = max(value for _, value, _ in rows)
    step = 10 ** math.floor(math.log10(maximum))
    limit = math.ceil(maximum / step) * step
    label = "Scenario A: parallel fan-out, 10,000 tasks"
    svg = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", viewBox=f"0 0 560 {axis_y + 54}",
                     role="img", attrib={"aria-labelledby": "title desc", "font-family": "sans-serif"})
    ET.SubElement(svg, "title", id="title").text = label
    ET.SubElement(svg, "desc", id="desc").text = "Median whole-process wall time in milliseconds by target; see table."
    ET.SubElement(svg, "rect", width="100%", height="100%", fill="white")

    def text(x, y, value, **attributes):
        ET.SubElement(svg, "text", x=str(x), y=str(y), fill="#16342c", **attributes).text = value

    text(8, 17, "Target")
    for tick in range(5):
        x = left + width * tick / 4
        ET.SubElement(svg, "line", x1=str(x), x2=str(x), y1="25", y2=str(axis_y), stroke="#d4dfdc")
        text(x, axis_y + 18, f"{limit * tick / 4:g}", **{"text-anchor": "middle"})
    for i, (target, value, _) in enumerate(rows):
        y = 30 + row_height * i
        length = width * value / limit
        text(8, y + 15, target)
        ET.SubElement(svg, "rect", x=str(left), y=str(y), width=str(length), height="18", fill="#075a45")
        text(left + length + 5, y + 15, str(value))
    text(left, axis_y + 43, "Median whole-process wall time (ms)")
    svg_path.write_bytes(ET.tostring(svg, encoding="utf-8", xml_declaration=True))

    p = document["provenance"]
    return "\n".join([
        f"## {label}", "", f"![{label}, by target]({svg_path.name})", "",
        table(["Target", "Median whole-process wall time (ms)", "Timed runs"],
              [[t, str(v), str(n)] for t, v, n in rows]), "",
        f"{p['date']}; {p['cpu']}; pinned CPUs {p['pinned_cpus']}; commit `{p['laret_commit']}`.",
        "Each run uses the target's default job count and includes process startup, the fan-out work and exit.",
        "This measurement does not isolate cold startup.", "",
    ])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", help="results.json produced by harness.py")
    parser.add_argument("--fanout-chart", type=Path, metavar="SVG",
                        help="write the 10,000-task chart and print its equivalent Markdown table")
    args = parser.parse_args()

    document = json.loads(Path(args.results).read_text())
    version = document.get("schema_version")
    if version == 1:
        sys.exit(
            "schema_version 1 results predate the wait4 harness: every sub-10 ms wall clock\n"
            "was quantised to the polling interval and fast runs reported taskset's RSS.\n"
            "They are not comparable with current results; rerun the harness."
        )
    if version != 2:
        sys.exit(f"Unsupported schema_version: {version!r}")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(render_fanout_chart(document, args.fanout_chart) if args.fanout_chart else render(document))
    return 0


if __name__ == "__main__":
    sys.exit(main())
