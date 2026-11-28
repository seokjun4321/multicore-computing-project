#!/usr/bin/env python3
"""Estimate steady-state silicon temperatures from a completed McPAT run."""

import argparse
from dataclasses import dataclass
from decimal import Decimal
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True

from audit_gem5_evidence import strict_json
from evidence_files import evidence_path
from gem5_measurement_contract import require, sha256
from mcpat_output_parser import GROUP_FIELDS, POWER_FIELDS, _accounting, parse_mcpat_output


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs/thermal-model.config"
INPUTS = ("power-summary.json", "evidence-audit.json", "run_manifest.json", "model.json",
          "input.xml", "mcpat.txt", "mcpat.stderr.txt")
UNCORE_NAMES = {
    "Total L2s": "shared_l2", "Total L3s": "shared_l3",
    "Total First Level Directory": "directory1", "Total Second Level Directory": "directory2",
    "Total NoCs (Network/Bus)": "noc", "Total MCs": "memory_controllers",
    "Total Flash/SSD Controllers": "flash_controllers", "Total NIUs": "network_interfaces",
    "Total PCIes": "pcie",
}


@dataclass
class Rectangle:
    x: float
    y: float
    width: float
    height: float


def partition(items, rect):
    """Place contiguous groups on a rectangle with area-preserving cuts."""
    if len(items) == 1:
        return [(items[0][0], rect)]
    total = math.fsum(area for _, area in items)
    cut = min(range(1, len(items)),
              key=lambda i: abs(math.fsum(area for _, area in items[:i]) - total / 2))
    fraction = math.fsum(area for _, area in items[:cut]) / total
    if rect.width >= rect.height:
        first = Rectangle(rect.x, rect.y, rect.width * fraction, rect.height)
        second = Rectangle(rect.x + first.width, rect.y, rect.width - first.width, rect.height)
    else:
        first = Rectangle(rect.x, rect.y, rect.width, rect.height * fraction)
        second = Rectangle(rect.x, rect.y + first.height, rect.width, rect.height - first.height)
    return partition(items[:cut], first) + partition(items[cut:], second)


def read_case(run, paths):
    power_summary = strict_json(paths["power-summary.json"])
    manifest = strict_json(paths["run_manifest.json"])
    audit = strict_json(paths["evidence-audit.json"])
    policy = strict_json(paths["model.json"])
    require(power_summary["status"] == audit["status"] == "PASS" and power_summary["mcpat_returncode"] == 0,
            "McPAT and its ROI audit must both pass")
    require(not paths["mcpat.stderr.txt"].read_text().strip() and not power_summary["stderr"].strip(),
            "McPAT stderr is nonempty")
    require(sha256(paths["input.xml"]) == manifest["input_xml_sha256"],
            "Input XML differs from the McPAT manifest")
    power = parse_mcpat_output(paths["mcpat.txt"].read_text(), power_summary["roi_seconds"])
    require(power["processor"] == power_summary["power_result"]["processor"], "Raw McPAT power differs from the power summary")
    require(power["timing_warning_free"],
            "McPAT timing warning must be resolved: " +
            "; ".join(item["text"] for item in power["timing_constraint_warnings"]))

    roi = audit["roi_measurement"]
    profile = audit["requested_profile"]
    hardware, workload = profile["hardware"], profile["workload"]
    cores = hardware["cores"]
    require(cores > 0 and cores == len(roi["cpus"]), "ROI core count differs from profile")
    require(Decimal(str(power_summary["roi_seconds"])) == Decimal(roi["roi_ticks"]) / roi["tick_frequency_hz"],
            "McPAT input duration differs from the audited gem5 ROI")
    width = hardware["cpu_parameters"]
    instructions = sum(cpu["architectural_instructions"] for cpu in roi["cpus"])
    cycles = sum(cpu["cycles"] for cpu in roi["cpus"])
    require(cycles > 0, "ROI is missing O3 cycles")
    exact_seconds = power["roi_seconds_decimal"]
    configuration = (cores, width["fetchWidth"], width["issueWidth"], width["commitWidth"])
    experiment = {
        "run_id": profile["run_id"], "benchmark": workload["benchmark"], "input": workload["input"],
        "core_count": cores, "fetch_width": width["fetchWidth"], "issue_width": width["issueWidth"],
        "commit_width": width["commitWidth"], "roi_seconds": exact_seconds,
        "roi_stats_sha256": roi["roi_stats_sha256"], "roi_dump_index": roi["statistics_dump_index"],
        "architectural_instructions": instructions, "sum_o3_cycles": cycles,
        "architectural_ipc": instructions / cycles, "per_core_roi": roi["cpus"],
        "normalized_speedup": {
            "core_count_sweep": 1.0 if configuration == (1, 4, 4, 4) else None,
            "width_sweep": 1.0 if configuration == (4, 2, 2, 2) else None,
        },
    }
    evidence_dir = Path(manifest.get("evidence_directory", audit.get("evidence_directory", run)))
    return experiment, power, policy, evidence_dir


def component_blocks(power, count):
    """Use disjoint blocks: subtract the private L1s from core totals."""
    groups = {item["name"]: item for item in power["summary_groups"]}
    core_group = groups.pop("Total Cores")
    cores = [node for node in power["components"] if node["name"] == "Core"]
    require(len(cores) == count, "McPAT must print one detailed Core per active ROI core")
    for key in GROUP_FIELDS:
        _accounting("detailed_cores_" + key, Decimal(core_group["printed_values"][key]),
                    [Decimal(core["printed_values"][key]) for core in cores])

    blocks, tiles = {}, {}
    for index, core in enumerate(cores):
        names = (("Instruction Fetch Unit", "Instruction Cache", "l1i"),
                 ("Load Store Unit", "Data Cache", "l1d"))
        caches = {}
        for parent_name, node_name, label in names:
            matches = [child for parent in core["children"] if parent["name"] == parent_name
                       for child in parent["children"] if child["name"] == node_name]
            require(len(matches) == 1, "Missing or duplicate detailed " + node_name)
            caches[label] = {key: matches[0]["metrics"][key] for key in GROUP_FIELDS}
        logic = {key: core["metrics"][key] - math.fsum(cache[key] for cache in caches.values())
                 for key in GROUP_FIELDS}
        prefix = "core" + str(index)
        tiles[prefix] = [prefix + "_" + label for label in ("logic", *caches)]
        blocks.update({prefix + "_" + label: metrics for label, metrics in
                       {"logic": logic, **caches}.items()})

    for label, group in groups.items():
        name = UNCORE_NAMES[label]
        blocks[name] = {key: group["metrics"][key] for key in GROUP_FIELDS}
        tiles[name] = [name]
    require(all(block["area_mm2"] > 0 and min(block.values()) >= 0 for block in blocks.values()),
            "McPAT thermal partition contains a nonpositive area or negative power")
    target = power["processor"]
    printed_totals = {key: math.fsum(block[key] for block in blocks.values()) for key in GROUP_FIELDS}
    require(all(printed_totals[key] > 0 or target[key] == 0 for key in GROUP_FIELDS),
            "Cannot reconcile a nonzero processor metric to zero block output")
    # The raw parser already verified the top-level sums at McPAT print precision.
    # Reconcile that rounding per metric so the full trace conserves total power.
    factors = {key: target[key] / printed_totals[key] if printed_totals[key] else 1.0
               for key in GROUP_FIELDS}
    for block in blocks.values():
        for key in GROUP_FIELDS:
            block[key] *= factors[key]
        block["average_power_w"] = math.fsum(block[key] for key in POWER_FIELDS)
    require(math.isclose(math.fsum(b["average_power_w"] for b in blocks.values()),
                         target["average_power_w"], abs_tol=1e-12, rel_tol=1e-12),
            "HotSpot block power failed Processor power conservation")
    return blocks, tiles, printed_totals, factors


def write_inputs(output, blocks, tiles, area, spreader):
    area_m2 = area * 1e-6
    side = math.sqrt(area_m2)
    require(side < spreader, "Modeled die does not fit beneath the common package spreader")
    areas = {name: metrics["area_mm2"] * 1e-6 for name, metrics in blocks.items()}
    tile_areas = [(name, math.fsum(areas[block] for block in names)) for name, names in tiles.items()]
    rectangles = {}
    for tile, rectangle in partition(tile_areas, Rectangle(0, 0, side, side)):
        rectangles.update(partition([(name, areas[name]) for name in tiles[tile]], rectangle))
    for name, rect in rectangles.items():
        require(math.isclose(rect.width * rect.height, areas[name], rel_tol=1e-12),
                "Floorplan geometry disagrees with reconciled McPAT area for " + name)
    floorplan = ["# Block Width(m) Height(m) Left(m) Bottom(m)"]
    for name, rect in rectangles.items():
        floorplan.append(f"{name}\t{rect.width:.15g}\t{rect.height:.15g}\t{rect.x:.15g}\t{rect.y:.15g}")
    (output / "chip.flp").write_text("\n".join(floorplan) + "\n")
    watts = [f"{blocks[name]['average_power_w']:.15g}" for name in rectangles]
    (output / "power.ptrace").write_text("\t".join(rectangles) + "\n" + "\t".join(watts) + "\n")
    return side, {name: vars(rect) for name, rect in rectangles.items()}, math.fsum(map(float, watts))


def read_temperatures(path, blocks, ambient):
    temperatures = {}
    for row in path.read_text().splitlines():
        name, kelvin = row.split()
        if name in blocks:
            value = float(kelvin)
            require(name not in temperatures and math.isfinite(value) and value >= ambient - 0.005,
                    "Duplicate or invalid HotSpot temperature for " + name)
            temperatures[name] = value
    require(temperatures.keys() == blocks.keys(), "HotSpot steady output lacks silicon block results")
    peak = max(temperatures, key=temperatures.__getitem__)
    mean = math.fsum(temperatures[name] * block["area_mm2"] for name, block in blocks.items())
    mean /= math.fsum(block["area_mm2"] for block in blocks.values())
    return {
        "steady_state_temperature_c": round(temperatures[peak] - 273.15, 2),
        "peak_silicon_block": peak, "area_weighted_mean_c": round(mean - 273.15, 2),
        "silicon_block_temperatures_k": temperatures,
    }


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--power-run-dir", type=Path, help="Directory containing a completed McPAT run")
    source.add_argument("--m3-run-dir", dest="power_run_dir", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--outdir", type=Path, help="New directory; existing paths are refused")
    parser.add_argument("--hotspot", type=Path, default=ROOT / "external/hotspot/hotspot")
    parser.add_argument("--timeout-seconds", type=int, default=60)
    args = parser.parse_args()
    require(args.timeout_seconds > 0, "Timeout must be positive")
    run = args.power_run_dir.expanduser().resolve()
    binary = args.hotspot.expanduser().resolve()
    require(binary.is_file(), "Missing HotSpot executable: " + str(binary))
    paths = {name: evidence_path(run, name) for name in INPUTS}
    input_hashes = {path.name: sha256(path) for path in paths.values()}
    executable_hash = sha256(binary)
    experiment, power, policy, evidence = read_case(run, paths)
    blocks, tiles, printed_totals, factors = component_blocks(power, experiment["core_count"])
    if args.outdir:
        output = args.outdir.expanduser().absolute()
        output.mkdir(parents=True, exist_ok=False)
    else:
        output = Path(tempfile.mkdtemp(prefix="hotspot-", dir=ROOT / "results"))
    print("HOTSPOT_RESULTS_DIR=" + str(output), flush=True)
    config = output / "hotspot.config"
    shutil.copyfile(CONFIG, config)
    package = dict(line.split() for line in config.read_text().splitlines() if line.startswith("-"))
    processor = power["processor"]
    chip_side, geometry, trace_watts = write_inputs(
        output, blocks, tiles, processor["area_mm2"], float(package["-s_spreader"]))
    trace_energy = trace_watts * float(experiment["roi_seconds"])
    require(math.isclose(trace_watts, processor["average_power_w"], rel_tol=1e-12)
            and math.isclose(trace_energy, processor["energy_j"], rel_tol=1e-12),
            "The written HotSpot trace does not conserve model power and ROI energy")
    write_json(output / "block_model.json", {
        "blocks": blocks, "rectangles_m": geometry, "chip_side_m": chip_side,
        "printed_block_totals": printed_totals, "processor_reconciliation_factors": factors,
        "trace_average_power_w": trace_watts, "trace_roi_energy_j": trace_energy,
    })

    command = [str(binary), "-c", config.name, "-f", "chip.flp", "-p", "power.ptrace",
               "-steady_file", "steady.txt"]
    stdout, stderr = output / "hotspot.stdout.txt", output / "hotspot.stderr.txt"
    errors, thermal, returncode = [], None, None
    start = time.monotonic()
    try:
        with stdout.open("w") as log, stderr.open("w") as err:
            returncode = subprocess.run(command, cwd=output, stdout=log, stderr=err,
                                        timeout=args.timeout_seconds, check=False).returncode
        require(returncode == 0, "HotSpot exited with code " + str(returncode))
        thermal = read_temperatures(output / "steady.txt", blocks, float(package["-ambient"]))
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        errors.append(str(error))
    if any(sha256(path) != input_hashes[path.name] for path in paths.values()):
        errors.append("A McPAT input changed during HotSpot")
    if sha256(binary) != executable_hash:
        errors.append("The HotSpot executable changed during the run")

    files = {path.name: sha256(path) for path in output.iterdir() if path.is_file()}
    summary = {
        "schema_version": 1, "status": "FAIL" if errors else "PASS", "errors": errors,
        "full_experiment_row_complete": not errors, "experiment": experiment,
        "power_result": processor, "thermal_result": thermal,
        "model_assumptions": {
            "power_model": policy["technology"], "power_scope": policy["reporting"],
            "thermal_package": package,
            "ambient_k": float(package["-ambient"]),
            "thermal_operating_point": "Steady state at constant ROI-average power, with fixed McPAT leakage.",
            "floorplan": "Square die of McPAT Processor area, partitioned with area-preserving cuts. "
                         "Private L1I and L1D are grouped with their own core logic. "
                         "The modeled shared cache, directories, NoC, and memory controllers use lumped rectangles.",
            "temperature_metric": "Maximum of the HotSpot silicon block temperatures at block-model resolution.",
        },
        "hotspot": {"command": command, "binary_sha256": executable_hash,
                    "runner_sha256": sha256(Path(__file__)),
                    "returncode": returncode, "host_elapsed_seconds": time.monotonic() - start},
        "raw_evidence_paths": {
            "gem5": {path.name: str(path) for path in (evidence / "stats.txt", evidence / "roi_stats.txt",
                                                       evidence_path(evidence, "gem5-summary.json"))},
            "mcpat": {path.name: str(path) for path in paths.values()},
            "hotspot": {name: str(output / name) for name in files},
        },
        "input_sha256": input_hashes, "output_sha256": files,
    }
    write_json(output / "thermal-summary.json", summary)
    print("HOTSPOT_STATUS=" + summary["status"])
    print("HOTSPOT_SUMMARY=" + str(output / "thermal-summary.json"))
    if thermal:
        print("STEADY_STATE_TEMPERATURE_C=" + str(thermal["steady_state_temperature_c"]))
    for error in errors:
        print("CHECK_FAILED: " + error, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, ArithmeticError, KeyError, TypeError) as error:
        print("ERROR: " + str(error), file=sys.stderr)
        sys.exit(2)
