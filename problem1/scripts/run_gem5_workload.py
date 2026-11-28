#!/usr/bin/env python3
"""Disclose the workload architecture; --run executes exactly one complete O3 ROI."""

import argparse
from collections import Counter
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from gem5_measurement_contract import (
    ARCHIVED_MATRIX_PURPOSE, GEM5_COMMIT, MATRIX_PURPOSE, ROOT, THREADED_BOOT_STRATEGY, add_matrix_arguments, inspect_configuration,
    matrix_profile, project_path, read_json, render_guest_script, require, resources,
    select_roi_stats, sha256, validate_events, write_json,
)
from evidence_files import ARCHIVED_NAMES, evidence_path
from run_boot_inventory import display_updates, stop_child
from gem5_stats_reset import MANIFEST, PATCH, verify_build_manifest, verify_network_reset


# Populated by the guest/host contract; all entries must occur exactly once.
REQUIRED_GUEST_CHECKS = {
    "required_tools", "m5_utility", "parsec_root", "parsec_version",
    "benchmark_binary", "work_directory", "binary_elf", "roi_symbols",
    "runconf_contract", "input_archive", "input_member", "input_data",
    "dynamic_libraries", "hooks_library", "artifact_hashes", "benchmark_exit",
    "output_file", "output_data",
}


def inspect_guest(path, *, archived=False):
    lines = path.read_text(encoding="utf-8", errors="replace").replace("\r", "").splitlines()
    expected, other = ("M2_", "WORKLOAD_") if archived else ("WORKLOAD_", "M2_")
    require(not any(line.startswith(other) for line in lines),
            f"Guest console uses a marker outside its recorded format: {path}")
    if archived:
        lines = ["WORKLOAD_" + line[len(expected):] if line.startswith(expected) else line for line in lines]
    markers = Counter(line for line in lines if line.startswith("WORKLOAD_") and "\t" not in line)
    checks, info = [], {}
    for line in lines:
        fields = line.split("\t", 3)
        if len(fields) == 4 and fields[0] == "WORKLOAD_CHECK":
            checks.append({"name": fields[1], "status": fields[2], "detail": fields[3]})
        elif len(fields) >= 3 and fields[0] == "WORKLOAD_INFO":
            info.setdefault(fields[1], []).append("\t".join(fields[2:]))
    return {"path": str(path), "markers": dict(markers), "checks": checks, "info": info}


def guest_errors(guest, profile=None):
    if guest is None:
        return ["Expected exactly one console containing WORKLOAD_GUEST_BEGIN"]
    errors, markers = [], guest["markers"]
    for name in ("WORKLOAD_GUEST_BEGIN", "WORKLOAD_SWITCH_REQUEST=1", "WORKLOAD_BENCHMARK_EXIT_CODE=0",
                 "WORKLOAD_GUEST_ERROR_COUNT=0", "WORKLOAD_GUEST_STATUS=PASS", "WORKLOAD_GUEST_END"):
        if markers.get(name) != 1:
            errors.append("Missing or duplicate guest marker: " + name)
    for name in markers:
        if name.startswith("WORKLOAD_GUEST_STATUS=") and name != "WORKLOAD_GUEST_STATUS=PASS":
            errors.append("Guest reported failure: " + name)
        if name.startswith("WORKLOAD_BENCHMARK_EXIT_CODE=") and name != "WORKLOAD_BENCHMARK_EXIT_CODE=0":
            errors.append("Benchmark did not return zero: " + name)
    counts = Counter(item["name"] for item in guest["checks"])
    if any(count != 1 for count in counts.values()):
        errors.append("Duplicate guest check names")
    if not REQUIRED_GUEST_CHECKS or not REQUIRED_GUEST_CHECKS.issubset(counts):
        errors.append("Missing required guest checks: " + ", ".join(sorted(REQUIRED_GUEST_CHECKS - set(counts))))
    for item in guest["checks"]:
        if item["status"] != "PASS":
            errors.append("Guest check failed: " + item["name"] + ": " + item["detail"])
    matrix = profile is not None and profile["purpose"] in (MATRIX_PURPOSE, ARCHIVED_MATRIX_PURPOSE)
    benchmark = profile["workload"]["benchmark"] if matrix else "blackscholes"
    workers = str(profile["workload"]["workers"]) if matrix else "1"
    arguments = {
        "blackscholes": (workers, "in_4K.txt", "prices.txt"),
        "canneal": (workers, "10000", "2000", "100000.nets", "32"),
        "freqmine": ("kosarak_250k.dat", "220"),
        "streamcluster": ("10", "20", "32", "4096", "4096", "1000", "none", "output.txt", workers),
    }[benchmark]
    expected_info = {"worker_count": workers, "build_configuration": "gcc-hooks",
                     "input_size": "simsmall", "benchmark_argc": str(len(arguments) + 1)}
    expected_info.update({f"benchmark_argv_{i}": argument for i, argument in enumerate(arguments, 1)})
    if matrix:
        expected_info["benchmark_name"] = benchmark
        if benchmark == "freqmine":
            expected_info["OMP_NUM_THREADS"] = workers
        if profile["execution"].get("boot_strategy") == THREADED_BOOT_STRATEGY:
            expected_info["cpu_online_post_restore"] = f"0-{int(workers) - 1}"
    for name, expected in expected_info.items():
        if guest["info"].get(name) != [expected]:
            errors.append("Guest argument/metadata mismatch: " + name)
    required_hashes = ["binary:sha256", "hooks_library:sha256", "runconf:sha256", "parsec_version:sha256",
                       "output_sha256"]
    if benchmark != "streamcluster":
        required_hashes.extend(("input_archive:sha256", "input_file:sha256"))
    for name in required_hashes:
        values = guest["info"].get(name, [])
        if len(values) != 1 or not re.fullmatch(r"[0-9a-f]{64}", values[0]):
            errors.append("Missing or malformed guest artifact hash: " + name)
    return errors


def git_output(directory, *arguments):
    result = subprocess.run(["git", "-C", str(directory), *arguments], text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    require(result.returncode == 0, "Git probe failed: " + result.stderr.strip())
    return result.stdout.strip()


def current_rss_bytes(pid):
    try:
        text = Path("/proc/{}/status".format(pid)).read_text()
        match = re.search(r"^VmRSS:\s+(\d+)\s+kB$", text, flags=re.MULTILINE)
        return int(match.group(1)) * 1024 if match else 0
    except OSError:
        return 0


def run_gem5(command, output, deadline):
    started = last_message = time.monotonic()
    positions, stop_reason, peak_rss = {}, None, 0
    logfile_path = output / "gem5.log"
    print("GEM5_LOG={}".format(logfile_path), flush=True)
    with logfile_path.open("x", encoding="utf-8") as logfile:
        process = subprocess.Popen(command, cwd=str(ROOT), stdout=logfile,
                                   stderr=subprocess.STDOUT, start_new_session=True)
        try:
            while process.poll() is None:
                display_updates(logfile_path, positions)
                for console in output.glob("*.device"):
                    display_updates(console, positions, ("WORKLOAD_", "[PARSEC]", "PARSEC Benchmark Suite"))
                now = time.monotonic()
                peak_rss = max(peak_rss, current_rss_bytes(process.pid))
                if now > deadline:
                    stop_reason = "host_timeout: partial ROI is not a valid result"
                    stop_child(process)
                    break
                if now - last_message >= 30:
                    print("GEM5_RUNNING host_elapsed_seconds={:.0f} sampled_peak_rss_MiB={:.1f}".format(
                        now - started, peak_rss / 1024 ** 2), flush=True)
                    last_message = now
                time.sleep(0.5)
        except KeyboardInterrupt:
            stop_reason = "user_interrupt: partial ROI is not a valid result"
            stop_child(process)
        finally:
            if process.poll() is None:
                stop_child(process)
        returncode = process.wait()
    display_updates(logfile_path, positions)
    for console in output.glob("*.device"):
        display_updates(console, positions, ("WORKLOAD_", "[PARSEC]", "PARSEC Benchmark Suite"))
    return returncode, stop_reason, time.monotonic() - started, peak_rss


def evidence_sha256(output, paths):
    return {path.relative_to(output).as_posix(): sha256(path) for path in paths if path.is_file()}


def combine_console(output, boot_console):
    current = output / "board.pc.com_1.device"
    original = output / "board.pc.com_1.device.restore"
    if current.is_file():
        current.rename(original)
    with current.open("xb") as combined:
        with boot_console.open("rb") as source:
            shutil.copyfileobj(source, combined)
        if original.is_file():
            with original.open("rb") as source:
                shutil.copyfileobj(source, combined)
    return current, original


def run_split_boot(output, profile, guest, boot_command, restore_command, deadline):
    boot = output / "boot"
    checkpoint = boot / "checkpoint"
    boot_record_path = boot / "gem5-event-record.json"
    boot_console = boot / "console.txt"
    boot.mkdir()
    local_console = boot / "board.pc.com_1.device"
    manifest = {"schema_version": 1, "status": "FAIL", "method": THREADED_BOOT_STRATEGY,
                "cores": profile["hardware"]["cores"], "guest_script_sha256": sha256(guest),
                "boot": {"command": boot_command}, "restore": {"command": restore_command}}
    started = time.monotonic()
    peak = 0
    try:
        code, reason, elapsed, peak = run_gem5(boot_command, boot, deadline)
        if local_console.is_file():
            local_console.rename(boot_console)
        manifest["boot"].update(returncode=code, host_elapsed_seconds=elapsed,
                                sim_quantum_ticks=profile["execution"]["boot_quantum_ticks"],
                                evidence_sha256=evidence_sha256(output, (
                                    boot / "config.json", boot / "config.ini", boot / "gem5-config-check.json",
                                    boot / "gem5.log", boot_console, boot_record_path, boot / "gem5-events.jsonl",
                                    boot / "gem5-request.json", *boot.glob("readfile_*"),
                                )))
        if reason is not None or code != 0:
            return code, reason or "Threaded KVM bootstrap failed", time.monotonic() - started, peak
        require(boot_console.is_file(), "Bootstrap did not record the guest console")
        record = read_json(boot_record_path)
        require(record["status"] == "CHECKPOINT_WRITTEN" and len(record["events"]) == 1,
                "Invalid bootstrap switch/checkpoint record")
        readfiles = list(boot.glob("readfile_*"))
        require(len(readfiles) == 1 and sha256(readfiles[0]) == manifest["guest_script_sha256"],
                "Bootstrap readfile does not match the effective guest")
        manifest["boot"]["switch_event"] = record["events"][0]
        checkpoint_files = {path.relative_to(checkpoint).as_posix():
                            {"sha256": sha256(path), "size_bytes": path.stat().st_size}
                            for path in sorted(checkpoint.iterdir()) if path.is_file() and not path.is_symlink()}
        require("m5.cpt" in checkpoint_files, "Checkpoint metadata is missing")
        manifest["checkpoint"] = {"directory": checkpoint.relative_to(output).as_posix(),
                                  "tick": record["checkpoint_tick"], "files": checkpoint_files,
                                  "total_bytes": sum(item["size_bytes"] for item in checkpoint_files.values()),
                                  "serialization_host_seconds": record["checkpoint_serialization_host_seconds"]}
        require(time.monotonic() < deadline, "Host timeout after threaded KVM bootstrap")
        command = [*restore_command, "--boot-host-elapsed", str(time.monotonic() - started)]
        manifest["restore"]["command"] = command
        code, reason, elapsed, restore_peak = run_gem5(command, output, deadline)
        peak = max(peak, restore_peak)
        combined, raw_restore = combine_console(output, boot_console)
        resume = output / "gem5-restore.json"
        manifest["restore"].update(returncode=code, host_elapsed_seconds=elapsed,
                                   checkpoint_tick=read_json(resume)["checkpoint_tick"] if resume.is_file() else None,
                                   evidence_sha256=evidence_sha256(output, (
                                       output / "config.json", output / "config.ini", output / "gem5-config-check.json",
                                       output / "gem5.log", combined, raw_restore, resume,
                                       output / "gem5-event-record.json", output / "gem5-events.jsonl",
                                       output / "gem5-request.json", *output.glob("readfile_*"),
                                   )))
        if reason is None and code == 0:
            require(manifest["restore"]["checkpoint_tick"] == manifest["checkpoint"]["tick"],
                    "Restore and bootstrap checkpoint ticks differ")
            for path, expected in checkpoint_files.items():
                require(sha256(checkpoint / path) == expected["sha256"], "Checkpoint changed during restore: " + path)
            manifest["status"] = "PASS"
        return code, reason, time.monotonic() - started, peak
    except (OSError, TypeError, ValueError, KeyError) as error:
        return 1, str(error), time.monotonic() - started, peak
    finally:
        write_json(output / "bootstrap_manifest.json", manifest)


def analyze(output, profile, returncode, stop_reason, host_elapsed, peak_rss, inputs):
    errors = []
    if stop_reason:
        errors.append(stop_reason)
    if returncode != 0:
        errors.append("gem5 process returned {}".format(returncode))
    actual, events, metrics, guest, network_reset = None, None, None, None, None
    try:
        actual, config_errors = inspect_configuration(output / "config.json", profile)
        errors.extend(config_errors)
        check_record = read_json(evidence_path(output, "gem5-config-check.json"))
        require(check_record.get("status") == "PASS", "Configuration check did not pass before boot")
    except (OSError, ValueError, TypeError, KeyError) as error:
        errors.append("Configuration: " + str(error))
    try:
        events = read_json(evidence_path(output, "gem5-event-record.json"))
        validate_events(events, profile["hardware"]["cores"])
        metrics, raw = select_roi_stats(output / "stats.txt", events)
        with (output / "roi_stats.txt").open("x", encoding="utf-8") as handle:
            handle.write(raw)
        metrics["roi_stats_sha256"] = sha256(output / "roi_stats.txt")
    except (OSError, ValueError, TypeError, KeyError) as error:
        errors.append("ROI evidence: " + str(error))
    try:
        require(events is not None, "Missing event record for network reset verification")
        network_reset = verify_network_reset(output / "stats.txt", events, output / "config.json")
        reset_name = ("gem5-network-reset.json" if (output / "gem5-request.json").is_file()
                      else ARCHIVED_NAMES["gem5-network-reset.json"])
        write_json(output / reset_name, network_reset)
    except (OSError, ValueError, TypeError, KeyError) as error:
        errors.append("Network reset evidence: " + str(error))
    archived = not (output / "gem5-request.json").is_file()
    consoles = [inspect_guest(path, archived=archived) for path in sorted(output.rglob("*.device"))]
    candidates = [item for item in consoles if item["markers"].get("WORKLOAD_GUEST_BEGIN", 0)]
    if len(candidates) == 1:
        guest = candidates[0]
    errors.extend(guest_errors(guest, profile))
    if archived and guest:
        guest["markers"] = {key.replace("WORKLOAD_", "M2_", 1): value for key, value in guest["markers"].items()}
    for path_string, initial_hash in inputs.items():
        path = Path(path_string)
        try:
            require(sha256(path) == initial_hash, "Input changed during run: " + str(path))
        except (OSError, ValueError) as error:
            errors.append(str(error))
    passed = not errors
    return {
        "schema_version": 1, "purpose": profile["purpose"], "run_id": profile["run_id"],
        "status": "PASS" if passed else "FAIL", "errors": errors,
        "gem5_returncode": returncode, "output_directory": str(output),
        "host_elapsed_seconds": host_elapsed, "sampled_peak_gem5_rss_bytes": peak_rss,
        "rss_note": "Sampled gem5 process RSS only, not WSL/Windows total or a guaranteed peak.",
        "o3_roi_verified": passed, "performance_pilot_valid": passed,
        "power_thermal_metrics_valid": False, "full_experiment_row_complete": False,
        "network_reset_check": network_reset,
        "network_roi_activity_valid": network_reset is not None and network_reset["status"] == "PASS",
        "configuration": actual, "event_record": events, "guest": guest,
        "roi_measurement": metrics,
        "validation_limit": "Validation covers ROI events, active O3 cores, configuration, direct program exit, and workload-specific output checks.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Run the disclosed single O3 pilot")
    parser.add_argument("--profile", type=Path, default=ROOT / "configs/workload-reference.json")
    parser.add_argument("--gem5", type=Path, default=ROOT / "external/gem5/build/X86/gem5.opt")
    parser.add_argument("--outdir", type=Path, help="New output directory; existing results are never replaced")
    parser.add_argument("--timeout-seconds", type=int, default=7200,
                        help="Host wall-time safety limit. An interrupted/partial ROI is invalid, not a shortened experiment.")
    add_matrix_arguments(parser)
    args = parser.parse_args()
    profile_path = args.profile.expanduser().resolve()
    profile = matrix_profile(read_json(profile_path), args.benchmark, args.cores, args.width)
    require(args.timeout_seconds > 0, "Timeout must be positive")
    print("ARCHITECTURE PARAMETER STAGE: " +
          ("EXPERIMENTAL L2 TIMING PILOT (not baseline)" if
           "l2_pipeline_model" in profile["hardware"]["cache"] else
           "candidate baseline, first O3 full-ROI pilot."), flush=True)
    print(json.dumps({"workload": profile["workload"], "hardware": profile["hardware"],
                      "execution": profile["execution"]}, indent=2, ensure_ascii=False), flush=True)
    print("Expected order: EXIT(switch) -> WORKBEGIN(reset) -> WORKEND(dump) -> EXIT(finish).", flush=True)
    print("Host timeout: {} seconds; no instruction limit or ROI clipping.".format(args.timeout_seconds), flush=True)
    if not args.run:
        print("PLAN ONLY. No simulation or output directory created. Add --run to execute.")
        return 0

    gem5 = args.gem5.expanduser().resolve()
    require(gem5.is_file() and os.access(gem5, os.X_OK), "gem5 executable unavailable: " + str(gem5))
    l2_experiment = "l2_pipeline_model" in profile["hardware"]["cache"]
    if l2_experiment:
        from build_shared_cache_model import verify_l2_build_manifest
        reset_build = verify_l2_build_manifest(gem5)
    else:
        reset_build = verify_build_manifest(gem5)
    if profile["hardware"]["boot_cpu"] == "KVM":
        require(os.access("/dev/kvm", os.R_OK | os.W_OK), "This boot path requires current /dev/kvm read/write access")
    resources(profile)
    source_tree = ROOT / "external/gem5"
    require(git_output(source_tree, "rev-parse", "HEAD") == GEM5_COMMIT, "gem5 source HEAD differs from pin")
    config = ROOT / "configs/configure_workload_simulation.py"
    guest_path = project_path(profile["execution"]["guest_script"])
    paths = [profile_path, config, guest_path, Path(__file__).resolve(),
             ROOT / "scripts/gem5_measurement_contract.py", ROOT / "scripts/run_boot_inventory.py",
             project_path(profile["execution"]["resource_lock"]),
             ROOT / "scripts/gem5_stats_reset.py", PATCH, MANIFEST]
    if l2_experiment:
        paths.extend([
            ROOT / "scripts/build_shared_cache_model.py",
            ROOT / "patches/gem5-mesi-l2-pipelined-hit.patch",
            ROOT / "external/gem5/src/mem/ruby/protocol/MESI_Two_Level-L2cache.sm",
            project_path(profile["execution"]["l2_build_manifest"]),
        ])
    paths.append(ROOT / "scripts/evidence_files.py")
    for path in paths:
        require(path.is_file(), "Required input missing: " + str(path))
    shell_check = subprocess.run(["bash", "-n", str(guest_path)], check=False)
    require(shell_check.returncode == 0, "Guest shell syntax check failed")
    build = subprocess.run([str(gem5), "--build-info"], text=True, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, check=False)
    require(build.returncode == 0 and "gem5 version 24.1.0.3" in build.stdout,
            "Unexpected gem5 executable version")
    if args.outdir:
        output = args.outdir.expanduser().resolve()
        output.mkdir(parents=True, exist_ok=False)
    else:
        (ROOT / "results").mkdir(exist_ok=True)
        benchmark = profile["workload"]["benchmark"]
        cores = profile["hardware"]["cores"]
        width = profile["hardware"]["cpu_parameters"]["fetchWidth"]
        output = Path(tempfile.mkdtemp(prefix=f"gem5-{benchmark}-c{cores}w{width}-", dir=ROOT / "results"))
    (output / "inputs").mkdir()
    source_inputs = {str(path): sha256(path) for path in paths}
    effective_profile, effective_guest = profile_path, guest_path
    if profile["purpose"] == MATRIX_PURPOSE:
        resolved = output / "resolved"
        resolved.mkdir()
        effective_profile, effective_guest = resolved / profile_path.name, resolved / guest_path.name
        write_json(effective_profile, profile)
        effective_guest.write_bytes(render_guest_script(guest_path.read_bytes().decode("utf-8"), profile).encode())
    paths[0], paths[2] = effective_profile, effective_guest
    inputs = {str(path): sha256(path) for path in paths}
    for i, path in enumerate(paths):
        shutil.copyfile(path, output / "inputs" / "{:02d}-{}".format(i, path.name))
    (output / "gem5-build-info.txt").write_text(build.stdout, encoding="utf-8")
    command = [str(gem5), "--outdir=" + str(output), "--json-config=config.json",
               "--dump-config=config.ini", str(config), "--profile", str(effective_profile)]
    if effective_guest != guest_path:
        command.extend(("--guest-file", str(effective_guest)))
    split_boot = profile["execution"].get("boot_strategy") == THREADED_BOOT_STRATEGY
    boot_command = []
    if split_boot:
        boot = output / "boot"
        checkpoint = str(boot / "checkpoint")
        boot_command = [command[0], "--outdir=" + str(boot), *command[2:],
                        "--phase", "boot", "--checkpoint", checkpoint]
        command.extend(("--phase", "restore", "--checkpoint", checkpoint,
                        "--boot-record", str(boot / "gem5-event-record.json")))
    write_json(output / "host_run.json", {
        "schema_version": 1, "command": command,
        "started_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "host_timeout_seconds": args.timeout_seconds, "input_sha256": inputs,
        "source_input_sha256": source_inputs,
        "bootstrap_manifest": "bootstrap_manifest.json" if split_boot else None,
        "gem5_binary_sha256": sha256(gem5), "gem5_source_head": GEM5_COMMIT,
        "statistics_reset_build": reset_build,
        "gem5_tracked_changes": git_output(source_tree, "diff", "HEAD", "--name-only"),
        "project_head": git_output(ROOT.parent, "rev-parse", "HEAD"),
        "project_status": git_output(ROOT.parent, "status", "--short"),
        "binary_provenance_note": "Version, binary hash, source HEAD and tracked changes recorded; source HEAD alone does not cryptographically identify a previously compiled binary.",
    })
    print("GEM5_RESULTS_DIR={}".format(output), flush=True)
    deadline = time.monotonic() + args.timeout_seconds
    if split_boot:
        returncode, stop_reason, elapsed, peak_rss = run_split_boot(
            output, profile, effective_guest, boot_command, command, deadline)
    else:
        returncode, stop_reason, elapsed, peak_rss = run_gem5(command, output, deadline)
    summary = analyze(output, profile, returncode, stop_reason, elapsed, peak_rss, source_inputs | inputs)
    write_json(output / "gem5-summary.json", summary)
    print("GEM5_MEASUREMENT={}".format(summary["status"]))
    print("GEM5_NETWORK_RESET={}".format("PASS" if summary["network_roi_activity_valid"] else "FAIL"))
    print("GEM5_SUMMARY={}".format(output / "gem5-summary.json"))
    print("POWER_THERMAL_METRICS_VALID=NO; FULL_EXPERIMENT_ROW_COMPLETE=NO")
    if summary["status"] == "PASS":
        print("ROI_SIMULATED_SECONDS={:.12g}".format(summary["roi_measurement"]["roi_seconds"]))
        print("O3_ARCHITECTURAL_IPC={:.6g}".format(summary["roi_measurement"]["architectural_ipc"]))
    for error in summary["errors"]:
        print("CHECK_FAILED: " + error)
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("ERROR: {}".format(error), file=sys.stderr)
        sys.exit(1)
