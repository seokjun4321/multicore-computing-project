#!/usr/bin/env python3
"""Show temporary architecture choices, then optionally boot and inspect PARSEC."""

import argparse
from collections import Counter
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
BENCHMARKS = ("blackscholes", "canneal", "freqmine", "streamcluster")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def quantity(value, units):
    for unit, multiplier in sorted(units.items(), key=lambda item: len(item[0]), reverse=True):
        if isinstance(value, str) and value.endswith(unit):
            amount = float(value[:-len(unit)])
            if math.isfinite(amount) and amount >= 0:
                return amount * multiplier
    raise ValueError("Unsupported quantity in boot profile: {}".format(value))


def walk_objects(value, path="root"):
    if isinstance(value, dict):
        if isinstance(value.get("type"), str):
            yield path, value
        for key, child in value.items():
            yield from walk_objects(child, path + "." + key)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_objects(child, "{}[{}]".format(path, index))


def actual_configuration(path, profile):
    config = read_json(path)
    objects = list(walk_objects(config))
    cpus = [(name, obj) for name, obj in objects if obj["type"] == "X86KvmCPU"]
    memories = [(name, obj) for name, obj in objects if obj["type"] == "SimpleMemory"]
    caches = [(name, obj) for name, obj in objects if obj["type"] == "RubyCache"]
    clocks = [(name, obj) for name, obj in objects if obj["type"] == "SrcClockDomain"]
    hardware = profile["hardware"]
    errors = []
    if len(cpus) != hardware["cores"]:
        errors.append("Actual KVM core count differs from the disclosed profile")
    if any(obj.get("usePerf") is not False or obj.get("numThreads") != 1 for _, obj in cpus):
        errors.append("Actual KVM perf/thread settings differ from the disclosed profile")
    if len(memories) != 1:
        errors.append("Expected one SimpleMemory object")
    board = config.get("board", {})
    if board.get("cache_line_size") != hardware["cache_line_bytes"]:
        errors.append("Actual cache-line size differs from the disclosed profile")
    size_units = {"B": 1, "KiB": 1024, "MiB": 1024 ** 2, "GiB": 1024 ** 3}
    selected_cache = hardware["cache"]
    expected_caches = Counter([
        (int(quantity(selected_cache["l1i_size"], size_units)), selected_cache["l1i_assoc"]),
        (int(quantity(selected_cache["l1d_size"], size_units)), selected_cache["l1d_assoc"]),
    ])
    expected_caches.update([(int(quantity(selected_cache["l2_size"], size_units)),
                             selected_cache["l2_assoc"])] * selected_cache["num_l2_banks"])
    actual_caches = Counter((obj.get("size"), obj.get("assoc")) for _, obj in caches)
    if actual_caches != expected_caches:
        errors.append("Actual Ruby cache sizes/associativities differ from the inventory profile")
    # Pinned gem5 JSON uses exclusive range ends and a default 1 ps tick.
    selected_memory = hardware["memory"]
    timing_units = {"ps": 1, "ns": 1000, "us": 10 ** 6, "ms": 10 ** 9, "s": 10 ** 12}
    memory_bytes = int(quantity(selected_memory["size"], size_units))
    bandwidth_bytes_per_second = quantity(selected_memory["bandwidth"],
                                         {unit + "/s": factor for unit, factor in size_units.items()})
    if bandwidth_bytes_per_second <= 0:
        raise ValueError("Memory bandwidth must be positive")
    expected_memory = {"range": "0:{}".format(memory_bytes),
                       "latency": round(quantity(selected_memory["latency"], timing_units)),
                       "latency_var": round(quantity(selected_memory["latency_var"], timing_units)),
                       "bandwidth": "{:.6f}".format(round(10 ** 12 / bandwidth_bytes_per_second))}
    if memories and any(memories[0][1].get(key) != value for key, value in expected_memory.items()):
        errors.append("Actual SimpleMemory range/timing/bandwidth differs from the inventory profile")
    clock_hz = quantity(hardware["clock"], {"Hz": 1, "kHz": 1000, "MHz": 10 ** 6, "GHz": 10 ** 9})
    if clock_hz <= 0:
        raise ValueError("Board clock must be positive")
    board_clock = next((obj for name, obj in clocks if name == "root.board.clk_domain"), {})
    if board_clock.get("clock") != [round(10 ** 12 / clock_hz)]:
        errors.append("Actual board clock differs from the inventory profile")
    if config.get("sim_quantum") != 10 ** 9:
        errors.append("Unexpected stdlib KVM simulation quantum")
    return {
        "cpus": [{"path": name, "type": obj["type"], "numThreads": obj.get("numThreads"),
                  "usePerf": obj.get("usePerf"), "eventq_index": obj.get("eventq_index")}
                 for name, obj in cpus],
        "cache_line_bytes": board.get("cache_line_size"),
        "ruby_caches": [{"path": name, "size_bytes": obj.get("size"), "assoc": obj.get("assoc")}
                        for name, obj in caches],
        "memory": [{"path": name, "type": obj["type"], "range": obj.get("range"),
                    "latency": obj.get("latency"), "latency_var": obj.get("latency_var"),
                    "bandwidth": obj.get("bandwidth")} for name, obj in memories],
        "clock_domains": [{"path": name, "clock": obj.get("clock")} for name, obj in clocks],
        "sim_quantum_ticks": config.get("sim_quantum"),
        "serialization_note": "Memory timing/range and clock fields above are raw gem5 JSON values; keep config.json/config.ini for their exact representation.",
    }, errors


def inspect_console(path):
    checks, info, status, error_count = [], [], None, None
    began = ended = False
    roi_runtime_verified = None
    with path.open(encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            line = raw.replace("\r", "").rstrip("\n")
            if line == "INVENTORY_INVENTORY_BEGIN":
                began = True
            elif line == "INVENTORY_INVENTORY_END":
                ended = True
            elif began and line.startswith("INVENTORY_CHECK\t"):
                parts = line.split("\t", 3)
                if len(parts) == 4:
                    checks.append({"name": parts[1], "status": parts[2], "detail": parts[3]})
            elif began and line.startswith("INVENTORY_INFO\t"):
                parts = line.split("\t", 2)
                if len(parts) == 3:
                    info.append({"name": parts[1], "value": parts[2]})
            elif began and line.startswith("INVENTORY_INVENTORY_STATUS="):
                status = line.partition("=")[2]
            elif began and line.startswith("INVENTORY_INVENTORY_ERROR_COUNT="):
                value = line.partition("=")[2]
                error_count = int(value) if value.isdigit() else None
            elif began and line.startswith("ROI_RUNTIME_VERIFIED="):
                roi_runtime_verified = line.partition("=")[2]
    return {"console": str(path), "began": began, "ended": ended, "status": status,
            "error_count": error_count, "checks": checks, "info": info,
            "roi_runtime_verified": roi_runtime_verified}


def inventory_errors(inventory):
    if inventory is None:
        return ["Expected exactly one console containing the guest inventory"]
    errors = []
    if not (inventory["ended"] and inventory["status"] == "PASS"
            and inventory["error_count"] == 0 and inventory["roi_runtime_verified"] == "NO"):
        errors.append("Guest inventory did not pass or finish completely")
    required = {"m5_utility", "parsec_root", "parsec_version", "suite_file:.parsec_uniquefile",
                "suite_file:env.sh", "parsecmgmt"}
    required.update(bench + ":" + suffix for bench in BENCHMARKS
                    for suffix in ("binary", "simsmall_runconf", "simsmall_input"))
    optional_unknown = {"hooks_build_flag", "m5_trigger_enabled", "work_begin_source", "work_end_source"}
    optional_unknown.update(bench + ":roi_symbol_evidence" for bench in BENCHMARKS)
    for name in sorted(required):
        statuses = [item["status"] for item in inventory["checks"] if item["name"] == name]
        if statuses != ["PASS"]:
            errors.append("Required guest check did not pass exactly once: " + name)
    for item in inventory["checks"]:
        if item["status"] == "UNKNOWN" and item["name"] in optional_unknown:
            continue
        if item["status"] != "PASS":
            errors.append("Guest check failed or returned an unexpected status: " + item["name"])
    return errors


def stop_child(process):
    if process.poll() is not None:
        return
    for sig, limit in ((signal.SIGINT, 10), (signal.SIGTERM, 5), (signal.SIGKILL, 5)):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=limit)
            return
        except subprocess.TimeoutExpired:
            pass


def display_updates(path, positions, prefixes=None):
    if not path.is_file():
        return
    with path.open("rb") as handle:
        handle.seek(positions.get(path, 0))
        for raw in handle:
            # Wait for a complete line so split console markers are not lost.
            if not raw.endswith(b"\n"):
                break
            positions[path] = handle.tell()
            line = raw.decode("utf-8", errors="replace").replace("\r", "")
            if prefixes is None or line.startswith(prefixes):
                print(line, end="", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Actually start the disclosed boot-only simulation")
    parser.add_argument("--profile", type=Path, default=ROOT / "configs/boot-inventory.json")
    parser.add_argument("--gem5", type=Path, default=ROOT / "external/gem5/build/X86/gem5.opt")
    parser.add_argument("--outdir", type=Path, help="New, not-yet-existing output directory")
    parser.add_argument("--timeout-seconds", type=int, default=900, help="Host wall-time limit, not a simulated CPU parameter")
    args = parser.parse_args()
    profile_path = args.profile.expanduser().resolve()
    profile = read_json(profile_path)
    if profile.get("purpose") != "configure_boot_inventory_only" or args.timeout_seconds <= 0:
        parser.error("Expected a boot inventory-only profile and a positive timeout")
    hardware = profile["hardware"]
    print("ARCHITECTURE PARAMETER STAGE: temporary boot/inspection settings.", flush=True)
    print(json.dumps(hardware, indent=2, ensure_ascii=False), flush=True)
    print("KVM usePerf=False; no benchmark, O3 switch or ROI measurement.", flush=True)
    if not args.run:
        print("PLAN ONLY. No simulation or output directory created. Add --run to execute.")
        return 0
    gem5 = args.gem5.expanduser().resolve()
    config = ROOT / "configs/configure_boot_inventory.py"
    guest = ROOT / profile["execution"]["guest_script"]
    if not gem5.is_file() or not os.access(gem5, os.X_OK):
        parser.error("gem5 executable missing or not executable: {}".format(gem5))
    if not os.access("/dev/kvm", os.R_OK | os.W_OK):
        parser.error("This boot profile needs current /dev/kvm read/write access")
    for path in (config, guest, ROOT / profile["execution"]["resource_lock"]):
        if not path.is_file():
            parser.error("Required input missing: {}".format(path))
    if args.outdir:
        output = args.outdir.expanduser().resolve()
        output.mkdir(parents=True, exist_ok=False)
    else:
        (ROOT / "results").mkdir(exist_ok=True)
        output = Path(tempfile.mkdtemp(prefix="boot-inventory-", dir=str(ROOT / "results")))
    command = [str(gem5), "--outdir=" + str(output), "--json-config=config.json",
               "--dump-config=config.ini", str(config), "--profile", str(profile_path)]
    write_json(output / "host_run.json", {
        "schema_version": 1, "purpose": profile["purpose"], "command": command,
        "started_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "host_timeout_seconds": args.timeout_seconds,
        "input_sha256": {str(path.relative_to(ROOT)) if ROOT in path.parents else str(path):
                         hashlib.sha256(path.read_bytes()).hexdigest()
                         for path in (profile_path, config, guest)},
        "statistics_purpose": "Boot/inventory diagnostic only; not project performance/power data.",
    })
    print("BOOT_RESULTS_DIR={}".format(output), flush=True)
    print("GEM5_LOG={}".format(output / "gem5.log"), flush=True)
    started, last_message = time.monotonic(), time.monotonic()
    positions, stop_reason = {}, None
    with (output / "gem5.log").open("w", encoding="utf-8") as logfile:
        process = subprocess.Popen(command, cwd=str(ROOT), stdout=logfile,
                                   stderr=subprocess.STDOUT, start_new_session=True)
        try:
            while process.poll() is None:
                display_updates(output / "gem5.log", positions)
                for console in output.rglob("*.device"):
                    display_updates(console, positions, ("INVENTORY_", "ROI_RUNTIME_VERIFIED="))
                now = time.monotonic()
                if now - started > args.timeout_seconds:
                    stop_reason = "host_timeout"
                    stop_child(process)
                    break
                if now - last_message >= 10:
                    print("BOOT_RUNNING host_elapsed_seconds={:.0f}".format(now - started), flush=True)
                    last_message = now
                time.sleep(0.5)
        except KeyboardInterrupt:
            stop_reason = "user_interrupt"
            stop_child(process)
        finally:
            if process.poll() is None:
                stop_child(process)
        returncode = process.wait()
    display_updates(output / "gem5.log", positions)
    for console in output.rglob("*.device"):
        display_updates(console, positions, ("INVENTORY_", "ROI_RUNTIME_VERIFIED="))
    errors = []
    if stop_reason:
        errors.append(stop_reason)
    if returncode != 0:
        errors.append("gem5 process returned {}".format(returncode))
    exit_record, actual = None, None
    try:
        exit_record = read_json(output / "inventory-exit.json")
        if exit_record.get("exit_event") != "EXIT" or exit_record.get("code") != 0:
            errors.append("Simulation did not finish with a normal m5 exit")
    except (OSError, ValueError) as error:
        errors.append("No valid simulator exit record: {}".format(error))
    inventories = [inspect_console(path) for path in sorted(output.rglob("*.device"))]
    inventories = [record for record in inventories if record["began"]]
    inventory = inventories[0] if len(inventories) == 1 else None
    errors.extend(inventory_errors(inventory))
    try:
        actual, config_errors = actual_configuration(output / "config.json", profile)
        errors.extend(config_errors)
    except (OSError, ValueError, TypeError, KeyError) as error:
        errors.append("Could not inspect generated config.json: {}".format(error))
    summary = {"schema_version": 1, "purpose": profile["purpose"],
               "status": "FAIL" if errors else "PASS", "errors": errors,
               "gem5_returncode": returncode, "exit": exit_record,
               "inventory": inventory, "actual_configuration": actual,
               "host_elapsed_seconds": time.monotonic() - started,
               "roi_execution_verified": False, "project_metrics_valid": False,
               "output_directory": str(output)}
    write_json(output / "inventory-summary.json", summary)
    print("boot-inventory={}".format(summary["status"]))
    print("BOOT_SUMMARY={}".format(output / "inventory-summary.json"))
    print("ROI_EXECUTION_VERIFIED=NO; PROJECT_METRICS_VALID=NO")
    for error in errors:
        print("CHECK_FAILED: " + error)
    return 1 if errors else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("ERROR: {}".format(error), file=sys.stderr)
        sys.exit(1)
