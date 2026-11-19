#!/usr/bin/env bash
# HotSpot f18831e48cef5d62580585cca0d7fab6c71bc3cc warning fixes.
# Applies the companion patch, rebuilds, and compares the example1 steady result.
set -Eeuo pipefail
export LC_ALL=C

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
bundle_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
target_dir=${1:-"$HOME/multicore-computing-project/problem1/external/hotspot"}
[[ $# -le 1 ]] || fail 'Usage: bash apply-hotspot-warning-fix.sh [HotSpot source directory]'
[[ -d "$target_dir" ]] || fail "HotSpot directory not found: $target_dir"
target_dir=$(cd -- "$target_dir" && pwd)
patch_file="$bundle_dir/hotspot-input-validation.patch"
[[ -f "$patch_file" ]] || fail "Patch file not found: $patch_file"
for tool in git make gcc python3 tee cmp; do
    command -v "$tool" >/dev/null || fail "Required command not found: $tool"
done

expected_commit=f18831e48cef5d62580585cca0d7fab6c71bc3cc
actual_commit=$(git -C "$target_dir" rev-parse HEAD)
[[ "$actual_commit" == "$expected_commit" ]] || fail "Expected commit $expected_commit, found $actual_commit"
tracked_files=(flp.c flp_desc.c hotspot.c materials.c microchannel.c temperature_block.c temperature_grid.c util.c util.h)

if git -C "$target_dir" apply --reverse --check "$patch_file" >/dev/null 2>&1; then
    patch_state=already_applied
elif git -C "$target_dir" apply --check "$patch_file"; then
    git -C "$target_dir" diff --quiet HEAD -- "${tracked_files[@]}" ||
        fail 'A file covered by this patch already has local edits. Keep those edits and inspect them before applying.'
    patch_state=new
else
    fail 'Patch does not match this source tree. No source changes were made.'
fi

project_dir=$(cd -- "$target_dir/../.." && pwd)
mkdir -p "$project_dir/results"
result_dir=$(mktemp -d "$project_dir/results/hotspot-warning-fix-XXXXXXXX")
printf '%s\n' "$actual_commit" > "$result_dir/source-commit.txt"
gcc --version > "$result_dir/compiler.txt"
printf '%s\n' "$result_dir" > "$project_dir/results/hotspot-warning-fix-latest.txt"
printf 'RESULTS_DIR=%s\n' "$result_dir"

run_smoke() {
    local label=$1
    local rc
    if (
        cd -- "$target_dir/examples/example1"
        "$target_dir/hotspot" \
            -c example.config -f ev6.flp -p gcc.ptrace \
            -materials_file example.materials -model_type block \
            -steady_file "$result_dir/$label.steady"
    ) > "$result_dir/$label.log" 2>&1; then
        printf '%s_SMOKE_EXIT=0\n' "$label"
    else
        rc=$?
        cat "$result_dir/$label.log" >&2
        fail "$label example run failed (exit $rc). Results: $result_dir"
    fi
}

if [[ "$patch_state" == new ]]; then
    [[ -x "$target_dir/hotspot" ]] || fail 'Build the original HotSpot first with: make -j1 SUPERLU=0'
    printf 'Running the original example1 steady-state baseline...\n'
    cp -p -- "$target_dir/hotspot" "$result_dir/hotspot.before"
    run_smoke before
    git -C "$target_dir" apply "$patch_file"
    printf 'PATCH_STATE=applied\n'
else
    printf 'PATCH_STATE=already_applied\n'
fi

cd -- "$target_dir"
git -c core.whitespace=cr-at-eol diff --check HEAD -- "${tracked_files[@]}"
make clean > "$result_dir/clean.log" 2>&1
printf 'Rebuilding HotSpot with checked warning categories...\n'
set +e
make -j1 SUPERLU=0 \
    EXTRAFLAGS='-D_FORTIFY_SOURCE=2 -Werror=unused-result -Werror=format-overflow -Werror=format-truncation' \
    2>&1 | tee "$result_dir/build.log"
build_status=("${PIPESTATUS[@]}")
set -e
printf 'HOTSPOT_BUILD_EXIT=%s\n' "${build_status[0]}"
[[ ${build_status[0]} == 0 ]] || fail "Build failed. Log: $result_dir/build.log"
[[ ${build_status[1]} == 0 ]] || fail "Could not save the build log: $result_dir/build.log"
run_smoke after

if [[ "$patch_state" == new ]]; then
    if cmp -s "$result_dir/before.steady" "$result_dir/after.steady"; then
        comparison=IDENTICAL
    else
        fail "Steady-state output changed; compare $result_dir/before.steady and $result_dir/after.steady"
    fi
else
    comparison=SKIPPED_ALREADY_PATCHED
fi

python3 - "$target_dir" "$result_dir" "$comparison" <<'PY'
from pathlib import Path
import hashlib
import sys

source, result = map(Path, sys.argv[1:3])
comparison = sys.argv[3]
log = (result / 'build.log').read_text(errors='replace')
warning_count = sum('warning:' in line for line in log.splitlines())
blocks = {line.split()[0] for line in (source / 'examples/example1/ev6.flp').read_text().splitlines()
          if line.strip() and not line.lstrip().startswith('#')}
steady = (result / 'after.steady').read_bytes()
temperatures = {name: float(value) for name, value in
                (line.split() for line in steady.decode().splitlines()) if name in blocks}
if len(temperatures) != len(blocks):
    raise SystemExit('ERROR: missing floorplan blocks in the steady-state output')
hottest = max(temperatures, key=temperatures.get)
summary = '\n'.join([
    'HOTSPOT_BUILD_EXIT=0',
    f'HOTSPOT_WARNING_COUNT={warning_count}',
    'HOTSPOT_SMOKE_EXIT=0',
    f'STEADY_COMPARE={comparison}',
    f'CHIP_BLOCK_COUNT={len(temperatures)}',
    f'CHIP_HOTTEST_BLOCK={hottest}',
    f'CHIP_TMAX_K={temperatures[hottest]:.2f}',
    f'CHIP_TMAX_C={temperatures[hottest] - 273.15:.2f}',
    f'STEADY_SHA256={hashlib.sha256(steady).hexdigest()}',
    f'RESULTS_DIR={result}',
]) + '\n'
(result / 'summary.txt').write_text(summary)
print('\n' + summary, end='')
if warning_count:
    raise SystemExit('ERROR: other compiler warnings remain; inspect build.log')
PY
