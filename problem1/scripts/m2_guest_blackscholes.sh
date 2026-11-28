#!/bin/bash
# Run the image's unmodified gcc-hooks blackscholes binary over its full
# simsmall ROI. M2_PARSEC_ROOT/M2_M5_PATH are for isolated fixture tests only.
# No configuration file is sourced and no benchmark is rebuilt here.
set -euo pipefail
export LC_ALL=C
umask 077

m2_root=${M2_PARSEC_ROOT:-/home/gem5/parsec-benchmark}
m2_m5=${M2_M5_PATH:-/sbin/m5}
m2_errors=0
m2_complete=0
m2_phase=preflight
m2_work=''
m2_tty=''
m2_tty_state=''

printf 'M2_GUEST_BEGIN\n'

m2_clean() {
    local value=${1-}
    value=${value//$'\t'/ }
    value=${value//$'\r'/ }
    value=${value//$'\n'/ }
    printf '%s' "${value:0:4096}"
}

m2_info() {
    printf 'M2_INFO\t%s\t%s\n' "$1" "$(m2_clean "${2-}")"
}

m2_check() {
    printf 'M2_CHECK\t%s\t%s\t%s\n' "$1" "$2" "$(m2_clean "${3-}")"
    if [[ $2 == FAIL ]]; then
        m2_errors=$((m2_errors + 1))
    fi
}

m2_abort() {
    m2_check "$1" FAIL "$2"
    exit 1
}

m2_lines() {
    local key=$1 line number=0
    while IFS= read -r line || [[ -n $line ]]; do
        number=$((number + 1))
        m2_info "$key:$number" "$line"
    done
}

m2_drain_serial() {
    # GNU stty applies a saved setting with TCSADRAIN. Reapplying the same
    # setting drains queued serial output without a simulated five-second
    # sleep or any change to the terminal's configuration. Redirected files
    # and fixture pipes do not need terminal draining.
    if [[ -n $m2_tty && -n $m2_tty_state ]]; then
        stty -F "$m2_tty" "$m2_tty_state"
    fi
}

m2_finish() {
    local shell_status=$1 status=FAIL return_status=1
    trap - EXIT INT TERM
    set +e
    if (( shell_status != 0 && m2_errors == 0 )); then
        m2_check guest_script FAIL "phase=$m2_phase shell_status=$shell_status"
    fi
    if (( m2_complete == 1 && shell_status == 0 && m2_errors == 0 )); then
        status=PASS
        return_status=0
    fi
    m2_info final_phase "$m2_phase"
    printf 'M2_GUEST_ERROR_COUNT=%s\n' "$m2_errors"
    printf 'M2_GUEST_STATUS=%s\nM2_GUEST_END\n' "$status"
    if ! m2_drain_serial; then
        # A late FAIL check also makes the host reject an earlier PASS marker.
        m2_check final_serial_drain FAIL 'Unable to drain the terminal.'
        return_status=1
    fi
    if [[ -f $m2_m5 && -x $m2_m5 ]]; then
        "$m2_m5" exit || return_status=1
    else
        return_status=1
    fi
    exit "$return_status"
}
trap 'm2_finish "$?"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

m2_info scope 'One worker; blackscholes; simsmall; gcc-hooks; complete benchmark-defined ROI.'
m2_info parsec_root "$m2_root"
m2_info m5_path "$m2_m5"
m2_info guest_kernel "$(uname -sr)"
m2_info worker_count 1
m2_info build_configuration gcc-hooks
m2_info input_size simsmall
m2_info launch_method 'Direct binary, with the official runconf contract checked as data.'

m2_missing=''
for m2_command in awk tar mktemp sha256sum readelf ldd readlink sed stty; do
    if ! command -v "$m2_command" >/dev/null 2>&1; then
        m2_missing="$m2_missing $m2_command"
    fi
done
[[ -z $m2_missing ]] || m2_abort required_tools "Missing:$m2_missing"
m2_check required_tools PASS 'bash, awk, tar, mktemp, sha256sum, readelf, ldd, readlink, sed, stty'

[[ -f $m2_m5 && -x $m2_m5 ]] || m2_abort m5_utility "$m2_m5 is not executable."
m2_check m5_utility PASS "$m2_m5"
[[ -d $m2_root ]] || m2_abort parsec_root 'The fixed PARSEC root does not exist.'
m2_root=$(readlink -f -- "$m2_root")
[[ -f $m2_root/.parsec_uniquefile ]] || m2_abort parsec_root 'The PARSEC distribution marker is absent.'
m2_check parsec_root PASS "$m2_root"
[[ -r $m2_root/version && -s $m2_root/version ]] || m2_abort parsec_version 'Missing PARSEC version file.'
m2_version=$(< "$m2_root/version")
m2_version=${m2_version%$'\r'}
[[ $m2_version == 3.0-beta-20150206 ]] || m2_abort parsec_version "Expected 3.0-beta-20150206; observed $m2_version"
m2_check parsec_version PASS "$m2_version"

m2_package=$m2_root/pkgs/apps/blackscholes
m2_platform=amd64-linux.gcc-hooks
m2_binary=$m2_package/inst/$m2_platform/bin/blackscholes
m2_runconf=$m2_package/parsec/simsmall.runconf
m2_archive=$m2_package/inputs/input_simsmall.tar
m2_hooks_dir=$m2_root/pkgs/libs/hooks/inst/$m2_platform/lib
[[ -f $m2_binary && -r $m2_binary && -x $m2_binary && -s $m2_binary ]] || \
    m2_abort benchmark_binary 'The required gcc-hooks blackscholes executable is absent.'
m2_check benchmark_binary PASS "$m2_binary"

m2_work=$(mktemp -d "/tmp/m2-blackscholes-$$-XXXXXXXX")
[[ -d $m2_work && -w $m2_work ]] || m2_abort work_directory 'Unable to create an isolated run directory.'
m2_check work_directory PASS "$m2_work"

if [[ -t 1 ]]; then
    m2_tty=$(readlink -f -- "/proc/$$/fd/1")
    [[ -c $m2_tty ]] || m2_abort serial_terminal 'stdout does not resolve to a terminal device.'
    m2_tty_state=$(stty -F "$m2_tty" -g)
    m2_info serial_drain "GNU stty TCSADRAIN; preserve settings on $m2_tty"
else
    m2_info serial_drain 'stdout is not a terminal; no terminal queue to drain.'
fi

if ! readelf -h -- "$m2_binary" > "$m2_work/binary-elf-header.txt" 2>&1; then
    m2_abort binary_elf 'readelf could not inspect the executable.'
fi
m2_lines binary_elf_header < "$m2_work/binary-elf-header.txt"
if ! awk '
    /Class:/ && /ELF64/ {elf64=1}
    /Machine:/ && /X86-64/ {x86=1}
    END {exit !(elf64 && x86)}
' "$m2_work/binary-elf-header.txt"; then
    m2_abort binary_elf 'Expected an ELF64 x86-64 executable.'
fi
m2_check binary_elf PASS 'ELF64 x86-64'
if command -v file >/dev/null 2>&1; then
    m2_info binary_file_description "$(file -- "$m2_binary")"
fi
if readelf -p .comment -- "$m2_binary" > "$m2_work/binary-comment.txt" 2>&1; then
    m2_lines binary_compiler_comment < "$m2_work/binary-comment.txt"
else
    m2_info binary_compiler_comment 'Unavailable; guest compiler version is not binary build provenance.'
fi
if ! readelf --wide --syms -- "$m2_binary" > "$m2_work/binary-symbols.txt" 2>&1; then
    m2_abort roi_symbols 'Unable to inspect binary ROI references.'
fi
if ! awk '
    $NF ~ /^__parsec_roi_begin(@|$)/ {begin=1}
    $NF ~ /^__parsec_roi_end(@|$)/ {end=1}
    END {exit !(begin && end)}
' "$m2_work/binary-symbols.txt"; then
    m2_abort roi_symbols 'Both PARSEC ROI symbol references are required.'
fi
m2_check roi_symbols PASS 'Both __parsec_roi_begin and __parsec_roi_end references; runtime events checked by host.'

[[ -f $m2_runconf && -r $m2_runconf && -s $m2_runconf ]] || \
    m2_abort runconf_contract 'Missing readable simsmall.runconf.'
m2_lines simsmall_runconf < "$m2_runconf"
# Read only the two simple assignments. Never source/eval a runconf; all
# other runtime behavior is explicit in this script. Reject ambiguous values.
m2_run_exec=$(awk '
    /^[ \t]*(export[ \t]+)?run_exec[ \t]*=/ {
        sub(/^[ \t]*(export[ \t]+)?run_exec[ \t]*=[ \t]*/, "")
        sub(/[ \t\r]*$/, ""); print
    }
' "$m2_runconf")
m2_run_args=$(awk '
    /^[ \t]*(export[ \t]+)?run_args[ \t]*=/ {
        sub(/^[ \t]*(export[ \t]+)?run_args[ \t]*=[ \t]*/, "")
        sub(/[ \t\r]*$/, ""); print
    }
' "$m2_runconf")
case "$m2_run_exec" in
    '"bin/blackscholes"'|"'bin/blackscholes'"|'bin/blackscholes') ;;
    *) m2_abort runconf_contract "Unexpected run_exec assignment: $m2_run_exec" ;;
esac
case "$m2_run_args" in
    '"${NTHREADS} in_4K.txt prices.txt"'|'"$NTHREADS in_4K.txt prices.txt"') ;;
    *) m2_abort runconf_contract "Unexpected run_args assignment: $m2_run_args" ;;
esac
m2_check runconf_contract PASS 'bin/blackscholes; ${NTHREADS} in_4K.txt prices.txt; NTHREADS=1'

[[ -f $m2_archive && -r $m2_archive && -s $m2_archive ]] || \
    m2_abort input_archive 'Missing readable input_simsmall.tar.'
if ! tar -tf "$m2_archive" > "$m2_work/archive-members.txt" 2> "$m2_work/archive-list-errors.txt"; then
    m2_abort input_archive 'Unable to list input_simsmall.tar.'
fi
m2_check input_archive PASS "$m2_archive"
m2_lines input_archive_members < "$m2_work/archive-members.txt"
m2_member=''
m2_member_count=0
while IFS= read -r m2_candidate; do
    case "$m2_candidate" in
        in_4K.txt|./in_4K.txt)
            m2_member=$m2_candidate
            m2_member_count=$((m2_member_count + 1))
            ;;
    esac
done < "$m2_work/archive-members.txt"
(( m2_member_count == 1 )) || m2_abort input_member 'Expected exactly one root-level in_4K.txt archive member.'
if ! tar -tvf "$m2_archive" -- "$m2_member" > "$m2_work/input-member-type.txt" 2>&1 || \
    ! awk 'NR == 1 && substr($0,1,1) == "-" {regular=1} END {exit !(regular && NR==1)}' \
        "$m2_work/input-member-type.txt"; then
    m2_abort input_member 'The selected member is not a single regular file.'
fi
# Extract only file contents to an already selected output path; archive
# paths, symlinks and ownership are never used to create filesystem objects.
if ! tar -xOf "$m2_archive" -- "$m2_member" > "$m2_work/in_4K.txt"; then
    m2_abort input_member 'Unable to extract the selected input member.'
fi
m2_check input_member PASS "$m2_member; regular file extracted to isolated directory"
if ! m2_input_summary=$(awk '
    NR==1 {
        if (NF!=1 || $1 !~ /^[0-9]+$/ || $1+0<1) bad=1
        expected=$1+0; next
    }
    {if (NF!=9) bad=1; rows++}
    END {
        if (bad || NR<2 || rows!=expected) exit 1
        printf "%.0f %.0f %.0f\n", expected, rows, NR
    }
' "$m2_work/in_4K.txt"); then
    m2_abort input_data 'Input must contain a positive count followed by exactly that many nine-field option rows.'
fi
read -r m2_options m2_input_rows m2_input_lines <<< "$m2_input_summary"
m2_info input_option_count "$m2_options"
m2_info input_total_lines "$m2_input_lines"
m2_check input_data PASS "options=$m2_options option_rows=$m2_input_rows total_lines=$m2_input_lines"

export PARSECDIR="$m2_root" PARSECPLAT="$m2_platform"
# The image builds libhooks as a shared library. Use its exact installation
# directory; do not inherit unrelated library overrides from a login shell.
export LD_LIBRARY_PATH="$m2_hooks_dir"
unset LD_PRELOAD LD_AUDIT
m2_info LD_LIBRARY_PATH "$LD_LIBRARY_PATH"
if ! ldd "$m2_binary" > "$m2_work/binary-ldd.txt" 2>&1; then
    m2_lines binary_ldd < "$m2_work/binary-ldd.txt"
    m2_abort dynamic_libraries 'ldd failed for the expected dynamically linked gcc-hooks executable.'
fi
m2_lines binary_ldd < "$m2_work/binary-ldd.txt"
if ! awk '/not found/ {missing=1} END {exit missing}' "$m2_work/binary-ldd.txt"; then
    m2_abort dynamic_libraries 'At least one required shared library was not found.'
fi
m2_check dynamic_libraries PASS 'ldd completed; no unresolved shared libraries.'
m2_hooks_resolved=$(awk '$1 ~ /^libhooks\.so([.]|$)/ && $2=="=>" {print $3}' "$m2_work/binary-ldd.txt")
[[ -n $m2_hooks_resolved && $m2_hooks_resolved != *$'\n'* && -f $m2_hooks_resolved ]] || \
    m2_abort hooks_library 'Could not identify one resolved libhooks shared library.'
m2_hooks_real=$(readlink -f -- "$m2_hooks_resolved")
m2_hooks_dir_real=$(readlink -f -- "$m2_hooks_dir")
[[ $m2_hooks_real == "$m2_hooks_dir_real/"* ]] || \
    m2_abort hooks_library 'libhooks resolved outside the selected gcc-hooks installation.'
m2_info hooks_resolved_path "$m2_hooks_resolved"
m2_info hooks_real_path "$m2_hooks_real"
m2_check hooks_library PASS "$m2_hooks_real"

m2_hash() {
    local name=$1 path=$2 hash_record
    if ! hash_record=$(sha256sum -- "$path"); then
        m2_abort artifact_hashes "Unable to hash $name: $path"
    fi
    m2_info "$name:sha256" "${hash_record%% *}"
}
m2_hash binary "$m2_binary"
m2_hash hooks_library "$m2_hooks_real"
m2_hash runconf "$m2_runconf"
m2_hash input_archive "$m2_archive"
m2_hash input_file "$m2_work/in_4K.txt"
m2_hash parsec_version "$m2_root/version"
for m2_buildinfo in "$m2_package/inst/$m2_platform/build-info" \
    "$m2_root/pkgs/libs/hooks/inst/$m2_platform/build-info"; do
    if [[ -f $m2_buildinfo && -r $m2_buildinfo ]]; then
        m2_info build_info_path "$m2_buildinfo"
        m2_hash "build_info:$m2_buildinfo" "$m2_buildinfo"
        m2_lines "build_info:$m2_buildinfo" < "$m2_buildinfo"
    else
        m2_info build_info_unavailable "$m2_buildinfo; do not infer build flags from the current guest compiler."
    fi
done
m2_check artifact_hashes PASS 'Recorded SHA256 for binary, resolved hooks library, runconf, input archive, extracted input and version.'

cd -- "$m2_work"
m2_info benchmark_cwd "$PWD"
m2_info benchmark_argc 4
m2_info benchmark_argv_0 "$m2_binary"
m2_info benchmark_argv_1 1
m2_info benchmark_argv_2 in_4K.txt
m2_info benchmark_argv_3 prices.txt
m2_info measurement_note 'Initialization, pthread creation/join and the unmodified full ROI; no maxinsts or sample cutoff.'
m2_phase=switch_requested
printf 'M2_SWITCH_REQUEST=1\n'
m2_drain_serial
# First exit transfers control to the host's KVM-to-O3 switch handler.
# On resumption, the executable performs its own WORKBEGIN/WORKEND hooks.
"$m2_m5" exit
m2_phase=benchmark
if "$m2_binary" 1 in_4K.txt prices.txt; then
    m2_benchmark_rc=0
else
    m2_benchmark_rc=$?
fi
printf 'M2_BENCHMARK_EXIT_CODE=%s\n' "$m2_benchmark_rc"
(( m2_benchmark_rc == 0 )) || m2_abort benchmark_exit "Actual executable exit code: $m2_benchmark_rc"
m2_check benchmark_exit PASS 'Actual executable exit code: 0; parsecmgmt is not used as an exit-code proxy.'
m2_phase=output_validation
[[ -f prices.txt && ! -L prices.txt && -r prices.txt && -s prices.txt ]] || \
    m2_abort output_file 'prices.txt is absent, empty, unreadable or a symlink.'
m2_check output_file PASS "$PWD/prices.txt"
if ! m2_output_summary=$(awk -v expected="$m2_options" '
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
    m2_abort output_data 'Expected the input count followed by exactly that many finite numeric prices.'
fi
read -r m2_price_rows m2_price_lines <<< "$m2_output_summary"
m2_check output_data PASS "prices=$m2_price_rows total_lines=$m2_price_lines; structure/finite-value validation, not reference-result equivalence"
m2_info output_sha256 "$(sha256sum -- prices.txt | awk '{print $1}')"
m2_info roi_validation 'The host must observe exactly one WORKBEGIN/WORKEND pair and validate the isolated ROI dump.'
m2_phase=complete
m2_complete=1
# EXIT trap records final status, drains serial output and emits the second
# (completion) m5 exit. No post-ROI sleep is introduced.
exit 0
