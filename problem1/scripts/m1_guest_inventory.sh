#!/bin/bash
# Inspect the guest's PARSEC files without running or changing the benchmarks.
# M1_PARSEC_ROOT and M1_M5_PATH support isolated fixture tests only.
set -u
set -o pipefail
export LC_ALL=C

printf 'M1_INVENTORY_BEGIN\n'
m1_errors=0
m1_root=${M1_PARSEC_ROOT:-/home/gem5/parsec-benchmark}
m1_m5=''

m1_clean() {
    local value=${1-}
    value=${value//$'\t'/ }
    value=${value//$'\r'/ }
    value=${value//$'\n'/ }
    printf '%s' "${value:0:2048}"
}

m1_info() {
    printf 'M1_INFO\t%s\t%s\n' "$1" "$(m1_clean "${2-}")"
}

m1_check() {
    printf 'M1_CHECK\t%s\t%s\t%s\n' "$1" "$2" "$(m1_clean "${3-}")"
    if [[ $2 == FAIL ]]; then
        m1_errors=$((m1_errors + 1))
    fi
}

m1_finish() {
    local shell_status=$1 inventory_status=PASS return_status=0
    trap - EXIT
    if (( shell_status != 0 )); then
        m1_check inventory_script FAIL "shell_status=$shell_status"
    fi
    if (( m1_errors != 0 )); then
        inventory_status=FAIL
        return_status=1
    fi
    printf 'M1_INVENTORY_STATUS=%s\n' "$inventory_status"
    printf 'M1_INVENTORY_ERROR_COUNT=%s\n' "$m1_errors"
    printf 'ROI_RUNTIME_VERIFIED=NO\nM1_INVENTORY_END\n'
    # Let serial output drain before requesting the simulator's exit event.
    sleep 5
    if [[ -n $m1_m5 && -x $m1_m5 ]]; then
        "$m1_m5" exit || return_status=1
    else
        return_status=1
    fi
    exit "$return_status"
}
trap 'm1_finish "$?"' EXIT

m1_info scope 'Required-file inventory and static ROI evidence only; no benchmark execution.'
m1_info parsec_root "$m1_root"
m1_info guest_kernel "$(uname -sr 2>/dev/null || true)"
if [[ -r /etc/os-release ]]; then
    m1_info guest_os "$(sed -n '/^PRETTY_NAME=/p' /etc/os-release)"
fi

if [[ ${M1_M5_PATH+x} ]]; then
    m1_m5=$M1_M5_PATH
elif [[ -x /sbin/m5 ]]; then
    m1_m5=/sbin/m5
else
    m1_m5=$(command -v m5 2>/dev/null || true)
fi
if [[ -n $m1_m5 && -f $m1_m5 && -x $m1_m5 ]]; then
    m1_check m5_utility PASS "$m1_m5"
else
    m1_check m5_utility FAIL 'No executable m5 utility at the selected path.'
fi

if [[ -d $m1_root ]]; then
    m1_check parsec_root PASS "$m1_root"
else
    m1_check parsec_root FAIL "$m1_root"
    for m1_search_root in /home /opt /root; do
        [[ -d $m1_search_root ]] || continue
        while IFS= read -r m1_candidate; do
            m1_info alternative_parsec_marker "$m1_candidate"
        done < <(find "$m1_search_root" -maxdepth 4 -type f \
            -name .parsec_uniquefile -print 2>/dev/null | awk 'NR <= 8')
    done
fi

if [[ -r $m1_root/version && -s $m1_root/version ]]; then
    m1_version=$(head -c 256 "$m1_root/version")
    m1_version=${m1_version%%$'\n'*}
    m1_version=${m1_version%$'\r'}
    m1_info parsec_version "$m1_version"
    if [[ $m1_version =~ ^3\.0([.-]|$) ]]; then
        m1_check parsec_version PASS "$m1_version"
    else
        m1_check parsec_version FAIL "Expected the PARSEC 3.0 family; observed $m1_version"
    fi
else
    m1_check parsec_version FAIL 'Missing or empty readable version file.'
fi

for m1_required in .parsec_uniquefile env.sh; do
    if [[ -f $m1_root/$m1_required && -r $m1_root/$m1_required ]]; then
        m1_check "suite_file:$m1_required" PASS "$m1_root/$m1_required"
    else
        m1_check "suite_file:$m1_required" FAIL "$m1_root/$m1_required"
    fi
done
if [[ -f $m1_root/bin/parsecmgmt && -x $m1_root/bin/parsecmgmt ]]; then
    m1_check parsecmgmt PASS "$m1_root/bin/parsecmgmt (not executed)"
else
    m1_check parsecmgmt FAIL "$m1_root/bin/parsecmgmt"
fi

m1_static_check() {
    local name=$1 path=$2 pattern=$3
    if [[ ! -f $path || ! -r $path ]]; then
        m1_check "$name" UNKNOWN "Static source unavailable: $path"
    elif grep -Eq -- "$pattern" "$path"; then
        m1_check "$name" PASS "$path"
    else
        m1_check "$name" FAIL "Expected static marker absent in $path"
    fi
}
m1_static_check hooks_build_flag "$m1_root/config/gcc-hooks.bldconf" \
    '-DENABLE_PARSEC_HOOKS([[:space:]"=]|$)'
m1_static_check m5_trigger_enabled "$m1_root/pkgs/libs/hooks/src/config.h" \
    '^[[:space:]]*#[[:space:]]*define[[:space:]]+ENABLE_M5_TRIGGER[[:space:]]+1([[:space:]]|$)'
m1_static_check work_begin_source "$m1_root/pkgs/libs/hooks/src/hooks.c" \
    'm5_work_begin[[:space:]]*\('
m1_static_check work_end_source "$m1_root/pkgs/libs/hooks/src/hooks.c" \
    'm5_work_end[[:space:]]*\('

for m1_spec in apps:blackscholes:in_4K.txt kernels:canneal:100000.nets \
    apps:freqmine:kosarak_250k.dat kernels:streamcluster:generated; do
    IFS=: read -r m1_group m1_bench m1_member <<< "$m1_spec"
    m1_package=$m1_root/pkgs/$m1_group/$m1_bench
    m1_binary=$m1_package/inst/amd64-linux.gcc-hooks/bin/$m1_bench
    m1_runconf=$m1_package/parsec/simsmall.runconf
    if [[ -f $m1_binary && -x $m1_binary && -s $m1_binary ]]; then
        m1_check "$m1_bench:binary" PASS "$m1_binary"
        m1_symbols=''
        if command -v nm >/dev/null 2>&1; then
            m1_symbols=$(nm "$m1_binary" 2>/dev/null | awk \
                '$NF ~ /^(__parsec_roi_(begin|end)|m5_work_(begin|end)(_addr)?)$/ {print $NF}' | sort -u) || true
        elif command -v readelf >/dev/null 2>&1; then
            m1_symbols=$(readelf --wide --syms "$m1_binary" 2>/dev/null | awk \
                '$NF ~ /^(__parsec_roi_(begin|end)|m5_work_(begin|end)(_addr)?)$/ {print $NF}' | sort -u) || true
        fi
        m1_info "$m1_bench:roi_symbols" "${m1_symbols:-none reported}"
        if [[ $m1_symbols == *__parsec_roi_begin* && $m1_symbols == *__parsec_roi_end* ]]; then
            m1_check "$m1_bench:roi_symbol_evidence" PASS 'ROI symbol references present; execution unverified.'
        else
            m1_check "$m1_bench:roi_symbol_evidence" UNKNOWN 'No complete symbol evidence; tools may be absent or binary stripped.'
        fi
    else
        m1_check "$m1_bench:binary" FAIL "$m1_binary"
        if [[ -d $m1_package/inst ]]; then
            while IFS= read -r m1_candidate; do
                m1_info "$m1_bench:alternative_binary" "$m1_candidate"
            done < <(find "$m1_package/inst" -maxdepth 4 -type f \
                -path "*gcc-hooks/bin/$m1_bench" -print 2>/dev/null | awk 'NR <= 8')
        fi
    fi
    if [[ -f $m1_runconf && -r $m1_runconf && -s $m1_runconf ]]; then
        m1_check "$m1_bench:simsmall_runconf" PASS "$m1_runconf"
        m1_info "$m1_bench:runconf_values" "$(awk \
            '/^[[:space:]]*(run_exec|run_args|export[[:space:]]+OMP_NUM_THREADS)[[:space:]]*=/' "$m1_runconf")"
    else
        m1_check "$m1_bench:simsmall_runconf" FAIL "$m1_runconf"
    fi
    if [[ $m1_member == generated ]]; then
        # Read quoted arguments as data; never source or evaluate the runconf.
        m1_args=$(sed -n 's/^[[:space:]]*run_args="\([^"]*\)".*/\1/p' "$m1_runconf" 2>/dev/null) || true
        if awk -v args="$m1_args" 'BEGIN {
            n=split(args,a,/ +/);
            exit !(n==9 && a[4] ~ /^[0-9]+$/ && a[4]+0>0 && a[7]=="none")
        }'; then
            m1_check "$m1_bench:simsmall_input" PASS 'Positive generated-point count with infile=none; external input tar not required.'
        else
            m1_check "$m1_bench:simsmall_input" FAIL 'Expected generated-input simsmall configuration was not found.'
        fi
    else
        m1_archive=$m1_package/inputs/input_simsmall.tar
        if [[ -f $m1_archive && -r $m1_archive && -s $m1_archive ]] && \
            tar -tf "$m1_archive" 2>/dev/null | awk -v expected="$m1_member" \
                '{name=$0; sub(/^(\.\/)+/,"",name); if(name==expected) found=1} END {exit !found}'; then
            m1_check "$m1_bench:simsmall_input" PASS "$m1_archive contains $m1_member (listed only)."
        else
            m1_check "$m1_bench:simsmall_input" FAIL "Missing/unreadable archive or required member: $m1_archive : $m1_member"
        fi
    fi
done

m1_info pass_scope 'PASS covers required file inventory and any available static checks; guest benchmark execution and ROI events remain unverified.'
