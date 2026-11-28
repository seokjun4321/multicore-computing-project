#!/usr/bin/env python3
"""Run fast L2 timing sensitivity + bank initiation probes on user's built gem5.

No source patches, no gem5 rebuild, no PARSEC run, no overwriting old results.
The 2-cycle and 10-cycle cases use the SAME patched gem5.opt binary.

This is a controlled SE TimingSimpleCPU microbenchmark, not FS/O3.
A PASS for this driver does NOT prove per-request 10-cycle SRAM latency.
"""

import argparse
from collections import Counter
import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from build_shared_cache_model import verify_l2_build_manifest  # source and binary guard

GEM5 = ROOT / "external" / "gem5" / "build" / "X86" / "gem5.opt"
SCRIPT = Path(__file__).with_name("configure_cache_timing_probe.py")
BENCH = Path(__file__).with_name("cache_timing_probe.c")
EXPECTED_TICK_PERIOD = 333  # 1 ps global tick, 3 GHz request = 333 ps cycle


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def parse_stats(file):
    content = Path(file).read_text(encoding="utf-8", errors="replace")
    require(content.count("Begin Simulation Statistics") == 1,
            "Expected one complete SE stats block in " + str(file))
    numbers = {}
    for line in content.splitlines():
        m = re.match(r"^\s*([^\s#]+)\s+([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*(?:#|$)", line)
        if m:
            try:
                numbers[m.group(1)] = Decimal(m.group(2))
            except InvalidOperation:
                continue
    require("simTicks" in numbers and numbers["simTicks"] > 0,
            "simTicks missing or invalid")
    l2 = {name: value for name, value in numbers.items()
          if "L2cache" in name or ".l2_controllers." in name}
    require(l2, "No L2 statistics registered")
    def collect(suffix):
        values = [val for key, val in l2.items() if key.endswith("." + suffix)]
        if len(values) != 1:
            return None
        return int(values[0])
    return {
        "sim_ticks": int(numbers["simTicks"]),
        "sim_seconds": float(numbers.get("simSeconds", 0)),
        "l2_data_reads": collect("numDataArrayReads"),
        "l2_data_writes": collect("numDataArrayWrites"),
        "l2_data_stalls": collect("numDataArrayStalls") or 0,
        "l2_demand_hits": collect("m_demand_hits"),
        "l2_demand_misses": collect("m_demand_misses"),
        "l2_stat_names": {key: str(val) for key, val in l2.items()
                          if any(key.endswith("." + suffix) for suffix in (
                              "numDataArrayReads", "numDataArrayWrites", "numDataArrayStalls",
                              "m_demand_hits", "m_demand_misses"))},
    }


def parse_ruby_debug(file):
    """RubyStats DPRINTF runs in recordRequestType, after resource precheck."""
    active = Counter()
    total_reads = total_writes = total_stalls = 0
    labels = Counter()
    examples = []
    timestamps = {}
    with Path(file).open("r", encoding="utf-8", errors="replace") as stream:
        for line in stream:
            if "Recorded statistic: DataArray" in line and "L2cache" in line:
                m = re.match(r"\s*(\d+):\s*(.*?):\s*Recorded statistic: (DataArrayRead|DataArrayWrite)", line)
                if not m:
                    continue
                tick = int(m.group(1))
                path = m.group(2)
                active[(path, tick)] += 1
                timestamps.setdefault(path, set()).add(tick)
                labels[path] += 1
                total_reads += m.group(3) == "DataArrayRead"
                total_writes += m.group(3) == "DataArrayWrite"
                if len(examples) < 3:
                    examples.append(line.rstrip())
            elif "Data array stall on addr" in line and "L2cache" in line:
                total_stalls += 1
    violations = [
        {"path": path, "tick": tick, "initiations": count}
        for (path, tick), count in active.items() if count > 1
    ]
    subcycle = []
    min_gap = None
    for path, ts in timestamps.items():
        ordered = sorted(ts)
        for before, after in zip(ordered, ordered[1:]):
            gap = after - before
            min_gap = gap if min_gap is None else min(min_gap, gap)
            if gap < EXPECTED_TICK_PERIOD and len(subcycle) < 30:
                subcycle.append({"path": path, "first_tick": before,
                                 "second_tick": after, "gap_ticks": gap})
    return {
        "min_gap_between_initiations_ticks": min_gap,
        "subcycle_gap_violations": subcycle,
        "num_subcycle_gap_violations": len(subcycle),
        "ruby_l2_reads": total_reads,
        "ruby_l2_writes": total_writes,
        "ruby_l2_stall_debug_lines": total_stalls,
        "ruby_l2_paths": dict(labels),
        "colliding_initiation_ticks": violations[:30],
        "num_colliding_initiation_ticks": len(violations),
        "debug_line_examples": examples,
        "max_initiations_per_tick": max(active.values(), default=0),
    }


def parse_outputs(folder, cores):
    results = []
    for i in range(cores):
        path = folder / ("guest_core_%d.txt" % i)
        contents = path.read_text(errors="replace") if path.is_file() else ""
        matches = re.findall(r"CACHE_TIMING_CHECKSUM=(\d+) EXPECTED=(\d+) N_LINES=(\d+) ROUNDS=(\d+)", contents)
        results.append({"core": i, "completed": len(matches) == 1,
                        "verified": len(matches) == 1 and matches[0][0] == matches[0][1],
                        "values": matches,
                        "file_exists": path.is_file()})
    return results


def execute(cmd, stdout, timeout_s, cwd):
    started = time.monotonic()
    with stdout.open("w") as out:
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT,
                                start_new_session=True)
        try:
            rc = proc.wait(timeout=timeout_s)
            timedout = False
        except subprocess.TimeoutExpired:
            timedout = True
            os.killpg(proc.pid, signal.SIGKILL)
            rc = proc.wait()
    return rc, timedout, time.monotonic() - started


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--timeout", type=int, default=360,
                    help="Host timeout per case; 360 seconds default")
    ap.add_argument("--skip-pressure", action="store_true",
                    help="Run only one-core paired timing tests")
    args = ap.parse_args()
    require(30 <= args.timeout <= 3600, "Host timeout 30..3600 seconds")
    required = [GEM5, SCRIPT, BENCH]
    require(all(p.is_file() for p in required), "Missing files: " + repr(required))
    binary_manifest = verify_l2_build_manifest()
    initial_binary_sha = sha(GEM5)
    results_root = ROOT / "results"
    results_root.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="cache-timing-runtime-", dir=results_root))
    print("CACHE_TIMING_TEST_DIR=" + str(folder), flush=True)
    probe_binary = folder / "l2_pressure_static"
    compiler = ["gcc", "-std=c11", "-O2", "-static", "-fno-tree-vectorize",
                "-Wall", "-Wextra", "-o", str(probe_binary), str(BENCH)]
    build = subprocess.run(compiler, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True)
    (folder / "workload_build.log").write_text(
        "COMMAND=" + " ".join(compiler) + "\n" + build.stdout + build.stderr)
    require(build.returncode == 0 and probe_binary.is_file(),
            "Probe workload compiler failed; inspect workload_build.log")
    cases = [("control_hit2_single", 2, 1),
             ("candidate_hit10_single", 10, 1)]
    if not args.skip_pressure:
        cases.append(("candidate_hit10_pressure4", 10, 4))
    outputs = {}
    for name, latency, cores in cases:
        directory = folder / name
        directory.mkdir()
        cmd = [str(GEM5), "--outdir=" + str(directory),
               "--json-config=config.json", "--dump-config=config.ini",
               "--debug-flags=RubyStats,RubyResourceStalls",
               "--debug-file=ruby.debug.log", str(SCRIPT),
               "--binary", str(probe_binary),
               "--hit-cycles", str(latency), "--cores", str(cores)]
        rc, timeout, seconds = execute(cmd, directory / "gem5.log", args.timeout, ROOT)
        info = {"run_name": name, "cores": cores, "hit_latency_cycles": latency,
                "argv": cmd, "return_code": rc, "timed_out": timeout,
                "host_seconds": seconds,
                "config_probe_pass": "CACHE_TIMING_CONFIG_PROBE=PASS" in (directory / "gem5.log").read_text(errors="replace")}
        if rc == 0 and not timeout:
            try:
                info["stats"] = parse_stats(directory / "stats.txt")
                info["trace"] = parse_ruby_debug(directory / "ruby.debug.log")
                info["outputs"] = parse_outputs(directory, cores)
                info["stat_debug_read_match"] = info["stats"]["l2_data_reads"] == info["trace"]["ruby_l2_reads"]
                info["stat_debug_write_match"] = info["stats"]["l2_data_writes"] == info["trace"]["ruby_l2_writes"]
            except (RuntimeError, OSError) as exc:
                info["parse_error"] = str(exc)
        outputs[name] = info
        (directory / "case_summary.json").write_text(json.dumps(info, indent=2) + "\n")
        status = "COMPLETE" if rc == 0 and not timeout and "stats" in info else "NEEDS_REVIEW"
        print("CASE={} STATUS={} HOST_S={:.1f}".format(name, status, seconds), flush=True)
        if "stats" in info:
            s = info["stats"]
            print("  sim_ticks={} l2_reads={} l2_writes={} l2_hits={} debug_initiations={}".format(
                s["sim_ticks"], s["l2_data_reads"], s["l2_data_writes"],
                s["l2_demand_hits"],
                info["trace"]["ruby_l2_reads"] + info["trace"]["ruby_l2_writes"]), flush=True)
    a = outputs[cases[0][0]]
    b = outputs[cases[1][0]]
    def completed(z):
        return z["return_code"] == 0 and not z["timed_out"] and \
            z["config_probe_pass"] and "stats" in z and \
            z["stats"]["l2_data_reads"] is not None and \
            z["stats"]["l2_demand_hits"] is not None and \
            z["stats"]["l2_data_reads"] > 0 and z["stats"]["l2_demand_hits"] > 0 and \
            z["trace"]["ruby_l2_reads"] + z["trace"]["ruby_l2_writes"] > 0 and \
            z["trace"]["num_colliding_initiation_ticks"] == 0 and \
            z["trace"]["num_subcycle_gap_violations"] == 0 and \
            z["stat_debug_read_match"] and z["stat_debug_write_match"] and \
            bool(z["outputs"][0]["verified"])
    basic = completed(a) and completed(b)
    slowdown = (b["stats"]["sim_ticks"] > a["stats"]["sim_ticks"]) if basic else False
    hits = (a["stats"]["l2_demand_hits"], b["stats"]["l2_demand_hits"]) if basic else None
    report = {
        "status": "TIMING_SENSITIVITY_PASS" if basic and slowdown and sha(GEM5) == initial_binary_sha else "NEEDS_REVIEW",
        "basic_evidence_valid": basic,
        "hit10_simulated_slower_than_hit2": slowdown,
        "binary_unchanged": sha(GEM5) == initial_binary_sha,
        "l2_hits_2cycle_vs_10cycle": hits,
        "critical_caveat": "Test measures an SE microbenchmark, not a cycle-exact SRAM or FS PARSEC run. Same-tick initiations must remain at most one per bank; same-index reservation bypass could violate this.",
        "run_conditions": outputs,
        "source_sha256": {"driver": sha(__file__), "gem5_probe": sha(SCRIPT),
                          "workload_source": sha(BENCH), "workload_binary": sha(probe_binary),
                          "gem5_binary": sha(GEM5)},
        "gem5_build_manifest": binary_manifest,
        "last_update_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    if len(cases) > 2:
        pressure = outputs[cases[2][0]]
        report["pressure4_status"] = (
            "OBSERVED_WITH_STALLS" if completed(pressure) and pressure["stats"]["l2_data_stalls"] > 0 else
            "OBSERVED_NO_STALLS" if completed(pressure) else "INCONCLUSIVE")
        report["pressure4_warning"] = "Four independent processes may terminate at different times; the first m5 exit can end an SE simulation. This is a pressure diagnostic, not a full 4-core correctness certificate."
    (folder / "validation_report.json").write_text(json.dumps(report, indent=2) + "\n")
    (folder / "INSTRUCTIONS.txt").write_text(
        "Shared-cache runtime probe: 2 vs 10 cycles (same patched binary), and 4-core pressure.\n"
        "See validation_report.json, case_summary.json, stats.txt, ruby.debug.log, config.json.\n"
        "This tests SE timing sensitivity, not exact L2 message enqueue and delivery ticks.\n")
    outzip = folder / "cache-timing-runtime-evidence.zip"
    with zipfile.ZipFile(outzip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for entry in sorted(folder.rglob("*")):
            if entry.is_file() and entry != outzip and entry != probe_binary:
                archive.write(entry, arcname=entry.relative_to(folder))
    print("CACHE_TIMING_VALIDATION_STATUS=" + report["status"], flush=True)
    if len(cases) > 2:
        print("CACHE_TIMING_PRESSURE4=" + report["pressure4_status"], flush=True)
    print("CACHE_TIMING_EVIDENCE_ZIP=" + str(outzip), flush=True)
    if report["status"] != "TIMING_SENSITIVITY_PASS":
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as ex:
        print("CACHE_TIMING_VALIDATION_ERROR=" + str(ex), file=sys.stderr)
        sys.exit(1)
