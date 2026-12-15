#!/usr/bin/env bash

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BENCHMARKS="$(dirname "$HERE")"
REPO="$(dirname "$BENCHMARKS")"

built=()
skipped=()

note_skip() {
  skipped+=("$1")
  echo "SKIP $1: $2" >&2
}

record_build() {
  python3 "$HERE/build_provenance.py" "$1" "$REPO" "${@:2}"
}

echo "== Cobra (Go)"
if command -v go > /dev/null; then
  (
    cd "$BENCHMARKS/cobra"
    cmd=(go build -trimpath -ldflags="-s -w" -o bench-cobra .)
    "${cmd[@]}"
    record_build bench-cobra go "${cmd[@]}"
  )
  built+=("Cobra")
else
  note_skip Cobra "go not found"
fi

echo "== clap (Rust)"
if command -v cargo > /dev/null; then
  (
    cd "$BENCHMARKS/clap"
    cargo build --release
    record_build target/release/bench-clap rustc cargo build --release
  )
  built+=("clap")
else
  note_skip clap "cargo not found"
fi

echo "== picocli (Java)"
if command -v java > /dev/null; then
  (
    cd "$BENCHMARKS/picocli"
    ./gradlew --quiet --no-daemon shadowJar
    record_build build/libs/bench-picocli.jar java ./gradlew --quiet --no-daemon shadowJar
  )
  built+=("picocli")
else
  note_skip picocli "java not found"
fi

echo "== Laret JVM"
(
  cd "$REPO"
  ./gradlew --quiet --console=plain benchShadowJar
  record_build build/libs/laret-bench-fat.jar java ./gradlew --quiet --console=plain benchShadowJar
)
built+=("Laret JVM")

echo "== Laret native"
if [ -n "${GRAALVM_HOME:-}" ] && [ -x "${GRAALVM_HOME}/bin/native-image" ]; then
  (
    cd "$REPO"
    ./gradlew --quiet --console=plain nativeBenchCompile recordBenchNativeBuildArgs
    BENCH_NATIVE_BUILD_ARGS=build/reports/benchmarks/native-build-args.txt \
      record_build build/native/nativeBenchCompile/laret-bench "$GRAALVM_HOME/bin/native-image" \
        ./gradlew --quiet --console=plain nativeBenchCompile recordBenchNativeBuildArgs
  )
  built+=("Laret native")
else
  note_skip "Laret native" "GRAALVM_HOME is unset or has no native-image"
fi

echo
echo "Built:   ${built[*]:-none}"
echo "Skipped: ${skipped[*]:-none}"
