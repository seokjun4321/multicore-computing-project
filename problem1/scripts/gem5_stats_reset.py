#!/usr/bin/env python3
"""Build provenance and runtime checks for the pinned SimpleNetwork reset fix.

No architecture parameter is changed. The default command only shows the plan.
"""

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from gem5_measurement_contract import (
    GEM5_COMMIT, ROOT, read_json, read_stat_blocks, require, select_roi_stats,
    sha256, stat_number, validate_events, write_json,
)
from run_boot_inventory import stop_child


SOURCE = "src/mem/ruby/network/simple/Switch.cc"
PATCH = ROOT / "patches/gem5-simple-network-stats-reset.patch"
MANIFEST = ROOT / "external/gem5-stats-reset-build.json"
ORIGINAL_SHA256 = "d330d0c029c9fff526ac2c94be8a543cac29e8fd72af780fbba5725acf03cd6c"
PATCHED_SHA256 = "40beeecaf0c10fe38e2d881a3a8916084f2bfbacf9d6495c7d475c5999d2accd"
PATCH_SHA256 = "3ac8f4425167796b8e29680e020c19e98c7b7f6c59edc817021acc27e83468c3"
NETWORK = "board.cache_hierarchy.ruby_system.network"


def git(tree, *arguments):
    result = subprocess.run(["git", "-C", str(tree), *arguments], check=False,
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    require(result.returncode == 0, "Git check failed: " + result.stderr.strip())
    return result.stdout.strip()


def check_source(tree):
    require(git(tree, "rev-parse", "HEAD") == GEM5_COMMIT,
            "Unexpected gem5 source revision")
    require(sha256(PATCH) == PATCH_SHA256, "Project patch fingerprint differs")
    current = sha256(tree / SOURCE)
    require(current in (ORIGINAL_SHA256, PATCHED_SHA256),
            "Switch.cc is neither the pinned original nor the exact reset fix")
    changed = set(git(tree, "diff", "HEAD", "--name-only").splitlines())
    require(changed <= {SOURCE}, "Other tracked gem5 changes need review: " + ", ".join(sorted(changed - {SOURCE})))
    return current


def verify_build_manifest(gem5):
    """Verify the local builder's source/patch/binary evidence before a new run."""
    tree = ROOT / "external/gem5"
    require(check_source(tree) == PATCHED_SHA256,
            "Apply and rebuild the SimpleNetwork statistics reset fix first")
    record = read_json(MANIFEST)
    expected = {"schema_version": 1, "status": "BUILT", "gem5_source_head": GEM5_COMMIT,
                "patch_sha256": PATCH_SHA256, "patched_source_sha256": PATCHED_SHA256}
    require(all(record.get(k) == v for k, v in expected.items()),
            "Statistics-reset build manifest differs from the required fix")
    require(record.get("gem5_binary_sha256") == sha256(gem5),
            "gem5 binary changed since the recorded reset-fix build; rebuild")
    return record


def verify_network_reset(stats_path, event_record, config_path):
    """Prove reset at WORKBEGIN using dumps at the same tick, then ROI totals.

    Throttle totals are unconditional scalar stats (including zeros), so missing
    fields are errors. Only nozero aggregate formulas may be absent when zero.
    These forwarding totals are not automatically McPAT flit/router accesses.
    """
    begin, end = validate_events(event_record)
    blocks = read_stat_blocks(stats_path)
    before, after = [], []
    for index, (values, raw) in enumerate(blocks):
        if stat_number(values, "finalTick", integer=True) == begin:
            elapsed = stat_number(values, "simTicks", integer=True)
            (after if elapsed == 0 else before).append((index, values, raw))
    require(len(before) == len(after) == 1,
            "Need unique WORKBEGIN dumps immediately before and after reset")
    roi_metrics, _ = select_roi_stats(stats_path, event_record)
    roi_index = roi_metrics["statistics_dump_index"]
    require(before[0][0] < after[0][0] < roi_index,
            "Network reset probe dumps are not before the selected ROI dump")
    require(event_record["events"][1].get("network_reset_probe") == "before_and_after",
            "Event record does not identify the network reset probe")
    config = read_json(config_path)
    network = config["board"]["cache_hierarchy"]["ruby_system"]["network"]
    require(network["type"] == "SimpleNetwork", "Only the pinned SimpleNetwork is supported")
    expected_throttles = len(network["ext_links"]) + len(network["int_links"])
    pattern = re.compile(re.escape(NETWORK) + r"\.routers\d+\.throttle\d+\.total_msg_count$")
    names = sorted(key[:-len("total_msg_count")] for key in before[0][1] if pattern.fullmatch(key))
    require(len(names) == expected_throttles and expected_throttles > 0,
            "Throttle count differs from the instantiated outgoing links")
    totals = {}
    for label, values in (("before", before[0][1]), ("after", after[0][1]),
                          ("roi", blocks[roi_index][0])):
        found = {key[:-len("total_msg_count")] for key in values if pattern.fullmatch(key)}
        require(found == set(names), "Throttle scalar set changed in " + label + " dump")
        sums = {}
        for suffix in ("total_msg_count", "total_msg_bytes", "total_data_msg_bytes"):
            numbers = [stat_number(values, name + suffix, integer=True) for name in names]
            require(all(number >= 0 for number in numbers), "Negative throttle counter")
            if label == "after":
                require(all(number == 0 for number in numbers),
                        "SimpleNetwork child statistics did not reset: " + suffix)
            sums[suffix] = sum(numbers)
        for prefix, suffix in ((NETWORK + ".msg_count.", "total_msg_count"),
                               (NETWORK + ".msg_byte.", "total_msg_bytes")):
            keys = [key for key in values if key.startswith(prefix)]
            # Source-pinned Formula fields use nozero, unlike throttle scalars.
            aggregate = sum(stat_number(values, key, integer=True) for key in keys)
            require(aggregate == sums[suffix], "Network aggregate/throttle mismatch: " + label)
        control_bytes = network["control_msg_size"]
        require(sums["total_data_msg_bytes"] == sums["total_msg_bytes"] - control_bytes * sums["total_msg_count"],
                "Forwarded control/data byte accounting mismatch: " + label)
        totals[label] = sums
    require(totals["before"]["total_msg_count"] > 0,
            "Reset probe had no prior traffic; it does not demonstrate clearing activity")
    require(totals["roi"]["total_msg_count"] > 0, "ROI network activity was not observed")
    return {
        "schema_version": 1, "status": "PASS", "network_roi_activity_valid": True,
        "scope": "SimpleNetwork forwarding counters only, not a validated McPAT NoC mapping",
        "reset_tick": begin, "roi_end_tick": end, "throttle_count": len(names),
        "before_dump_index": before[0][0], "after_dump_index": after[0][0],
        "roi_dump_index": roi_index, "totals": totals,
        "probe_dump_sha256": {label: hashlib.sha256(item[2].encode()).hexdigest()
                              for label, item in (("before", before[0]), ("after", after[0]))},
        "nozero_policy": "Only source-pinned aggregate Formula fields may be omitted as zero; every throttle scalar is required.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply-and-build", action="store_true")
    parser.add_argument("--jobs", type=int, default=2, help="Host build workers, not simulated cores")
    args = parser.parse_args(argv)
    require(1 <= args.jobs <= 8, "Use 1 through 8 host build workers")
    tree = ROOT / "external/gem5"
    executable = tree / "build/X86/gem5.opt"
    print("STATISTICS RESET FIX ONLY: no CPU/cache/memory/clock parameter changes.")
    print("Pinned source: " + GEM5_COMMIT)
    print("Patch: " + str(PATCH))
    print("Build command: scons build/X86/gem5.opt -j{}".format(args.jobs))
    if not args.apply_and_build:
        print("PLAN ONLY. Add --apply-and-build to apply the one-line fix and rebuild.")
        return 0
    require(shutil.which("scons"), "scons is not available")
    current = check_source(tree)
    (ROOT / "results").mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="gem5-network-reset-build-", dir=ROOT / "results"))
    shutil.copyfile(PATCH, output / PATCH.name)
    shutil.copyfile(tree / SOURCE, output / "Switch.before.cc")
    if current == ORIGINAL_SHA256:
        git(tree, "apply", "--check", str(PATCH))
        git(tree, "apply", str(PATCH))
    require(sha256(tree / SOURCE) == PATCHED_SHA256, "Patched source fingerprint differs")
    git(tree, "apply", "--reverse", "--check", str(PATCH))
    shutil.copyfile(tree / SOURCE, output / "Switch.after.cc")
    command = ["scons", "build/X86/gem5.opt", "-j{}".format(args.jobs)]
    print("BUILD_LOG=" + str(output / "build.log"), flush=True)
    with (output / "build.log").open("x", encoding="utf-8") as logfile:
        process = subprocess.Popen(command, cwd=tree, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, errors="replace",
                                   start_new_session=True)
        try:
            for line in process.stdout:
                logfile.write(line)
                logfile.flush()
                print(line, end="", flush=True)
            returncode = process.wait()
        except KeyboardInterrupt:
            stop_child(process)
            print("Build interrupted; no successful build manifest was written.", file=sys.stderr)
            return 130
        finally:
            if process.poll() is None:
                stop_child(process)
    require(returncode == 0, "gem5 build failed; see " + str(output / "build.log"))
    require(check_source(tree) == PATCHED_SHA256, "Source changed during build")
    info = subprocess.run([str(executable), "--build-info"], check=False, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    require(info.returncode == 0 and "gem5 version 24.1.0.3" in info.stdout,
            "Built gem5 executable/version verification failed")
    (output / "build-info.txt").write_text(info.stdout, encoding="utf-8")
    record = {
        "schema_version": 1, "status": "BUILT", "gem5_source_head": GEM5_COMMIT,
        "built_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "patch_sha256": PATCH_SHA256, "patched_source_sha256": PATCHED_SHA256,
        "gem5_binary_sha256": sha256(executable), "command": command,
        "gem5_binary": str(executable), "build_result_directory": str(output),
        "architecture_parameters_changed": False,
        "validation_limit": "Build/link and hashes checked here; runtime reset must still pass the WORKBEGIN before/after probe.",
    }
    write_json(output / "build_manifest.json", record)
    temporary = MANIFEST.with_name(MANIFEST.name + ".tmp")
    write_json(temporary, record)
    os.replace(temporary, MANIFEST)
    print("GEM5_STATS_RESET_BUILD=PASS")
    print("BUILD_MANIFEST=" + str(MANIFEST))
    print(f"Next build: python3 problem1/scripts/build_shared_cache_model.py --apply-and-build --jobs {args.jobs}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("ERROR: " + str(error), file=sys.stderr)
        sys.exit(1)
