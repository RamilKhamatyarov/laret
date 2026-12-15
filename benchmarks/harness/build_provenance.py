"""Fingerprint benchmark binaries and read build metadata only for matching bytes."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path


def capture(*argv, merge_stderr=False):
    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT if merge_stderr else subprocess.PIPE,
                              text=True, timeout=30, check=True)
        return done.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def source_state(repo):
    status = capture("git", "-C", str(repo), "status", "--porcelain")
    return {
        "revision": capture("git", "-C", str(repo), "rev-parse", "HEAD"),
        "dirty": None if status is None else bool(status),
    }


def sha256(path):
    try:
        with Path(path).open("rb") as source:
            digest = hashlib.sha256()
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
            return digest.hexdigest()
    except OSError:
        return None


def record_path(path):
    return path.with_name(path.name + ".build-provenance.json")


def write_record(path, repo, compiler, argv):
    digest = sha256(path)
    if digest is None:
        raise FileNotFoundError(path)
    config_files = {
        "./gradlew": ("build.gradle.kts", "settings.gradle.kts", "gradle.properties",
                      "gradle/wrapper/gradle-wrapper.properties"),
        "go": ("go.mod", "go.sum"),
        "cargo": ("Cargo.toml", "Cargo.lock"),
    }.get(argv[0], ())
    native_args = os.getenv("BENCH_NATIVE_BUILD_ARGS") if "nativeBenchCompile" in argv else None
    declared_args = Path(native_args).read_text(encoding="utf-8").splitlines() if native_args else None
    version_args = ["version", str(path.resolve())] if compiler == "go" else ["--version"]
    data = {"sha256": digest, "source_at_build": source_state(repo), "build_command": argv,
            "toolchain": capture(compiler, *version_args, merge_stderr=True),
            "declared_native_build_args": declared_args,
            "build_inputs_sha256": {name: sha256(Path.cwd() / name) for name in config_files}}
    record_path(path).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def read_record(path, digest):
    if digest is None:
        return None
    try:
        data = json.loads(record_path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("sha256") != digest:
        return None
    command, source = data.get("build_command"), data.get("source_at_build")
    if not isinstance(command, list) or not command or not all(isinstance(arg, str) for arg in command):
        return None
    return data if isinstance(source, dict) else None


if __name__ == "__main__":
    binary, repo, compiler, *command = sys.argv[1:]
    write_record(Path(binary), Path(repo), compiler, command)
