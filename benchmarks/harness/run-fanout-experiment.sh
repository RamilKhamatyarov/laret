#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
harness=benchmarks/harness
output=build/fanout-experiment
evidence="$output/evidence"
patch="$evidence/applied.patch"
source_patch=openspec/changes/improve-native-benchmark-performance/experiments/bounded-result-storage.patch
jar=build/libs/laret-bench-fat.jar
native=build/native/nativeBenchCompile/laret-bench
native_args=build/reports/benchmarks/native-build-args.txt
build=(./gradlew --quiet --console=plain benchShadowJar nativeBenchCompile recordBenchNativeBuildArgs)

if [[ -e "$output" ]]; then
    echo "Refusing to overwrite experiment files: $output" >&2
    exit 2
fi
mkdir -p "$evidence"/{build-args,jfr,logs,provenance}
stage=prerequisites
patched=false

run_logged() {
    stage=$1
    shift
    {
        printf '$'
        printf ' %q' "$@"
        printf '\n'
        "$@"
    } 2>&1 | tee "$evidence/logs/$stage.log"
}

restore() {
    run_logged restore-patch git apply --reverse --unidiff-zero "$patch" || return
    patched=false
}

finish() {
    local status=$? failed_stage=$stage
    trap - EXIT
    if [[ "$patched" == true ]] && ! restore; then
        status=1
        failed_stage=restore-patch
    fi
    if (( status != 0 )); then
        printf 'Fan-out experiment failed at %s (exit %s).\n' "$failed_stage" "$status" |
            tee "$evidence/failure.txt" >&2
    fi
    exit "$status"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

[[ "$(uname -s)" == Linux ]] || { echo "Fan-out measurements require Linux." >&2; exit 2; }
starting_status=$(git status --porcelain)
[[ -z "$starting_status" ]] || { echo "Use a clean checkout for the experiment." >&2; exit 2; }
for tool in cc java python3 taskset sha256sum; do
    command -v "$tool" >/dev/null || { echo "Missing benchmark prerequisite: $tool" >&2; exit 2; }
done
graal="${GRAALVM_HOME:?Set GRAALVM_HOME to the GraalVM 25 JDK}"
for tool in native-image jfr; do
    test -x "$graal/bin/$tool" || { echo "Missing GraalVM tool: $tool" >&2; exit 2; }
done

save_build() {
    local variant=$1 binary=$2 compiler=$3
    shift 3
    stage="record-$variant"
    BENCH_NATIVE_BUILD_ARGS="$native_args" python3 "$harness/build_provenance.py" "$binary" "$PWD" "$compiler" "$@"
    mkdir -p "$output/$variant" "$evidence/provenance/$variant"
    cp -- "$binary" "$binary.build-provenance.json" "$output/$variant/"
    cp -- "$binary.build-provenance.json" "$evidence/provenance/$variant/"
    cp -- "$native_args" "$evidence/build-args/$variant.txt"
}

build_timed() {
    local variant=$1
    run_logged "build-$variant" "${build[@]}"
    save_build "$variant" "$jar" java "${build[@]}"
    save_build "$variant" "$native" "$graal/bin/native-image" "${build[@]}"
}

base="$output/baseline"
candidate="$output/candidate"
build_timed baseline
run_logged measure-aa python3 "$harness/fanout_experiment.py" --cpus 0-3 \
    --jvm "$base/laret-bench-fat.jar" --native "$base/laret-bench" --out "$evidence/aa.json"

stage=archive-patch
cp -- "$source_patch" "$patch"
(cd "$evidence" && sha256sum applied.patch > applied.patch.sha256)
run_logged check-patch git apply --unidiff-zero --check "$patch"
# Set the flag immediately after applying, before another command can fail.
stage=apply-patch
{
    echo '$ git apply --unidiff-zero applied.patch'
    git apply --unidiff-zero "$patch"
    patched=true
} >"$evidence/logs/apply-patch.log" 2>&1
build_timed candidate
run_logged measure-ab python3 "$harness/fanout_experiment.py" --cpus 0-3 \
    --jvm "$base/laret-bench-fat.jar" "$candidate/laret-bench-fat.jar" \
    --native "$base/laret-bench" "$candidate/laret-bench" --out "$evidence/ab.json"
restore
stage=verify-restoration
restored_status=$(git status --porcelain)
[[ "$restored_status" == "$starting_status" ]]

run_logged verdict python3 "$harness/fanout_verdict.py" "$evidence/aa.json" "$evidence/ab.json" --out-dir "$evidence"

profile_build=(./gradlew --quiet --console=plain nativeBenchCompile recordBenchNativeBuildArgs -PbenchJfr=true)
run_logged build-profile "${profile_build[@]}"
stage=profile-build-args
grep -Fxq -- '--enable-monitoring=jfr' "$native_args"
save_build profile "$native" "$graal/bin/native-image" "${profile_build[@]}"

for runtime in jvm native; do
    for tasks in 1000 10000; do
        for jobs in 0 1 4; do
            id="$runtime-$tasks-$jobs"
            recording="$evidence/jfr/$id.jfr"
            options="-XX:StartFlightRecording=filename=$recording,settings=profile,dumponexit=true"
            if [[ "$runtime" == jvm ]]; then
                command=(java "$options" -jar "$base/laret-bench-fat.jar")
            else
                command=("$output/profile/laret-bench" "$options")
            fi
            run_logged "profile-$id" taskset -c 0-3 "${command[@]}" \
                bench fanout --tasks "$tasks" --jobs "$jobs" --diagnostics
            grep -q '^fanout .*exactly_once=true' "$evidence/logs/profile-$id.log"
            stage="extract-profile-$id"
            "$graal/bin/jfr" summary "$recording" >"$evidence/jfr/$id.summary.txt"
            "$graal/bin/jfr" print --json --events jdk.ObjectAllocationSample,jdk.ExecutionSample,jdk.ThreadPark \
                "$recording" >"$evidence/jfr/$id.events.json"
            python3 "$harness/fanout_evidence.py" events "$evidence/jfr/$id.events.json" \
                >"$evidence/jfr/$id.availability.json"
        done
    done
done
run_logged verify-evidence python3 "$harness/fanout_evidence.py" verify "$evidence"
