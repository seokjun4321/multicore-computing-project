#!/usr/bin/env python3
"""Verify the complete Problem 1 matrix from the recorded simulator outputs."""

import argparse
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import tempfile
import xml.etree.ElementTree as ET

from evidence_files import evidence_path


sys.dont_write_bytecode = True

CSV_COLUMNS = (
    "id", "benchmark", "input", "cores", "fetch_width", "issue_width", "commit_width", "workers",
    "status", "roi_seconds", "architectural_ipc", "core_speedup", "width_speedup", "runtime_dynamic_w",
    "static_leakage_w", "average_power_w", "steady_state_temperature_c", "peak_silicon_block", "error",
)
RUN_STATES = {"complete", "partial", "pending", "failed"}
DATA_ERRORS = (ArithmeticError, AttributeError, ImportError, IndexError, KeyError, OSError,
               TypeError, ValueError, csv.Error, ET.ParseError)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def close_number(actual, expected, label):
    require(type(actual) in (float, int) and math.isfinite(actual)
            and math.isclose(actual, expected, rel_tol=1e-12, abs_tol=0),
            f"{label} differs from raw evidence")


def read_summary(summary, csv_bytes, cases):
    require(type(summary["schema_version"]) is int and summary["schema_version"] == 1,
            "Unrecognized rollup schema")
    entries = summary["rows"]
    rows = {row["id"]: row for row in entries}
    require(len(entries) == len(rows) == summary["total_cases"] == len(cases) and rows.keys() == cases.keys(),
            "The summary does not contain the exact 20 unique matrix cases")
    for key, row in rows.items():
        require(all(row.get(field) == value for field, value in cases[key].items()),
                f"{key}: summary architecture or workload differs from the matrix")
        require(row["status"] in RUN_STATES, f"{key}: unknown run status")
    require(summary["complete_cases"] == sum(row["status"] == "complete" for row in entries),
            "Reported complete-case count disagrees with individual rows")

    reader = csv.DictReader(io.StringIO(csv_bytes.decode("utf-8"), newline=""))
    require(tuple(reader.fieldnames or ()) == CSV_COLUMNS, "Unexpected summary.csv header")
    csv_entries = list(reader)
    csv_rows = {row["id"]: row for row in csv_entries}
    require(len(csv_entries) == len(csv_rows) and csv_rows.keys() == rows.keys(),
            "summary.csv does not contain the same 20 unique cases as summary.json")
    for key, row in rows.items():
        require(csv_rows[key] == {column: str(row.get(column, "")) for column in CSV_COLUMNS},
                f"{key}: summary.csv disagrees with summary.json")
    return rows


def verify_stage_chain(matrix, results, key, row, case, profile, inputs):
    require(set(row["evidence"]) == set(row["model_assumptions"]) == set(matrix.STAGES),
            "The complete row lacks one or more evidence stages")
    stages = {}
    for stage in matrix.STAGES:
        evidence = row["evidence"][stage]
        manifest_path = Path(evidence["manifest"]).resolve()
        case_root = (results / key).resolve()
        require(manifest_path.name == "manifest.json" and manifest_path.parent.parent == case_root
                and manifest_path.parent.name.startswith("attempt-"),
                f"{stage}: evidence does not point to an attempt for this case")
        manifest = matrix.read(manifest_path)
        require(manifest["schema_version"] == 1 and manifest["case"] == case,
                f"{stage}: manifest does not identify this case")
        record = manifest["stages"][stage]
        require(record["manifest"] == evidence["manifest"]
                and record["directory"] == evidence["directory"]
                and record["artifacts_sha256"] == evidence["artifacts_sha256"],
                f"{stage}: rollup evidence differs from the attempt manifest")
        direct = matrix.stage_record(stage, Path(record["directory"]).resolve(), case,
                                     stages, profile, inputs[stage])
        require(all(record.get(field) == value for field, value in direct.items()),
                f"{stage}: attempt PASS record differs from validated provenance")
        require(row["model_assumptions"][stage] == direct["model_assumptions"],
                f"{stage}: summary assumptions differ from the raw run")
        for name, value in direct["metrics"].items():
            if isinstance(value, str):
                require(row.get(name) == value, f"{stage}: {name} differs from raw evidence")
            else:
                close_number(row.get(name), value, name)
        stages[stage] = direct
    require(matrix.read(Path(row["evidence"]["hotspot"]["manifest"]))["status"] == "complete",
            "Final thermal attempt is not marked complete")
    return stages


def xml_structure(node):
    attributes = node.attrib.copy()
    if node.tag in {"param", "stat"}:
        # Historical XML may spell the same decimal with extra trailing zeroes.
        try:
            value = Decimal(attributes["value"])
        except InvalidOperation:
            pass
        else:
            require(value.is_finite(), "Nonfinite McPAT XML field")
            attributes["value"] = value
    return node.tag, attributes, (node.text or "").strip(), [xml_structure(child) for child in node]


def verify_raw_outputs(stages, case, hash_file):
    import run_mcpat as mcpat
    import run_hotspot as hotspot

    gem5, power_dir, thermal_dir = (Path(stages[name]["directory"]) for name in ("gem5", "mcpat", "hotspot"))
    roi = mcpat.audit_evidence(gem5)
    require(roi["status"] == "PASS" and roi["readiness"]["noc_roi_activity_valid"],
            "Independent gem5 ROI audit failed: " + "; ".join(roi["errors"]))
    for name in ("config.json", "roi_stats.txt"):
        require(roi["provenance"]["audited_file_sha256"][name] == stages["gem5"]["artifacts_sha256"][name],
                f"{name} changed during verification")

    paths = {name: evidence_path(power_dir, name) for name in hotspot.INPUTS}
    experiment, power, policy, source = hotspot.read_case(power_dir, paths)
    require(source.resolve() == gem5 and experiment["benchmark"] == case["benchmark"]
            and experiment["roi_stats_sha256"] == roi["roi_measurement"]["roi_stats_sha256"],
            "McPAT evidence does not identify the audited gem5 run")
    policy = mcpat.validate_policy(policy)
    blocks = mcpat.read_stat_blocks(gem5 / "roi_stats.txt")
    require(len(blocks) == 1, "Expected precisely one McPAT input statistics block")
    stats, raw = blocks[0]
    xml, _ = mcpat.build_xml(mcpat.strict_json(gem5 / "config.json"), stats, policy,
                             mcpat.make_timebase(roi, policy), raw_roi=raw, width=case["issue_width"])
    require(xml_structure(ET.fromstring(xml)) == xml_structure(ET.parse(paths["input.xml"]).getroot()),
            "Reconstructed McPAT XML differs from the recorded run input")

    power_manifest = mcpat.strict_json(paths["run_manifest.json"])
    for index, (file, expected_hash) in enumerate(power_manifest["input_sha256"].items()):
        snapshot = power_dir / "inputs" / f"{index:02d}-{Path(file).name}"
        require(hash_file(snapshot) == expected_hash, f"McPAT input snapshot differs: {snapshot.name}")

    thermal = mcpat.strict_json(evidence_path(thermal_dir, "thermal-summary.json"))
    require(thermal["hotspot"]["returncode"] == 0 and not thermal["errors"]
            and thermal["experiment"] == experiment and thermal["power_result"] == power["processor"],
            "HotSpot did not complete on the audited experiment and processor power")
    package = dict(line.split() for line in (thermal_dir / "hotspot.config").read_text().splitlines() if line.startswith("-"))
    require(package == thermal["model_assumptions"]["thermal_package"],
            "HotSpot package metadata differs from its configuration")
    blocks, tiles, _, _ = hotspot.component_blocks(power, case["cores"])
    block_model = mcpat.strict_json(thermal_dir / "block_model.json")
    require(block_model["blocks"] == blocks, "HotSpot blocks differ from reconciled McPAT power")
    raw_temperature = hotspot.read_temperatures(thermal_dir / "steady.txt", blocks, float(package["-ambient"]))
    require(raw_temperature == thermal["thermal_result"], "HotSpot raw temperatures differ from the summary")
    with tempfile.TemporaryDirectory(prefix="verify-experiment-matrix-") as folder:
        rebuilt = Path(folder)
        side, rectangles, watts = hotspot.write_inputs(
            rebuilt, blocks, tiles, power["processor"]["area_mm2"], float(package["-s_spreader"]))
        for name in ("chip.flp", "power.ptrace"):
            require(hash_file(rebuilt / name) == stages["hotspot"]["artifacts_sha256"][name],
                    f"Reconstructed HotSpot input differs: {name}")
    require(rectangles == block_model["rectangles_m"], "HotSpot floorplan metadata differs")
    close_number(block_model["chip_side_m"], side, "HotSpot die side")
    close_number(block_model["trace_average_power_w"], watts, "HotSpot trace watts")
    close_number(block_model["trace_roi_energy_j"], watts * float(experiment["roi_seconds"]),
                 "HotSpot trace energy")
    component_power = {name: block["average_power_w"] for name, block in blocks.items()}
    close_number(math.fsum(component_power.values()), watts, "Sum of component powers")
    return component_power


def verify_speedups(matrix_definition, rows):
    for key, row in rows.items():
        for sweep, normalization in matrix_definition["normalization"].items():
            field = f"{sweep}_speedup"
            baseline = rows[row["benchmark"] + "_" + normalization["baseline"]]
            if sweep not in row["sweeps"] or "roi_seconds" not in row or "roi_seconds" not in baseline:
                require(field not in row, f"{key}: {field} has no applicable measured baseline")
                continue
            close_number(row.get(field), baseline["roi_seconds"] / row["roi_seconds"],
                         f"{key}: {field}")


def verify(project, results):
    import audit_gem5_evidence
    import run_experiments as matrix

    require(matrix.ROOT == (project / "problem1").resolve(), "Loaded the matrix runner from a different project")
    result = {"schema_version": 1, "status": "FAIL", "summary_sha256": None, "summary_csv_sha256": None,
              "verified_cases": 0, "total_cases": 20, "cases": {}, "errors": []}
    try:
        definition, cases = matrix.load_matrix()
        summary_path, csv_path = (results / name for name in ("summary.json", "summary.csv"))
        summary_hash = matrix.file_hash(summary_path)
        csv_bytes = csv_path.read_bytes()
        summary = audit_gem5_evidence.strict_json(summary_path)
        result["summary_sha256"] = summary_hash
        result["summary_csv_sha256"] = hashlib.sha256(csv_bytes).hexdigest()
        rows = read_summary(summary, csv_bytes, cases)
        verify_speedups(definition, rows)
        profile = matrix.read(matrix.PROFILE)
        inputs = {stage: matrix.runtime_inputs(stage, profile) for stage in matrix.STAGES}
        used = set()
        for key, row in rows.items():
            if row["status"] != "complete":
                result["cases"][key] = {"status": row["status"], "error": row.get("error")}
                continue
            try:
                stages = verify_stage_chain(matrix, results, key, row, cases[key], profile, inputs)
                directories = {stage: data["directory"] for stage, data in stages.items()}
                distinct = {(stage, folder) for stage, folder in directories.items()}
                require(not distinct & used, "The same stage output is assigned to multiple cases")
                components = verify_raw_outputs(stages, cases[key], matrix.file_hash)
                used.update(distinct)
                result["verified_cases"] += 1
                result["cases"][key] = {"status": "PASS", "directories": directories,
                                        "component_power_w": components}
            except DATA_ERRORS as error:
                message = f"{key}: {error}"
                result["errors"].append(message)
                result["cases"][key] = {"status": "FAIL", "error": str(error)}
        require(matrix.file_hash(summary_path) == result["summary_sha256"]
                and matrix.file_hash(csv_path) == result["summary_csv_sha256"],
                "Rollup changed during verification; retry on the new snapshot")
        if not result["errors"]:
            result["status"] = "PASS" if result["verified_cases"] == len(cases) else "INCOMPLETE"
    except DATA_ERRORS as error:
        result["errors"].append(str(error))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[2],
                        help="Project directory containing problem1/scripts and problem1/configs")
    parser.add_argument("--results-dir", type=Path, help="Matrix results root (default: problem1/results/experiment-matrix)")
    parser.add_argument("--audit-json", type=Path, help="Write the audit to a new JSON file")
    args = parser.parse_args()
    project = args.project.expanduser().resolve()
    results = (args.results_dir or project / "problem1/results/experiment-matrix").expanduser().resolve()
    sys.path.insert(0, str(project / "problem1/scripts"))
    try:
        result = verify(project, results)
        if args.audit_json:
            with args.audit_json.expanduser().open("x", encoding="utf-8") as output:
                json.dump(result, output, indent=2, ensure_ascii=False, allow_nan=False)
                output.write("\n")
    except DATA_ERRORS as error:
        print("EXPERIMENT_VERIFICATION=FAIL", file=sys.stderr)
        print(error, file=sys.stderr)
        return 1
    print(f"EXPERIMENT_VERIFICATION={result['status']}")
    print(f"VERIFIED_CASES={result['verified_cases']}/{result['total_cases']}")
    for error in result["errors"]:
        print(error, file=sys.stderr)
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
