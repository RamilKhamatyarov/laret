#!/usr/bin/env python3
"""Verify the nightly evidence inventory and describe JFR event availability."""

import argparse
import json
import sys
from pathlib import Path

from build_provenance import sha256
from fanout_verdict import CASES

EVENTS = ("jdk.ObjectAllocationSample", "jdk.ExecutionSample", "jdk.ThreadPark")
PROFILE_FILES = ("jfr", "summary.txt", "events.json", "availability.json")
ARTIFACTS = ("laret-bench-fat.jar", "laret-bench")


def required_paths():
    yield from ("aa.json", "ab.json", "report.md", "summary.md", "verdict.json", "applied.patch", "applied.patch.sha256")
    for step in ("build-baseline", "build-candidate", "build-profile", "measure-aa", "measure-ab",
                 "check-patch", "apply-patch", "restore-patch", "verdict"):
        yield f"logs/{step}.log"
    for variant in ("baseline", "candidate", "profile"):
        yield f"build-args/{variant}.txt"
        for binary in ARTIFACTS if variant != "profile" else ARTIFACTS[1:]:
            yield f"provenance/{variant}/{binary}.build-provenance.json"
    for runtime, tasks, jobs in CASES:
        stem = f"{runtime}-{tasks}-{jobs}"
        yield f"logs/profile-{stem}.log"
        yield from (f"jfr/{stem}.{extension}" for extension in PROFILE_FILES)


def verify(root):
    missing = [name for name in required_paths()
               if not (root / name).is_file() or (root / name).stat().st_size == 0]
    if missing:
        raise ValueError(f"missing or empty evidence: {', '.join(missing)}")
    digest = (root / "applied.patch.sha256").read_text(encoding="utf-8").split()
    if digest != [sha256(root / "applied.patch"), "applied.patch"]:
        raise ValueError("candidate patch digest does not match")
    outcome = json.loads((root / "verdict.json").read_bytes())
    if outcome.get("verdict") not in {"retained", "rejected", "inconclusive"} or not all(
        outcome.get(field) for field in ("reason", "metrics", "diagnostics")
    ):
        raise ValueError("missing experiment verdict or metrics")


def event_availability(document):
    counts = dict.fromkeys(EVENTS, 0)
    for event in document["recording"]["events"]:
        name = event["type"]
        if name in counts:
            counts[name] += 1
    return {
        "counts": counts,
        "insufficient_evidence": [f"{name}: no events recorded; cost is unknown"
                                  for name, count in counts.items() if not count],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    verify_args = commands.add_parser("verify")
    verify_args.add_argument("directory", type=Path)
    events_args = commands.add_parser("events")
    events_args.add_argument("file", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "verify":
            verify(args.directory)
        else:
            print(json.dumps(event_availability(json.loads(args.file.read_bytes())), indent=2))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Invalid fan-out evidence: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
