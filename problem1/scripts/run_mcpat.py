#!/usr/bin/env python3
"""Convert one audited verified gem5 measurement to an explicitly approximate McPAT model."""
from __future__ import annotations

import argparse
import datetime
from decimal import Decimal
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile

from audit_gem5_evidence import audit_evidence, strict_json
from gem5_measurement_contract import read_stat_blocks, require, sha256
from run_boot_inventory import stop_child
from mcpat_core_model import build_cpu, default_policy as cpu_policy
from mcpat_uncore_model import build_uncore, default_policy as uncore_policy
from mcpat_output_parser import parse_mcpat_output

ROOT = Path(__file__).resolve().parents[1]
MCPAT_PIN = "74d4759f3ba2dff8f5a69e07a68efdb46b42fb8c"
MCPAT_PATCH = ROOT / "patches/mcpat-gcc-compat.patch"
MCPAT_PATCHED_SHA256 = {
    "cacti/crossbar.cc": "53c760d5543d1c9d5a5090c7a4e6ade73a65dd85eaac50392915d61c614589bc",
    "cacti/powergating.cc": "c8b32eb7e45d2c4e92b1f09103fafa84ece1640249cc04e00892f8127df95e3b",
    "cacti/powergating.h": "0f9508590cd87afb041aee97d6295dfab6681dc4702b1a40f71cea852e7f580e",
    "interconnect.cc": "bd2709fbec8ce5af1f33dcc4607711a5c609f469cd6a425bcd6905fb227e4105",
}
DEFAULT_POLICY = ROOT / "configs/mcpat-shared-cache.json"


def default_policy(l2_pipeline=False):
    return {
        "schema_version": 1,
        "purpose": ("McPAT integration for the pipelined L2 with declared circuit proxies"
                    if l2_pipeline else "First single-core blackscholes McPAT integration with declared circuit proxies"),
        "scope": "pipelined_l2_simsmall" if l2_pipeline else "blackscholes_simsmall_single_core_width4",
        "technology": {"node_nm": 45, "device_type": 0, "voltage_v": 1.0,
                       "leakage_temperature_k": 350, "interconnect_projection_type": 1,
                       "longer_channel_device": 0, "power_gating": 0},
        "xml_clock_mhz": 3003,
        "clock_policy": "Preserve exact ROI seconds with separately named analytical McPAT cycles",
        "mcpat_opt_for_clk": 1,
        "cpu": cpu_policy(),
        "uncore": uncore_policy(l2_pipeline),
        "reporting": {"power_definition": "Runtime Dynamic + ungated Subthreshold Leakage + Gate Leakage",
                      "temperature_coupling": "Fixed 350 K leakage reference; no iterative thermal feedback",
                      "physical_cpu_calibration": False, "sweep_ready": False,
                      "external_dram_and_host_power_included": False},
    }


def write_json(path, value):
    with Path(path).open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False, allow_nan=False)
        handle.write("\n")


def validate_policy(policy):
    """Accept only the reviewed physical policy, including its original recorded spelling."""
    for pipelined in (False, True):
        current = default_policy(pipelined)
        if policy == current:
            return current
        archived = default_policy(pipelined)
        archived["cpu"]["model_id"] = "m3-x86-o3-c1w4-native-mcpat-v1"
        if not pipelined:
            archived["scope"] = archived["uncore"]["scope"] = "corrected_m2_blackscholes_simsmall_c1w4_only"
        if policy == archived:
            return current
    raise ValueError("Unsupported McPAT policy: expected an exact reviewed model")


def make_timebase(report, policy):
    t = report["timebases"]
    seconds = Decimal(t["roi_ticks"]) / Decimal(t["tick_frequency_hz"])
    hz = Decimal(policy["xml_clock_mhz"]) * Decimal(1000000)
    actual_hz = Decimal(t["tick_frequency_hz"]) / Decimal(t["clock_period_ticks"])
    return {
        "roi_seconds": str(seconds),
        "xml_clock_mhz": policy["xml_clock_mhz"],
        "total_cycles": str(seconds * hz),
        "cycle_scale": str(hz / actual_hz),
        "actual_elapsed_cycles": t["roi_elapsed_cycles"],
        "actual_clock_period_ticks": t["clock_period_ticks"],
        "actual_tick_frequency_hz": t["tick_frequency_hz"],
        "note": "Analytical XML cycles are not measured gem5 cycles. Event counts are never frequency-scaled.",
    }


def scalar(value):
    if isinstance(value, bool):
        return str(int(value))
    if isinstance(value, float):
        require(math.isfinite(value), "Non-finite XML value")
    require(isinstance(value, (str, int, float, Decimal)), "Unsupported XML scalar")
    result = str(value)
    require(result and "\n" not in result, "Empty or multiline XML value")
    return result


def xml_component(parent, component, ids):
    require(set(component) <= {"id", "name", "params", "stats", "children"}, "Unknown component field")
    identifier = component["id"]
    require(identifier not in ids, "Duplicate XML component: " + identifier)
    ids.add(identifier)
    node = ET.SubElement(parent, "component", id=identifier, name=component["name"])
    for kind, key in (("param", "params"), ("stat", "stats")):
        for name, value in component.get(key, {}).items():
            ET.SubElement(node, kind, name=name, value=scalar(value))
    for child in component.get("children", []):
        xml_component(node, child, ids)
    return node


def build_xml(config, stats, policy, timebase, *, raw_roi=None, width=4):
    core_count = len(config["board"]["processor"]["switch"])
    uncore = build_uncore(config, stats, policy["uncore"], timebase, raw_roi=raw_roi)
    cores, cpu_notes = [], []
    for index, caches in enumerate(uncore["private_cache_children"]):
        core, notes = build_cpu(config, stats, policy["cpu"], timebase,
                                core_index=index, width=width)
        core["children"].extend(caches)
        cores.append(core)
        cpu_notes.append(notes)
    require(len(cores) == core_count, "Private cache count differs from O3 core count")
    tech = policy["technology"]
    params = {
        "number_of_cores": core_count, "number_of_L1Directories": 0,
        "number_of_L2Directories": 0, "number_of_L2s": 1, "Private_L2": 0,
        "number_of_L3s": 0, "number_of_NoCs": 1,
        "homogeneous_cores": 0, "homogeneous_L2s": 0,
        "homogeneous_L1Directories": 0, "homogeneous_L2Directories": 0,
        "homogeneous_L3s": 0, "homogeneous_ccs": 0, "homogeneous_NoCs": 0,
        "core_tech_node": tech["node_nm"], "target_core_clockrate": timebase["xml_clock_mhz"],
        "temperature": tech["leakage_temperature_k"], "number_cache_levels": 2,
        "interconnect_projection_type": tech["interconnect_projection_type"],
        "device_type": tech["device_type"], "longer_channel_device": 0, "power_gating": 0,
        "machine_bits": 64, "virtual_address_width": 48, "physical_address_width": 48,
        "virtual_memory_page_size": 4096,
    }
    params.update(uncore["system_params"])
    system = {"id": "system", "name": "system", "params": params,
              "stats": {"total_cycles": timebase["total_cycles"]},
              "children": cores + uncore["system_children"]}
    root = ET.Element("component", id="root", name="root")
    xml_component(root, system, {"root"})
    ET.indent(root, space="  ")
    raw = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
    ET.fromstring(raw)  # Validate the exact serialization before any tool execution.
    return raw, {"schema_version": 1, "timebase": timebase,
                 "cpu": cpu_notes[0] if core_count == 1 else cpu_notes, "uncore": uncore["mapping_notes"],
                 "system": {"virtual_address_width": {"value": 48, "kind": "declared x86-64 canonical-address model"},
                            "physical_address_width": {"value": 48, "kind": "configured guest CPUID physical-address width; not RAM range bits"}},
                 "model_scope": policy["reporting"]}


def git(tree, *args):
    result = subprocess.run(["git", "-C", str(tree), *args], text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    require(result.returncode == 0, "McPAT source Git check failed: " + result.stderr.strip())
    return result.stdout.strip()


def mcpat_provenance(binary, tree):
    require(binary.is_file() and os.access(binary, os.X_OK), "McPAT binary missing or not executable")
    require(git(tree, "rev-parse", "HEAD") == MCPAT_PIN, "McPAT source differs from pin")
    patched = {"cacti/crossbar.cc", "cacti/powergating.cc", "cacti/powergating.h", "interconnect.cc"}
    changed = set(git(tree, "diff", "HEAD", "--name-only").splitlines())
    require(changed == patched, "McPAT tracked changes differ from the reviewed GCC compatibility patch")
    reverse = subprocess.run(["git", "-C", str(tree), "apply", "--reverse", "--check", str(MCPAT_PATCH)],
                             text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    require(reverse.returncode == 0, "Expected McPAT GCC compatibility patch is not applied")
    for name, expected_hash in MCPAT_PATCHED_SHA256.items():
        require(sha256(tree / name) == expected_hash,
                "McPAT modified source is not the exact reviewed patch result: " + name)
    # Record exact source bytes, not just HEAD (which cannot identify an old executable).
    source_files = git(tree, "ls-files").splitlines()
    return {"source_head": MCPAT_PIN, "tracked_changes": sorted(changed),
            "binary_sha256": sha256(binary), "binary": str(binary), "source": str(tree),
            "compatibility_patch_sha256": sha256(MCPAT_PATCH),
            "source_file_sha256": {name: sha256(tree / name) for name in source_files
                                   if name.endswith((".cc", ".h", ".hh", ".mk")) or name == "makefile"},
            "limit": "Source state and executable hash recorded; without rebuilding, their relationship is not independently proven."}


def run_mcpat(command, output, timeout):
    started = last_update = time.monotonic()
    stop_reason = None
    with (output / "mcpat.txt").open("xb") as stdout, (output / "mcpat.stderr.txt").open("xb") as stderr:
        process = subprocess.Popen(command, stdout=stdout, stderr=stderr, start_new_session=True)
        try:
            while process.poll() is None:
                now = time.monotonic()
                if now - started > timeout:
                    stop_reason = "timeout"
                    stop_child(process)
                    break
                if now - last_update >= 20:
                    print("MCPAT_RUNNING host_elapsed_seconds={:.0f}".format(now - started), flush=True)
                    last_update = now
                time.sleep(0.2)
        except KeyboardInterrupt:
            stop_reason = "interrupted"
            stop_child(process)
        returncode = process.wait()
    return returncode, time.monotonic() - started, stop_reason


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, help="Verified gem5 output directory (required with --run)")
    parser.add_argument("--model", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--mcpat", type=Path, default=ROOT / "external/mcpat/mcpat")
    parser.add_argument("--mcpat-source", type=Path, default=ROOT / "external/mcpat")
    parser.add_argument("--outdir", type=Path, help="New directory; existing paths are refused")
    parser.add_argument("--timeout-seconds", type=int, default=600)
    parser.add_argument("--run", action="store_true", help="Audit, generate XML, and execute McPAT; never runs gem5")
    args = parser.parse_args(argv)
    policy_path = args.model.expanduser().resolve()
    policy = validate_policy(strict_json(policy_path))
    require(args.timeout_seconds > 0, "Timeout must be positive")
    print("POWER MODEL PARAMETER STAGE: 45 nm HP, 1.0 V, 350 K, no power gating/long-channel; declared proxies.")
    print("McPAT estimates based on audited full-system O3 activity.")
    print(json.dumps({"technology": policy["technology"], "reporting": policy["reporting"]}, indent=2))
    if not args.run:
        print("PLAN ONLY. No output directory, simulator, or McPAT process created. Add --run to execute.")
        return 0
    if args.evidence_dir is None:
        parser.error("--run requires --evidence-dir pointing to the completed gem5 output")
    evidence = args.evidence_dir.expanduser().resolve()
    report = audit_evidence(evidence)
    require(report["status"] == "PASS" and report["readiness"]["noc_roi_activity_valid"],
            "Input audit failed: " + "; ".join(report["errors"]))
    l2_pipeline = bool(report["requested_profile"]["hardware"]["cache"].get("l2_pipeline_model"))
    require(policy == default_policy(l2_pipeline), "McPAT model and audited gem5 L2 profile disagree")
    config = strict_json(evidence / "config.json")
    # Convert the exact selected block whose raw bytes the audit checked.
    blocks = read_stat_blocks(evidence / "roi_stats.txt")
    require(len(blocks) == 1, "Audited ROI file must contain exactly one statistics block")
    stats, raw_roi = blocks[0]
    for name in ("config.json", "roi_stats.txt"):
        require(sha256(evidence / name) == report["provenance"]["audited_file_sha256"][name],
                "Evidence changed after audit: " + name)
    timebase = make_timebase(report, policy)
    width = report["requested_profile"]["hardware"]["cpu_parameters"]["issueWidth"]
    xml, mapping = build_xml(config, stats, policy, timebase, raw_roi=raw_roi, width=width)
    binary, source = args.mcpat.expanduser().resolve(), args.mcpat_source.expanduser().resolve()
    provenance = mcpat_provenance(binary, source)
    if args.outdir:
        output = args.outdir.expanduser().absolute()
        output.mkdir(parents=True, exist_ok=False)
    else:
        (ROOT / "results").mkdir(exist_ok=True)
        cores = report["requested_profile"]["hardware"]["cores"]
        output = Path(tempfile.mkdtemp(prefix=f"mcpat-c{cores}w{width}-", dir=ROOT / "results"))
    write_json(output / "evidence-audit.json", report)
    write_json(output / "model.json", policy)
    write_json(output / "mapping.json", mapping)
    (output / "input.xml").write_bytes(xml)
    (output / "inputs").mkdir()
    input_paths = [evidence / "config.json", evidence / "roi_stats.txt", policy_path,
                   Path(__file__).resolve(), ROOT / "scripts/mcpat_core_model.py",
                   ROOT / "scripts/mcpat_uncore_model.py", ROOT / "scripts/mcpat_output_parser.py",
                   ROOT / "scripts/audit_gem5_evidence.py", ROOT / "scripts/gem5_measurement_contract.py",
                   ROOT / "scripts/build_shared_cache_model.py",
                   ROOT / "scripts/gem5_stats_reset.py", ROOT / "scripts/run_boot_inventory.py",
                   ROOT / "scripts/run_gem5_workload.py", MCPAT_PATCH, ROOT / "scripts/evidence_files.py"]
    hashes = {str(path): sha256(path) for path in input_paths}
    for i, path in enumerate(input_paths):
        shutil.copyfile(path, output / "inputs" / ("{:02d}-".format(i) + path.name))
    command = [str(binary), "-infile", str(output / "input.xml"), "-print_level", "5",
               "-opt_for_clk", str(policy["mcpat_opt_for_clk"])]
    write_json(output / "run_manifest.json", {
        "schema_version": 1, "created_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "host": {"node": platform.node(), "platform": platform.platform(), "python": platform.python_version()},
        "evidence_directory": str(evidence), "input_sha256": hashes, "mcpat": provenance,
        "command": command, "input_xml_sha256": hashlib.sha256(xml).hexdigest(),
        "gem5_was_run": False, "hotspot_was_run": False,
    })
    print("MCPAT_RESULTS_DIR=" + str(output), flush=True)
    returncode, elapsed, stop_reason = run_mcpat(command, output, args.timeout_seconds)
    errors, parsed = [], None
    if returncode != 0 or stop_reason:
        errors.append("McPAT execution: returncode={} reason={}".format(returncode, stop_reason))
    else:
        try:
            parsed = parse_mcpat_output((output / "mcpat.txt").read_text(), timebase["roi_seconds"])
        except (ValueError, KeyError, TypeError) as error:
            errors.append("McPAT output: " + str(error))
    for name, initial in hashes.items():
        if not Path(name).is_file() or sha256(Path(name)) != initial:
            errors.append("Input changed during run: " + name)
    if not binary.is_file() or sha256(binary) != provenance["binary_sha256"]:
        errors.append("McPAT executable changed during run")
    if not (output / "input.xml").is_file() or sha256(output / "input.xml") != hashlib.sha256(xml).hexdigest():
        errors.append("Generated XML changed during run")
    stderr = (output / "mcpat.stderr.txt").read_text(errors="replace")
    summary = {
        "schema_version": 1, "status": "PASS" if not errors else "FAIL", "errors": errors,
        "host_elapsed_seconds": elapsed, "mcpat_returncode": returncode,
        "roi_seconds": timebase["roi_seconds"], "model_scope": policy["reporting"],
        "power_result": parsed, "stderr": stderr,
        "power_is_declared_model_estimate": True, "physical_accuracy_validated": False,
        "sweep_ready": False, "power_thermal_metrics_valid": False, "full_experiment_row_complete": False,
        "note": "PASS checks conversion and output accounting for the declared proxy model, not silicon accuracy or all 20 cases.",
    }
    write_json(output / "power-summary.json", summary)
    members = sorted(path for path in output.rglob("*") if path.is_file())
    archive = output / "mcpat-evidence.zip"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in members:
            bundle.write(path, path.relative_to(output))
    print("MCPAT_STATUS=" + summary["status"])
    print("MCPAT_SUMMARY=" + str(output / "power-summary.json"))
    print("MCPAT_EVIDENCE_ZIP=" + str(archive))
    print("FULL_EXPERIMENT_ROW_COMPLETE=NO; HOTSPOT_PENDING=YES; SWEEP_READY=NO")
    if parsed:
        print("MODEL_AVERAGE_POWER_W=" + str(parsed["processor"]["average_power_w"]))
        print("MCPAT_TIMING_WARNING_FREE=" + str(parsed["timing_warning_free"]))
        print("MCPAT_TIMING_CONSTRAINTS_SATISFIED=" + str(parsed["timing_constraints_satisfied"]))
        for warning in parsed["source_warnings"]:
            print("MODEL_WARNING: " + warning["text"])
    for error in errors:
        print("CHECK_FAILED: " + error)
    return 0 if not errors else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("ERROR: " + str(error), file=sys.stderr)
        sys.exit(2)
