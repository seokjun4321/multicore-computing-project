#!/bin/bash
# Inspect the guest's PARSEC files without running or changing the benchmarks.
# INVENTORY_PARSEC_ROOT and INVENTORY_M5_PATH support isolated fixture tests only.
set -u
set -o pipefail
export LC_ALL=C

printf 'INVENTORY_INVENTORY_BEGIN\n'
inventory_errors=0
inventory_root=${INVENTORY_PARSEC_ROOT:-/home/gem5/parsec-benchmark}
inventory_m5=''

inventory_clean() {
    local value=${1-}
    value=${value//$'\t'/ }
    value=${value//$'\r'/ }
    value=${value//$'\n'/ }
    printf '%s' "${value:0:2048}"
}

inventory_info() {
    printf 'INVENTORY_INFO\t%s\t%s\n' "$1" "$(inventory_clean "${2-}")"
}

inventory_check() {
    printf 'INVENTORY_CHECK\t%s\t%s\t%s\n' "$1" "$2" "$(inventory_clean "${3-}")"
    if [[ $2 == FAIL ]]; then
        inventory_errors=$((inventory_errors + 1))
    fi
}

inventory_finish() {
    local shell_status=$1 inventory_status=PASS return_status=0
    trap - EXIT
    if (( shell_status != 0 )); then
        inventory_check inventory_script FAIL "shell_status=$shell_status"
    fi
    if (( inventory_errors != 0 )); then
        inventory_status=FAIL
        return_status=1
    fi
    printf 'INVENTORY_INVENTORY_STATUS=%s\n' "$inventory_status"
    printf 'INVENTORY_INVENTORY_ERROR_COUNT=%s\n' "$inventory_errors"
    printf 'ROI_RUNTIME_VERIFIED=NO\nINVENTORY_INVENTORY_END\n'
    # Let serial output drain before requesting the simulator's exit event.
    sleep 5
    if [[ -n $inventory_m5 && -x $inventory_m5 ]]; then
        "$inventory_m5" exit || return_status=1
    else
        return_status=1
    fi
    exit "$return_status"
}
trap 'inventory_finish "$?"' EXIT

inventory_info scope 'Required-file inventory and static ROI evidence only; no benchmark execution.'
inventory_info parsec_root "$inventory_root"
inventory_info guest_kernel "$(uname -sr 2>/dev/null || true)"
if [[ -r /etc/os-release ]]; then
    inventory_info guest_os "$(sed -n '/^PRETTY_NAME=/p' /etc/os-release)"
fi

if [[ ${INVENTORY_M5_PATH+x} ]]; then
    inventory_m5=$INVENTORY_M5_PATH
elif [[ -x /sbin/m5 ]]; then
    inventory_m5=/sbin/m5
else
    inventory_m5=$(command -v m5 2>/dev/null || true)
fi
if [[ -n $inventory_m5 && -f $inventory_m5 && -x $inventory_m5 ]]; then
    inventory_check m5_utility PASS "$inventory_m5"
else
    inventory_check m5_utility FAIL 'No executable m5 utility at the selected path.'
fi

if [[ -d $inventory_root ]]; then
    inventory_check parsec_root PASS "$inventory_root"
else
    inventory_check parsec_root FAIL "$inventory_root"
    for inventory_search_root in /home /opt /root; do
        [[ -d $inventory_search_root ]] || continue
        while IFS= read -r inventory_candidate; do
            inventory_info alternative_parsec_marker "$inventory_candidate"
        done < <(find "$inventory_search_root" -maxdepth 4 -type f \
            -name .parsec_uniquefile -print 2>/dev/null | awk 'NR <= 8')
    done
fi

if [[ -r $inventory_root/version && -s $inventory_root/version ]]; then
    inventory_version=$(head -c 256 "$inventory_root/version")
    inventory_version=${inventory_version%%$'\n'*}
    inventory_version=${inventory_version%$'\r'}
    inventory_info parsec_version "$inventory_version"
    if [[ $inventory_version =~ ^3\.0([.-]|$) ]]; then
        inventory_check parsec_version PASS "$inventory_version"
    else
        inventory_check parsec_version FAIL "Expected the PARSEC 3.0 family; observed $inventory_version"
    fi
else
    inventory_check parsec_version FAIL 'Missing or empty readable version file.'
fi

for inventory_required in .parsec_uniquefile env.sh; do
    if [[ -f $inventory_root/$inventory_required && -r $inventory_root/$inventory_required ]]; then
        inventory_check "suite_file:$inventory_required" PASS "$inventory_root/$inventory_required"
    else
        inventory_check "suite_file:$inventory_required" FAIL "$inventory_root/$inventory_required"
    fi
done
if [[ -f $inventory_root/bin/parsecmgmt && -x $inventory_root/bin/parsecmgmt ]]; then
    inventory_check parsecmgmt PASS "$inventory_root/bin/parsecmgmt (not executed)"
else
    inventory_check parsecmgmt FAIL "$inventory_root/bin/parsecmgmt"
fi

inventory_static_check() {
    local name=$1 path=$2 pattern=$3
    if [[ ! -f $path || ! -r $path ]]; then
        inventory_check "$name" UNKNOWN "Static source unavailable: $path"
    elif grep -Eq -- "$pattern" "$path"; then
        inventory_check "$name" PASS "$path"
    else
        inventory_check "$name" FAIL "Expected static marker absent in $path"
    fi
}
inventory_static_check hooks_build_flag "$inventory_root/config/gcc-hooks.bldconf" \
    '-DENABLE_PARSEC_HOOKS([[:space:]"=]|$)'
inventory_static_check m5_trigger_enabled "$inventory_root/pkgs/libs/hooks/src/config.h" \
    '^[[:space:]]*#[[:space:]]*define[[:space:]]+ENABLE_M5_TRIGGER[[:space:]]+1([[:space:]]|$)'
inventory_static_check work_begin_source "$inventory_root/pkgs/libs/hooks/src/hooks.c" \
    'm5_work_begin[[:space:]]*\('
inventory_static_check work_end_source "$inventory_root/pkgs/libs/hooks/src/hooks.c" \
    'm5_work_end[[:space:]]*\('

for inventory_spec in apps:blackscholes:in_4K.txt kernels:canneal:100000.nets \
    apps:freqmine:kosarak_250k.dat kernels:streamcluster:generated; do
    IFS=: read -r inventory_group inventory_bench inventory_member <<< "$inventory_spec"
    inventory_package=$inventory_root/pkgs/$inventory_group/$inventory_bench
    inventory_binary=$inventory_package/inst/amd64-linux.gcc-hooks/bin/$inventory_bench
    inventory_runconf=$inventory_package/parsec/simsmall.runconf
    if [[ -f $inventory_binary && -x $inventory_binary && -s $inventory_binary ]]; then
        inventory_check "$inventory_bench:binary" PASS "$inventory_binary"
        inventory_symbols=''
        if command -v nm >/dev/null 2>&1; then
            inventory_symbols=$(nm "$inventory_binary" 2>/dev/null | awk \
                '$NF ~ /^(__parsec_roi_(begin|end)|m5_work_(begin|end)(_addr)?)$/ {print $NF}' | sort -u) || true
        elif command -v readelf >/dev/null 2>&1; then
            inventory_symbols=$(readelf --wide --syms "$inventory_binary" 2>/dev/null | awk \
                '$NF ~ /^(__parsec_roi_(begin|end)|m5_work_(begin|end)(_addr)?)$/ {print $NF}' | sort -u) || true
        fi
        inventory_info "$inventory_bench:roi_symbols" "${inventory_symbols:-none reported}"
        if [[ $inventory_symbols == *__parsec_roi_begin* && $inventory_symbols == *__parsec_roi_end* ]]; then
            inventory_check "$inventory_bench:roi_symbol_evidence" PASS 'ROI symbol references present; execution unverified.'
        else
            inventory_check "$inventory_bench:roi_symbol_evidence" UNKNOWN 'No complete symbol evidence; tools may be absent or binary stripped.'
        fi
    else
        inventory_check "$inventory_bench:binary" FAIL "$inventory_binary"
        if [[ -d $inventory_package/inst ]]; then
            while IFS= read -r inventory_candidate; do
                inventory_info "$inventory_bench:alternative_binary" "$inventory_candidate"
            done < <(find "$inventory_package/inst" -maxdepth 4 -type f \
                -path "*gcc-hooks/bin/$inventory_bench" -print 2>/dev/null | awk 'NR <= 8')
        fi
    fi
    if [[ -f $inventory_runconf && -r $inventory_runconf && -s $inventory_runconf ]]; then
        inventory_check "$inventory_bench:simsmall_runconf" PASS "$inventory_runconf"
        inventory_info "$inventory_bench:runconf_values" "$(awk \
            '/^[[:space:]]*(run_exec|run_args|export[[:space:]]+OMP_NUM_THREADS)[[:space:]]*=/' "$inventory_runconf")"
    else
        inventory_check "$inventory_bench:simsmall_runconf" FAIL "$inventory_runconf"
    fi
    if [[ $inventory_member == generated ]]; then
        # Read quoted arguments as data; never source or evaluate the runconf.
        inventory_args=$(sed -n 's/^[[:space:]]*run_args="\([^"]*\)".*/\1/p' "$inventory_runconf" 2>/dev/null) || true
        if awk -v args="$inventory_args" 'BEGIN {
            n=split(args,a,/ +/);
            exit !(n==9 && a[4] ~ /^[0-9]+$/ && a[4]+0>0 && a[7]=="none")
        }'; then
            inventory_check "$inventory_bench:simsmall_input" PASS 'Positive generated-point count with infile=none; external input tar not required.'
        else
            inventory_check "$inventory_bench:simsmall_input" FAIL 'Expected generated-input simsmall configuration was not found.'
        fi
    else
        inventory_archive=$inventory_package/inputs/input_simsmall.tar
        if [[ -f $inventory_archive && -r $inventory_archive && -s $inventory_archive ]] && \
            tar -tf "$inventory_archive" 2>/dev/null | awk -v expected="$inventory_member" \
                '{name=$0; sub(/^(\.\/)+/,"",name); if(name==expected) found=1} END {exit !found}'; then
            inventory_check "$inventory_bench:simsmall_input" PASS "$inventory_archive contains $inventory_member (listed only)."
        else
            inventory_check "$inventory_bench:simsmall_input" FAIL "Missing/unreadable archive or required member: $inventory_archive : $inventory_member"
        fi
    fi
done

inventory_info pass_scope 'PASS covers required file inventory and any available static checks; guest benchmark execution and ROI events remain unverified.'
