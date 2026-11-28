#!/bin/bash
# Run the image's unmodified gcc-hooks blackscholes binary over its full
# simsmall ROI. WORKLOAD_PARSEC_ROOT/WORKLOAD_M5_PATH are for isolated fixture tests only.
# No configuration file is sourced and no benchmark is rebuilt here.
set -euo pipefail
export LC_ALL=C
umask 077

workload_root=${WORKLOAD_PARSEC_ROOT:-/home/gem5/parsec-benchmark}
workload_m5=${WORKLOAD_M5_PATH:-/sbin/m5}
workload_errors=0
workload_complete=0
workload_phase=preflight
workload_work=''
workload_tty=''
workload_tty_state=''

printf 'WORKLOAD_GUEST_BEGIN\n'

workload_clean() {
    local value=${1-}
    value=${value//$'\t'/ }
    value=${value//$'\r'/ }
    value=${value//$'\n'/ }
    printf '%s' "${value:0:4096}"
}

workload_info() {
    printf 'WORKLOAD_INFO\t%s\t%s\n' "$1" "$(workload_clean "${2-}")"
}

workload_check() {
    printf 'WORKLOAD_CHECK\t%s\t%s\t%s\n' "$1" "$2" "$(workload_clean "${3-}")"
    if [[ $2 == FAIL ]]; then
        workload_errors=$((workload_errors + 1))
    fi
}

workload_abort() {
    workload_check "$1" FAIL "$2"
    exit 1
}

workload_lines() {
    local key=$1 line number=0
    while IFS= read -r line || [[ -n $line ]]; do
        number=$((number + 1))
        workload_info "$key:$number" "$line"
    done
}

workload_drain_serial() {
    # GNU stty applies a saved setting with TCSADRAIN. Reapplying the same
    # setting drains queued serial output without a simulated five-second
    # sleep or any change to the terminal's configuration. Redirected files
    # and fixture pipes do not need terminal draining.
    if [[ -n $workload_tty && -n $workload_tty_state ]]; then
        stty -F "$workload_tty" "$workload_tty_state"
    fi
}

workload_finish() {
    local shell_status=$1 status=FAIL return_status=1
    trap - EXIT INT TERM
    set +e
    if (( shell_status != 0 && workload_errors == 0 )); then
        workload_check guest_script FAIL "phase=$workload_phase shell_status=$shell_status"
    fi
    if (( workload_complete == 1 && shell_status == 0 && workload_errors == 0 )); then
        status=PASS
        return_status=0
    fi
    workload_info final_phase "$workload_phase"
    printf 'WORKLOAD_GUEST_ERROR_COUNT=%s\n' "$workload_errors"
    printf 'WORKLOAD_GUEST_STATUS=%s\nWORKLOAD_GUEST_END\n' "$status"
    if ! workload_drain_serial; then
        # A late FAIL check also makes the host reject an earlier PASS marker.
        workload_check final_serial_drain FAIL 'Unable to drain the terminal.'
        return_status=1
    fi
    if [[ -f $workload_m5 && -x $workload_m5 ]]; then
        "$workload_m5" exit || return_status=1
    else
        return_status=1
    fi
    exit "$return_status"
}
trap 'workload_finish "$?"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

workload_info scope 'One worker; blackscholes; simsmall; gcc-hooks; complete benchmark-defined ROI.'
workload_info parsec_root "$workload_root"
workload_info m5_path "$workload_m5"
workload_info guest_kernel "$(uname -sr)"
workload_info worker_count 1
workload_info build_configuration gcc-hooks
workload_info input_size simsmall
workload_info launch_method 'Direct binary, with the official runconf contract checked as data.'

workload_missing=''
for workload_command in awk tar mktemp sha256sum readelf ldd readlink sed stty; do
    if ! command -v "$workload_command" >/dev/null 2>&1; then
        workload_missing="$workload_missing $workload_command"
    fi
done
[[ -z $workload_missing ]] || workload_abort required_tools "Missing:$workload_missing"
workload_check required_tools PASS 'bash, awk, tar, mktemp, sha256sum, readelf, ldd, readlink, sed, stty'

[[ -f $workload_m5 && -x $workload_m5 ]] || workload_abort m5_utility "$workload_m5 is not executable."
workload_check m5_utility PASS "$workload_m5"
[[ -d $workload_root ]] || workload_abort parsec_root 'The fixed PARSEC root does not exist.'
workload_root=$(readlink -f -- "$workload_root")
[[ -f $workload_root/.parsec_uniquefile ]] || workload_abort parsec_root 'The PARSEC distribution marker is absent.'
workload_check parsec_root PASS "$workload_root"
[[ -r $workload_root/version && -s $workload_root/version ]] || workload_abort parsec_version 'Missing PARSEC version file.'
workload_version=$(< "$workload_root/version")
workload_version=${workload_version%$'\r'}
[[ $workload_version == 3.0-beta-20150206 ]] || workload_abort parsec_version "Expected 3.0-beta-20150206; observed $workload_version"
workload_check parsec_version PASS "$workload_version"

workload_package=$workload_root/pkgs/apps/blackscholes
workload_platform=amd64-linux.gcc-hooks
workload_binary=$workload_package/inst/$workload_platform/bin/blackscholes
workload_runconf=$workload_package/parsec/simsmall.runconf
workload_archive=$workload_package/inputs/input_simsmall.tar
workload_hooks_dir=$workload_root/pkgs/libs/hooks/inst/$workload_platform/lib
[[ -f $workload_binary && -r $workload_binary && -x $workload_binary && -s $workload_binary ]] || \
    workload_abort benchmark_binary 'The required gcc-hooks blackscholes executable is absent.'
workload_check benchmark_binary PASS "$workload_binary"

workload_work=$(mktemp -d "/tmp/workload-blackscholes-$$-XXXXXXXX")
[[ -d $workload_work && -w $workload_work ]] || workload_abort work_directory 'Unable to create an isolated run directory.'
workload_check work_directory PASS "$workload_work"

if [[ -t 1 ]]; then
    workload_tty=$(readlink -f -- "/proc/$$/fd/1")
    [[ -c $workload_tty ]] || workload_abort serial_terminal 'stdout does not resolve to a terminal device.'
    workload_tty_state=$(stty -F "$workload_tty" -g)
    workload_info serial_drain "GNU stty TCSADRAIN; preserve settings on $workload_tty"
else
    workload_info serial_drain 'stdout is not a terminal; no terminal queue to drain.'
fi

if ! readelf -h -- "$workload_binary" > "$workload_work/binary-elf-header.txt" 2>&1; then
    workload_abort binary_elf 'readelf could not inspect the executable.'
fi
workload_lines binary_elf_header < "$workload_work/binary-elf-header.txt"
if ! awk '
    /Class:/ && /ELF64/ {elf64=1}
    /Machine:/ && /X86-64/ {x86=1}
    END {exit !(elf64 && x86)}
' "$workload_work/binary-elf-header.txt"; then
    workload_abort binary_elf 'Expected an ELF64 x86-64 executable.'
fi
workload_check binary_elf PASS 'ELF64 x86-64'
if command -v file >/dev/null 2>&1; then
    workload_info binary_file_description "$(file -- "$workload_binary")"
fi
if readelf -p .comment -- "$workload_binary" > "$workload_work/binary-comment.txt" 2>&1; then
    workload_lines binary_compiler_comment < "$workload_work/binary-comment.txt"
else
    workload_info binary_compiler_comment 'Unavailable; guest compiler version is not binary build provenance.'
fi
if ! readelf --wide --syms -- "$workload_binary" > "$workload_work/binary-symbols.txt" 2>&1; then
    workload_abort roi_symbols 'Unable to inspect binary ROI references.'
fi
if ! awk '
    $NF ~ /^__parsec_roi_begin(@|$)/ {begin=1}
    $NF ~ /^__parsec_roi_end(@|$)/ {end=1}
    END {exit !(begin && end)}
' "$workload_work/binary-symbols.txt"; then
    workload_abort roi_symbols 'Both PARSEC ROI symbol references are required.'
fi
workload_check roi_symbols PASS 'Both __parsec_roi_begin and __parsec_roi_end references; runtime events checked by host.'

[[ -f $workload_runconf && -r $workload_runconf && -s $workload_runconf ]] || \
    workload_abort runconf_contract 'Missing readable simsmall.runconf.'
workload_lines simsmall_runconf < "$workload_runconf"
# Read only the two simple assignments. Never source/eval a runconf; all
# other runtime behavior is explicit in this script. Reject ambiguous values.
workload_run_exec=$(awk '
    /^[ \t]*(export[ \t]+)?run_exec[ \t]*=/ {
        sub(/^[ \t]*(export[ \t]+)?run_exec[ \t]*=[ \t]*/, "")
        sub(/[ \t\r]*$/, ""); print
    }
' "$workload_runconf")
workload_run_args=$(awk '
    /^[ \t]*(export[ \t]+)?run_args[ \t]*=/ {
        sub(/^[ \t]*(export[ \t]+)?run_args[ \t]*=[ \t]*/, "")
        sub(/[ \t\r]*$/, ""); print
    }
' "$workload_runconf")
case "$workload_run_exec" in
    '"bin/blackscholes"'|"'bin/blackscholes'"|'bin/blackscholes') ;;
    *) workload_abort runconf_contract "Unexpected run_exec assignment: $workload_run_exec" ;;
esac
case "$workload_run_args" in
    '"${NTHREADS} in_4K.txt prices.txt"'|'"$NTHREADS in_4K.txt prices.txt"') ;;
    *) workload_abort runconf_contract "Unexpected run_args assignment: $workload_run_args" ;;
esac
workload_check runconf_contract PASS 'bin/blackscholes; ${NTHREADS} in_4K.txt prices.txt; NTHREADS=1'

[[ -f $workload_archive && -r $workload_archive && -s $workload_archive ]] || \
    workload_abort input_archive 'Missing readable input_simsmall.tar.'
if ! tar -tf "$workload_archive" > "$workload_work/archive-members.txt" 2> "$workload_work/archive-list-errors.txt"; then
    workload_abort input_archive 'Unable to list input_simsmall.tar.'
fi
workload_check input_archive PASS "$workload_archive"
workload_lines input_archive_members < "$workload_work/archive-members.txt"
workload_member=''
workload_member_count=0
while IFS= read -r workload_candidate; do
    case "$workload_candidate" in
        in_4K.txt|./in_4K.txt)
            workload_member=$workload_candidate
            workload_member_count=$((workload_member_count + 1))
            ;;
    esac
done < "$workload_work/archive-members.txt"
(( workload_member_count == 1 )) || workload_abort input_member 'Expected exactly one root-level in_4K.txt archive member.'
if ! tar -tvf "$workload_archive" -- "$workload_member" > "$workload_work/input-member-type.txt" 2>&1 || \
    ! awk 'NR == 1 && substr($0,1,1) == "-" {regular=1} END {exit !(regular && NR==1)}' \
        "$workload_work/input-member-type.txt"; then
    workload_abort input_member 'The selected member is not a single regular file.'
fi
# Extract only file contents to an already selected output path; archive
# paths, symlinks and ownership are never used to create filesystem objects.
if ! tar -xOf "$workload_archive" -- "$workload_member" > "$workload_work/in_4K.txt"; then
    workload_abort input_member 'Unable to extract the selected input member.'
fi
workload_check input_member PASS "$workload_member; regular file extracted to isolated directory"
if ! workload_input_summary=$(awk '
    NR==1 {
        if (NF!=1 || $1 !~ /^[0-9]+$/ || $1+0<1) bad=1
        expected=$1+0; next
    }
    {if (NF!=9) bad=1; rows++}
    END {
        if (bad || NR<2 || rows!=expected) exit 1
        printf "%.0f %.0f %.0f\n", expected, rows, NR
    }
' "$workload_work/in_4K.txt"); then
    workload_abort input_data 'Input must contain a positive count followed by exactly that many nine-field option rows.'
fi
read -r workload_options workload_input_rows workload_input_lines <<< "$workload_input_summary"
workload_info input_option_count "$workload_options"
workload_info input_total_lines "$workload_input_lines"
workload_check input_data PASS "options=$workload_options option_rows=$workload_input_rows total_lines=$workload_input_lines"

export PARSECDIR="$workload_root" PARSECPLAT="$workload_platform"
# The image builds libhooks as a shared library. Use its exact installation
# directory; do not inherit unrelated library overrides from a login shell.
export LD_LIBRARY_PATH="$workload_hooks_dir"
unset LD_PRELOAD LD_AUDIT
workload_info LD_LIBRARY_PATH "$LD_LIBRARY_PATH"
if ! ldd "$workload_binary" > "$workload_work/binary-ldd.txt" 2>&1; then
    workload_lines binary_ldd < "$workload_work/binary-ldd.txt"
    workload_abort dynamic_libraries 'ldd failed for the expected dynamically linked gcc-hooks executable.'
fi
workload_lines binary_ldd < "$workload_work/binary-ldd.txt"
if ! awk '/not found/ {missing=1} END {exit missing}' "$workload_work/binary-ldd.txt"; then
    workload_abort dynamic_libraries 'At least one required shared library was not found.'
fi
workload_check dynamic_libraries PASS 'ldd completed; no unresolved shared libraries.'
workload_hooks_resolved=$(awk '$1 ~ /^libhooks\.so([.]|$)/ && $2=="=>" {print $3}' "$workload_work/binary-ldd.txt")
[[ -n $workload_hooks_resolved && $workload_hooks_resolved != *$'\n'* && -f $workload_hooks_resolved ]] || \
    workload_abort hooks_library 'Could not identify one resolved libhooks shared library.'
workload_hooks_real=$(readlink -f -- "$workload_hooks_resolved")
workload_hooks_dir_real=$(readlink -f -- "$workload_hooks_dir")
[[ $workload_hooks_real == "$workload_hooks_dir_real/"* ]] || \
    workload_abort hooks_library 'libhooks resolved outside the selected gcc-hooks installation.'
workload_info hooks_resolved_path "$workload_hooks_resolved"
workload_info hooks_real_path "$workload_hooks_real"
workload_check hooks_library PASS "$workload_hooks_real"

workload_hash() {
    local name=$1 path=$2 hash_record
    if ! hash_record=$(sha256sum -- "$path"); then
        workload_abort artifact_hashes "Unable to hash $name: $path"
    fi
    workload_info "$name:sha256" "${hash_record%% *}"
}
workload_hash binary "$workload_binary"
workload_hash hooks_library "$workload_hooks_real"
workload_hash runconf "$workload_runconf"
workload_hash input_archive "$workload_archive"
workload_hash input_file "$workload_work/in_4K.txt"
workload_hash parsec_version "$workload_root/version"
for workload_buildinfo in "$workload_package/inst/$workload_platform/build-info" \
    "$workload_root/pkgs/libs/hooks/inst/$workload_platform/build-info"; do
    if [[ -f $workload_buildinfo && -r $workload_buildinfo ]]; then
        workload_info build_info_path "$workload_buildinfo"
        workload_hash "build_info:$workload_buildinfo" "$workload_buildinfo"
        workload_lines "build_info:$workload_buildinfo" < "$workload_buildinfo"
    else
        workload_info build_info_unavailable "$workload_buildinfo; do not infer build flags from the current guest compiler."
    fi
done
workload_check artifact_hashes PASS 'Recorded SHA256 for binary, resolved hooks library, runconf, input archive, extracted input and version.'

cd -- "$workload_work"
workload_info benchmark_cwd "$PWD"
workload_info benchmark_argc 4
workload_info benchmark_argv_0 "$workload_binary"
workload_info benchmark_argv_1 1
workload_info benchmark_argv_2 in_4K.txt
workload_info benchmark_argv_3 prices.txt
workload_info measurement_note 'Initialization, pthread creation/join and the unmodified full ROI; no maxinsts or sample cutoff.'
workload_phase=switch_requested
printf 'WORKLOAD_SWITCH_REQUEST=1\n'
workload_drain_serial
# First exit transfers control to the host's KVM-to-O3 switch handler.
# On resumption, the executable performs its own WORKBEGIN/WORKEND hooks.
"$workload_m5" exit
workload_phase=benchmark
if "$workload_binary" 1 in_4K.txt prices.txt; then
    workload_benchmark_rc=0
else
    workload_benchmark_rc=$?
fi
printf 'WORKLOAD_BENCHMARK_EXIT_CODE=%s\n' "$workload_benchmark_rc"
(( workload_benchmark_rc == 0 )) || workload_abort benchmark_exit "Actual executable exit code: $workload_benchmark_rc"
workload_check benchmark_exit PASS 'Actual executable exit code: 0; parsecmgmt is not used as an exit-code proxy.'
workload_phase=output_validation
[[ -f prices.txt && ! -L prices.txt && -r prices.txt && -s prices.txt ]] || \
    workload_abort output_file 'prices.txt is absent, empty, unreadable or a symlink.'
workload_check output_file PASS "$PWD/prices.txt"
if ! workload_output_summary=$(awk -v expected="$workload_options" '
    NR==1 {
        if (NF!=1 || $1 !~ /^[0-9]+$/ || $1+0!=expected) bad=1
        next
    }
    {
        rows++
        if (NF!=1 || $1 !~ /^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)([eE][+-]?[0-9]+)?$/) {
            bad=1
        } else {
            number=$1+0
            if (tolower(sprintf("%.17g", number)) ~ /(nan|inf)/) bad=1
        }
    }
    END {
        if (bad || NR<2 || rows!=expected) exit 1
        printf "%.0f %.0f\n", rows, NR
    }
' prices.txt); then
    workload_abort output_data 'Expected the input count followed by exactly that many finite numeric prices.'
fi
read -r workload_price_rows workload_price_lines <<< "$workload_output_summary"
workload_check output_data PASS "prices=$workload_price_rows total_lines=$workload_price_lines; structure/finite-value validation, not reference-result equivalence"
workload_info output_sha256 "$(sha256sum -- prices.txt | awk '{print $1}')"
workload_info roi_validation 'The host must observe exactly one WORKBEGIN/WORKEND pair and validate the isolated ROI dump.'
workload_phase=complete
workload_complete=1
# EXIT trap records final status, drains serial output and emits the second
# (completion) m5 exit. No post-ROI sleep is introduced.
exit 0
