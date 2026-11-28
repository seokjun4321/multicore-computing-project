#!/usr/bin/env python3
"""Run or resume the Problem 1 gem5 → McPAT → HotSpot experiment matrix."""

import argparse
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

from evidence_files import evidence_path


ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "configs/experiments.json"
PROFILE = ROOT / "configs/workload-shared-cache.json"
MCPAT_MODEL = ROOT / "configs/mcpat-shared-cache.json"
GEM5 = ROOT / "external/gem5/build/X86/gem5.opt"
HOTSPOT_CONFIG = ROOT / "configs/thermal-model.config"
STAGES = ("gem5", "mcpat", "hotspot")
FILES = {
    "gem5": ("gem5-summary.json", "gem5-request.json", "host_run.json", "config.json",
             "config.ini", "stats.txt", "roi_stats.txt", "gem5.log"),
    "mcpat": ("power-summary.json", "run_manifest.json", "model.json", "mapping.json",
              "evidence-audit.json", "input.xml", "mcpat.txt", "mcpat.stderr.txt"),
    "hotspot": ("thermal-summary.json",),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def file_hash(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def write_atomic(path, content):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent,
                                     prefix="." + path.name, delete=False) as temporary:
        temporary.write(content)
    try:
        os.replace(temporary.name, path)
    finally:
        Path(temporary.name).unlink(missing_ok=True)


def write_json(path, value):
    write_atomic(path, json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def load_matrix():
    matrix = read(MATRIX)
    cases = {case["id"]: case for case in matrix["runs"]}
    configurations = {cfg["id"]: cfg for cfg in matrix["configurations"]}
    require(len(cases) == len(matrix["runs"]) == matrix["unique_run_count"] == 20,
            "The experiment manifest must define 20 unique cases")
    require(len(configurations) == matrix["configuration_count"] == 5,
            "The experiment manifest must define five configurations")
    expected_workloads = {"blackscholes", "canneal", "freqmine", "streamcluster"}
    require(configurations.keys() == {"c1_w4", "c4_w2", "c4_w4", "c4_w8", "c8_w4"},
            "Unexpected hardware configuration IDs")
    require(cases.keys() == {f"{bench}_{cfg}" for bench in expected_workloads for cfg in configurations},
            "The matrix must cover every benchmark and configuration")
    for key, case in cases.items():
        cores, width = case["cores"], case["fetch_width"]
        cfg = configurations[f"c{cores}_w{width}"]
        require(key == f"{case['benchmark']}_{cfg['id']}" and case["benchmark"] in expected_workloads
                and case["input"] == "simsmall" and case["cpu_model"] == "O3"
                and case["issue_width"] == case["commit_width"] == cfg["width"]
                and case["cores"] == case["workers"] == cfg["cores"] == cfg["workers"]
                and case["sweeps"] == cfg["sweeps"], f"Inconsistent matrix case {key}")
    require(matrix["normalization"]["core"]["baseline"] == "c1_w4"
            and matrix["normalization"]["width"]["baseline"] == "c4_w2",
            "The core and width baselines must be c1_w4 and c4_w2 respectively")
    return matrix, cases


def runtime_inputs(stage, profile):
    scripts = ROOT / "scripts"
    if stage == "gem5":
        paths = [PROFILE, GEM5, ROOT / "resources.lock.json", ROOT / "sources.lock.json",
                 ROOT / "configs/configure_workload_simulation.py", scripts / "run_gem5_workload.py",
                 scripts / "run_boot_inventory.py", scripts / "gem5_stats_reset.py",
                 ROOT / "external/gem5-stats-reset-build.json", ROOT / profile["execution"]["l2_build_manifest"]]
        paths.extend(scripts / name for name in ("gem5_measurement_contract.py", "build_shared_cache_model.py",
                                                 "run_guest_blackscholes.sh", "run_guest_benchmark.sh",
                                                 "evidence_files.py"))
        paths.extend((ROOT / "patches").glob("gem5-*.patch"))
    elif stage == "mcpat":
        paths = [MCPAT_MODEL, ROOT / "external/mcpat/mcpat", scripts / "run_mcpat.py",
                 scripts / "audit_gem5_evidence.py", ROOT / "patches/mcpat-gcc-compat.patch"]
        paths.extend(scripts / name for name in ("mcpat_core_model.py", "mcpat_output_parser.py",
                                                 "mcpat_uncore_model.py", "gem5_measurement_contract.py",
                                                 "evidence_files.py", "gem5_stats_reset.py", "run_boot_inventory.py",
                                                 "run_gem5_workload.py", "build_shared_cache_model.py"))
    else:
        paths = [ROOT / "external/hotspot/hotspot", HOTSPOT_CONFIG, scripts / "run_hotspot.py"]
        paths.extend(scripts / name for name in ("mcpat_output_parser.py", "evidence_files.py",
                                                 "audit_gem5_evidence.py", "gem5_measurement_contract.py"))
    return {str(path.relative_to(ROOT)): file_hash(path) if path.is_file() else None
            for path in sorted(set(paths))}


def build_command(stage, case, output, previous, gem5_timeout):
    prefix = [sys.executable]
    if stage == "gem5":
        return prefix + [str(ROOT / "scripts/run_gem5_workload.py"), "--run", "--profile", str(PROFILE),
                         "--benchmark", case["benchmark"], "--cores", str(case["cores"]),
                         "--width", str(case["fetch_width"]), "--outdir", str(output),
                         "--timeout-seconds", str(gem5_timeout)]
    if stage == "mcpat":
        return prefix + [str(ROOT / "scripts/run_mcpat.py"), "--run", "--evidence-dir",
                         previous["gem5"]["directory"], "--outdir", str(output)]
    return prefix + [str(ROOT / "scripts/run_hotspot.py"), "--power-run-dir",
                     previous["mcpat"]["directory"], "--outdir", str(output)]


def positive(value, description, allow_zero=False):
    value = float(value)
    require(math.isfinite(value) and (value > 0 or (allow_zero and value == 0)),
            f"Invalid {description}: {value}")
    return value


def stage_record(stage, directory, case, previous, profile, inputs):
    files = {name: evidence_path(directory, name) for name in FILES[stage]}
    artifacts = {path.name: file_hash(path) for path in files.values()}
    summary = read(files[FILES[stage][0]])
    require(summary["status"] == "PASS", f"{stage} summary does not report PASS")
    if stage == "gem5":
        from gem5_measurement_contract import matrix_profile

        require(summary["o3_roi_verified"] and summary["network_roi_activity_valid"],
                "gem5 summary lacks verified full ROI and network reset")
        run = read(files["gem5-request.json"])["profile"]
        expected = matrix_profile(profile, case["benchmark"], case["cores"], case["fetch_width"])
        workload = run["workload"]
        require(all(workload[key] == expected["workload"][key] for key in ("benchmark", "input", "workers", "build")),
                "gem5 workload differs from the case")
        require(run["hardware"] == expected["hardware"], "gem5 profile is not the selected architecture")
        if run["execution"].get("boot_strategy") == "threaded_kvm_checkpoint_then_single_queue_o3":
            bootstrap_name = "bootstrap_manifest.json"
            bootstrap = read(directory / bootstrap_name)
            require(bootstrap["status"] == "PASS", "Multicore bootstrap did not complete")
            artifacts[bootstrap_name] = file_hash(directory / bootstrap_name)
            checkpoint = bootstrap["checkpoint"]
            bootstrap_hashes = {
                **bootstrap["boot"]["evidence_sha256"], **bootstrap["restore"]["evidence_sha256"],
                **{str(Path(checkpoint["directory"]) / name): data["sha256"]
                   for name, data in checkpoint["files"].items()},
            }
            for name, digest in bootstrap_hashes.items():
                artifact = (directory / name).resolve()
                require(artifact.is_relative_to(directory.resolve()) and file_hash(artifact) == digest,
                        "Multicore bootstrap evidence changed: " + name)
                artifacts[name] = digest
        host = read(directory / "host_run.json")
        require(host["gem5_binary_sha256"] == inputs[str(GEM5.relative_to(ROOT))],
                "gem5 binary differs from the selected build")
        if (directory / "orphan_recovery.json").is_file():
            from recover_gem5_run import verify_recovered_exit

            artifacts.update(verify_recovered_exit(directory))
        roi = summary["roi_measurement"]
        require(artifacts["roi_stats.txt"] == roi["roi_stats_sha256"], "gem5 ROI checksum mismatch")
        cpus = roi["cpus"]
        require(len(cpus) == case["cores"], "gem5 ROI core count differs from the case")
        cycles = sum(positive(cpu["cycles"], "O3 cycles", allow_zero=True) for cpu in cpus)
        instructions = sum(positive(cpu["architectural_instructions"], "O3 instructions", allow_zero=True)
                           for cpu in cpus)
        seconds = positive(roi["roi_ticks"], "ROI ticks") / positive(roi["tick_frequency_hz"], "tick frequency")
        require(math.isclose(seconds, positive(roi["roi_seconds"], "ROI duration"), rel_tol=1e-12),
                "gem5 summary duration differs from the ROI tick interval")
        metrics = {"roi_seconds": seconds, "architectural_ipc": instructions / positive(cycles, "O3 core-cycles")}
        assumptions = {"hardware": run["hardware"], "roi_scope": roi["scope"],
                       "ipc": "sum architectural instructions / sum O3 numCycles across measured cores"}
    elif stage == "mcpat":
        manifest = read(directory / "run_manifest.json")
        gem5_hashes = previous["gem5"]["artifacts_sha256"]
        hashes = manifest["input_sha256"]
        for name in ("config.json", "roi_stats.txt"):
            require({value for path, value in hashes.items() if Path(path).name == name} == {gem5_hashes[name]},
                    f"McPAT input {name} differs from the selected gem5 run")
        require(manifest["input_xml_sha256"] == artifacts["input.xml"], "McPAT XML checksum mismatch")
        require(manifest["mcpat"]["binary_sha256"] == inputs["external/mcpat/mcpat"],
                "McPAT binary differs from the selected build")
        recorded_policies = [Path(path).name for path in hashes
                             if Path(path).name in (MCPAT_MODEL.name, "m3-mcpat-l2-pipeline.json")]
        require(len(recorded_policies) == 1, "Expected one recorded McPAT modeling policy")
        model_name = recorded_policies[0]
        expected_digest = (inputs[str(MCPAT_MODEL.relative_to(ROOT))] if model_name == MCPAT_MODEL.name
                           else "47f2b35486eaee3185cd097977e512d73c79ceeec4368a91775b95bd07660c7b")
        require({value for path, value in hashes.items() if Path(path).name == model_name} == {expected_digest},
                "McPAT modeling policy differs")
        power = summary["power_result"]
        require(power["timing_warning_free"] and not power["timing_constraint_warnings"],
                "McPAT reported a timing constraint warning")
        require(math.isclose(positive(summary["roi_seconds"], "McPAT ROI duration"),
                             previous["gem5"]["metrics"]["roi_seconds"], rel_tol=1e-12),
                "McPAT used a different ROI duration")
        processor = power["processor"]
        metrics = {name: positive(processor[name], name, allow_zero=True) for name in
                   ("runtime_dynamic_w", "static_leakage_w", "average_power_w")}
        assumptions = {"scope": summary["model_scope"], "model": read(directory / "model.json")}
    else:
        power_hashes = previous["mcpat"]["artifacts_sha256"]
        for name in FILES["mcpat"]:
            if name == "mapping.json":
                continue
            recorded = evidence_path(Path(previous["mcpat"]["directory"]), name).name
            require(summary["input_sha256"][recorded] == power_hashes[recorded],
                    f"HotSpot input {name} differs from the selected McPAT run")
        require(summary["full_experiment_row_complete"], "HotSpot did not validate the complete model row")
        thermal = summary["thermal_result"]
        temperature = float(thermal["steady_state_temperature_c"])
        require(math.isfinite(temperature) and temperature > -273.15, "Invalid HotSpot steady-state temperature")
        metrics = {"steady_state_temperature_c": temperature, "peak_silicon_block": thermal["peak_silicon_block"]}
        assumptions = summary["model_assumptions"]
        require(summary["hotspot"]["binary_sha256"] == inputs["external/hotspot/hotspot"],
                "HotSpot binary differs from the selected build")
        artifacts.update({str(path.relative_to(directory)): file_hash(path)
                          for path in sorted(directory.rglob("*")) if path.is_file() and path != files["thermal-summary.json"]})
        require(artifacts["hotspot.config"] == inputs[str(HOTSPOT_CONFIG.relative_to(ROOT))],
                "HotSpot thermal settings differ from the common configuration")
        for name, digest in summary["output_sha256"].items():
            require(artifacts[name] == digest, f"HotSpot output {name} checksum mismatch")
    parent = STAGES.index(stage) - 1
    predecessor = previous[STAGES[parent]]["artifacts_sha256"] if parent >= 0 else None
    return {"status": "PASS", "directory": str(directory), "artifacts_sha256": artifacts,
            "dependencies_sha256": inputs, "predecessor_sha256": predecessor,
            "metrics": metrics, "model_assumptions": assumptions}


def prior_result(case_root, case, profile, inputs, imports):
    best = {}
    errors = {}
    for path in sorted(case_root.glob("attempt-*/manifest.json"), reverse=True):
        try:
            manifest = read(path)
            stage_records = manifest["stages"]
            if manifest["case"] != case or not isinstance(stage_records, dict):
                continue
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if manifest.get("status") == "failed":
            for stage in STAGES:
                record = stage_records.get(stage)
                if isinstance(record, dict) and record.get("status") == "FAIL":
                    error = record.get("error")
                    if isinstance(error, str) and error:
                        errors.setdefault(stage, error)
        validated = {}
        for stage in STAGES:
            try:
                record = stage_records[stage]
                directory = Path(record["directory"])
                if (record["status"] != "PASS" or record["dependencies_sha256"] != inputs[stage]
                        or (stage in imports and directory != imports[stage])):
                    break
                verified = stage_record(stage, directory, case, validated, profile, inputs[stage])
                if any(verified[key] != record[key] for key in ("artifacts_sha256", "predecessor_sha256")):
                    break
                validated[stage] = {**record, **verified}
            except (OSError, ValueError, KeyError, TypeError):
                break
        if len(validated) > len(best):
            best = validated
        if len(best) == len(STAGES):
            break
    failure = next(((stage, error) for stage, error in errors.items() if stage not in best), None)
    return best, failure


def run_case(root, case, previous, imports, profile, inputs, args):
    stages = STAGES[:STAGES.index(args.stop_after) + 1]
    if all(stage in previous for stage in stages):
        print(f"{case['id']}: reusing verified {stages[-1]} results", flush=True)
        return previous, None
    root.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    attempt = Path(tempfile.mkdtemp(prefix=f"attempt-{timestamp}-", dir=root))
    record = {"schema_version": 1, "case": case, "started_at_utc": utc_now(),
              "status": "running", "stages": dict(previous)}
    manifest = attempt / "manifest.json"
    write_json(manifest, record)
    for stage in stages[len(previous):]:
        directory = imports.get(stage, attempt / stage)
        log_path = attempt / f"{stage}.log"
        command = None if stage in imports else build_command(stage, case, directory, previous, args.gem5_timeout)
        started = time.monotonic()
        print(f"{case['id']}: {stage} {'import' if command is None else log_path}", flush=True)
        try:
            if command is not None:
                with log_path.open("x", encoding="utf-8") as log:
                    process = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=False)
                require(process.returncode == 0, f"exit code {process.returncode}; see {log_path}")
            result = stage_record(stage, directory, case, previous, profile, inputs[stage])
        except (OSError, ValueError, KeyError, TypeError, KeyboardInterrupt) as error:
            message = f"{stage}: {error or 'interrupted'}"
            record["stages"][stage] = {"status": "FAIL", "error": message, "directory": str(directory),
                                       "command": command, "host_elapsed_seconds": time.monotonic() - started}
            record.update(status="failed", finished_at_utc=utc_now())
            write_json(manifest, record)
            if isinstance(error, KeyboardInterrupt):
                raise
            return previous, (stage, message)
        result.update(command=command, origin="imported" if command is None else "executed",
                      host_elapsed_seconds=time.monotonic() - started, manifest=str(manifest))
        previous[stage] = record["stages"][stage] = result
        write_json(manifest, record)
    record.update(status="complete" if len(previous) == len(STAGES) else "partial", finished_at_utc=utc_now())
    write_json(manifest, record)
    return previous, None


def save_rollup(root, matrix, cases, results, failures):
    rows = []
    for key, case in cases.items():
        stages = results[key]
        row = {**case, "status": "complete" if len(stages) == len(STAGES) else "partial" if stages else "pending"}
        if key in failures:
            _, message = failures[key]
            row.update(status="failed", error=message)
        for result in stages.values():
            row.update(result["metrics"])
        row["model_assumptions"] = {name: result["model_assumptions"] for name, result in stages.items()}
        row["evidence"] = {name: {key: result[key] for key in ("directory", "manifest", "artifacts_sha256")}
                           for name, result in stages.items()}
        for name in case["sweeps"]:
            baseline_id = case["benchmark"] + "_" + matrix["normalization"][name]["baseline"]
            baseline = results[baseline_id].get("gem5")
            if baseline and "roi_seconds" in row:
                row[f"{name}_speedup"] = baseline["metrics"]["roi_seconds"] / row["roi_seconds"]
        rows.append(row)
    fields = ("id", "benchmark", "input", "cores", "fetch_width", "issue_width", "commit_width", "workers",
              "status", "roi_seconds", "architectural_ipc", "core_speedup", "width_speedup", "runtime_dynamic_w",
              "static_leakage_w", "average_power_w", "steady_state_temperature_c", "peak_silicon_block", "error")
    csv_text = io.StringIO(newline="")
    writer = csv.DictWriter(csv_text, fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    write_atomic(root / "summary.csv", csv_text.getvalue())
    write_json(root / "summary.json", {"schema_version": 1, "updated_at_utc": utc_now(),
                                       "complete_cases": sum(row["status"] == "complete" for row in rows),
                                       "total_cases": len(rows), "rows": rows})


def case_names(cases):
    """Map public names and stable result identifiers to the same experiment."""
    names = {key: key for key in cases}
    for key, case in cases.items():
        public = f"{case['benchmark']}_{case['cores']}core_width{case['fetch_width']}"
        names[public] = key
    return names


def parse_imports(args, selected, names):
    imports = {key: {} for key in selected}
    for stage, values in zip(STAGES, (args.gem5_evidence, args.mcpat_evidence, args.hotspot_evidence)):
        for value in values:
            key, separator, directory = value.partition("=")
            key = names.get(key, key)
            require(separator and key in imports and directory, f"Expected selected CASE=PATH for {stage}: {value}")
            path = Path(directory).expanduser().resolve()
            require(stage not in imports[key] and path.is_dir(), f"Duplicate or missing {stage} evidence: {path}")
            imports[key][stage] = path
    return imports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="Execute selected cases. Default is plan-only.")
    parser.add_argument("--case", action="append", metavar="CASE", help="Select a case, e.g. blackscholes_1core_width4. Repeat for multiple cases.")
    parser.add_argument("--stop-after", choices=STAGES, default="hotspot")
    parser.add_argument("--continue-on-error", action="store_true", help="Attempt later cases after a failure.")
    parser.add_argument("--gem5-timeout", type=int, default=43200, metavar="SECONDS",
                        help="Host time limit per gem5 case, including boot and full ROI (default: %(default)s).")
    parser.add_argument("--results-dir", type=Path, default=ROOT / "results/experiment-matrix")
    parser.add_argument("--gem5-evidence", action="append", default=[], metavar="CASE=PATH")
    parser.add_argument("--m2-evidence", dest="gem5_evidence", action="append", help=argparse.SUPPRESS)
    parser.add_argument("--mcpat-evidence", action="append", default=[], metavar="CASE=PATH")
    parser.add_argument("--hotspot-evidence", action="append", default=[], metavar="CASE=PATH")
    args = parser.parse_args()
    try:
        matrix, cases = load_matrix()
        names = case_names(cases)
        selected = list(dict.fromkeys(names.get(key, key) for key in (args.case or cases)))
        require(set(selected) <= cases.keys(), "Unknown case IDs: " + ", ".join(sorted(set(selected) - cases.keys())))
        require(args.gem5_timeout > 0, "gem5 timeout must be positive")
        imports = parse_imports(args, selected, names)
        if not args.run:
            for key in selected:
                case = cases[key]
                print(f"{key}  (cores={case['cores']}, width={case['fetch_width']})", "/".join(case["sweeps"]))
            print(f"PLAN ONLY: {len(selected)} of {len(cases)} cases, through {args.stop_after}.")
            return 0

        import fcntl

        root = args.results_dir.expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        with (root / ".matrix.lock").open("a", encoding="utf-8") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise ValueError(f"Another matrix runner is using {root}") from error
            profile = read(PROFILE)
            inputs = {name: runtime_inputs(name, profile) for name in STAGES}
            required = STAGES[:STAGES.index(args.stop_after) + 1]
            missing = sorted({path for stage in required for path, digest in inputs[stage].items() if digest is None})
            require(not missing, "Finish the installation steps in README.md before running the experiment. "
                    "Missing files: " + ", ".join(missing))
            results = {}
            failures = {}
            for key, case in cases.items():
                results[key], failure = prior_result(root / key, case, profile, inputs, imports.get(key, {}))
                if failure:
                    failures[key] = failure
            if args.case is None:
                # Finish power and thermal stages for available ROI evidence
                # before spending more wall-clock time in gem5.
                selected.sort(key=lambda key: "gem5" not in results[key] and "gem5" not in imports[key])
            failed_this_run = False
            for key in selected:
                results[key], failure = run_case(root / key, cases[key], results[key], imports[key], profile, inputs, args)
                if failure:
                    failed_this_run = True
                    failures[key] = failure
                    _, message = failure
                    print(f"{key}: {message}", file=sys.stderr, flush=True)
                elif key in failures and failures[key][0] in results[key]:
                    del failures[key]
                save_rollup(root, matrix, cases, results, failures)
                if failure and not args.continue_on_error:
                    break
        print(f"EXPERIMENT_SUMMARY={root / 'summary.json'}")
        return int(failed_this_run)
    except (OSError, ValueError, KeyError) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
