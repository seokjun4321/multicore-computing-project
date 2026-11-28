#!/usr/bin/env python3
"""Package Project 1 glue and verified sweep metadata after all 20 cases pass."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import stat
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from plot_results import CONFIGURATIONS, FIGURE_MANIFEST, FIGURES, WORKLOADS
from verify_experiments import read_summary


PROJECT_ROOT = Path(__file__).resolve().parents[2]
RESULTS_PATH = Path("problem1/results/experiment-matrix")
CODE_FILES = (
    "configs/experiments.json",
    "configs/boot-inventory.json",
    "configs/benchmark-resources.json",
    "configs/configure_boot_inventory.py",
    "configs/workload-shared-cache.json",
    "configs/workload-reference.json",
    "configs/configure_workload_simulation.py",
    "configs/mcpat-shared-cache.json",
    "configs/mcpat-reference.json",
    "configs/thermal-model.config",
    "patches/gem5-mesi-l2-pipelined-hit.patch",
    "patches/gem5-simple-network-stats-reset.patch",
    "patches/mcpat-gcc-compat.patch",
    "patches/hotspot-warning-fix/README.md",
    "patches/hotspot-warning-fix/SHA256SUMS",
    "patches/hotspot-warning-fix/apply-hotspot-warning-fix.sh",
    "patches/hotspot-warning-fix/hotspot-input-validation.patch",
    "patches/hotspot-warning-fix/validation/build-after.log",
    "patches/hotspot-warning-fix/validation/build-before.log",
    "patches/hotspot-warning-fix/validation/installer.log",
    "patches/hotspot-warning-fix/validation/name_network_cases.c",
    "patches/hotspot-warning-fix/validation/name_network_results.json",
    "patches/hotspot-warning-fix/validation/name_network_tests.log",
    "patches/hotspot-warning-fix/validation/reader-results.json",
    "patches/hotspot-warning-fix/validation/reference-example1.steady",
    "patches/hotspot-warning-fix/validation/run_name_network_tests.py",
    "patches/hotspot-warning-fix/validation/test_readers.py",
    "resources.lock.json",
    "scripts/audit_gem5_evidence.py",
    "scripts/check_env.py",
    "scripts/fetch_sources.py",
    "scripts/gem5_stats_reset.py",
    "scripts/evidence_files.py",
    "scripts/collect_guest_inventory.sh",
    "scripts/gem5_measurement_contract.py",
    "scripts/run_guest_blackscholes.sh",
    "scripts/run_guest_benchmark.sh",
    "scripts/build_shared_cache_model.py",
    "scripts/mcpat_core_model.py",
    "scripts/mcpat_output_parser.py",
    "scripts/mcpat_uncore_model.py",
    "scripts/plot_results.py",
    "scripts/prepare_parsec_resources.py",
    "scripts/recover_gem5_run.py",
    "scripts/watch_orphan_gem5_exit.py",
    "scripts/run_boot_inventory.py",
    "scripts/run_gem5_workload.py",
    "scripts/run_mcpat.py",
    "scripts/run_hotspot.py",
    "scripts/run_experiments.py",
    "scripts/verify_experiments.py",
    "sources.lock.json",
)
BUNDLE_README = r"""# Project 1 glue and verified result metadata

The matrix summary, CSV and verification audit preserve their original bytes.
The audit records the 20 verified cases and binds both summaries to SHA-256.
Run `sha256sum -c SHA256SUMS` in the extracted archive to check its files.
Paths recorded inside result files identify the original run directories.
Keep the original stage outputs to replay the forensic verification.
If figures are included, their manifest links every plotted file to the
exact verified summary and audit.

To reproduce the experiments, use Linux x86-64 with KVM and Python 3.11 or newer.
Install the packages listed in the [project setup guide](https://github.com/seokjun4321/multicore-computing-project#readme).
For a standalone extraction, open a terminal at the directory containing this README.
Set your Git author identity if necessary, then record the extracted files for gem5 provenance.

```bash
git init
git add README.md SHA256SUMS problem1
git commit -m "Record extracted Project 1 sources and verified results"
```

The two lock files pin upstream simulator sources and official guest resources.
The gem5 timeout applies to each complete case, including boot and guest exit.
Raise it if a host needs more time for a full run.

```bash
python3 problem1/scripts/fetch_sources.py
(cd problem1/external/gem5 && pre-commit install -t pre-commit -t commit-msg)
python3 problem1/scripts/prepare_parsec_resources.py --download \
  --output problem1/external/resources/acquisition.lock.json
python3 problem1/scripts/gem5_stats_reset.py --apply-and-build
python3 problem1/scripts/build_shared_cache_model.py --apply-and-build
git -C problem1/external/mcpat apply ../../patches/mcpat-gcc-compat.patch
make -C problem1/external/mcpat -j2 CXX=g++ CC=gcc
make -C problem1/external/hotspot -j1 SUPERLU=0
bash problem1/patches/hotspot-warning-fix/apply-hotspot-warning-fix.sh problem1/external/hotspot
python3 problem1/scripts/run_experiments.py --case blackscholes_1core_width4
python3 problem1/scripts/run_experiments.py --run --case blackscholes_1core_width4 --results-dir problem1/results/reproduced
python3 problem1/scripts/run_experiments.py --run --continue-on-error --gem5-timeout 43200 \
  --results-dir problem1/results/reproduced
python3 problem1/scripts/verify_experiments.py --results-dir problem1/results/reproduced \
  --audit-json problem1/results/reproduced/audit.json
```
"""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def verified_files(results, audit_path, matrix_bytes):
    summary_bytes = (results / "summary.json").read_bytes()
    csv_bytes = (results / "summary.csv").read_bytes()
    audit_bytes = audit_path.read_bytes()
    audit = json.loads(audit_bytes)
    require(audit["schema_version"] == 1 and audit["status"] == "PASS"
            and audit["verified_cases"] == audit["total_cases"] == 20
            and audit["errors"] == [],
            "A clean 20/20 Project 1 verification audit is required.")
    require(audit["summary_sha256"] == sha256(summary_bytes)
            and audit["summary_csv_sha256"] == sha256(csv_bytes),
            "The summary JSON or CSV SHA-256 differs from the verification audit.")

    experiment_rows = json.loads(matrix_bytes)["runs"]
    cases = {case["id"]: case for case in experiment_rows}
    expected_ids = {f"{workload}_{config}" for workload in WORKLOADS for config in CONFIGURATIONS}
    require(len(experiment_rows) == 20 and cases.keys() == expected_ids,
            "The configured experiment matrix differs from the 20 Project 1 cases.")
    require(audit["cases"].keys() == expected_ids
            and all(case["status"] == "PASS" for case in audit["cases"].values()),
            "The audit lacks a passing record for all Project 1 cases.")

    rows = read_summary(json.loads(summary_bytes), csv_bytes, cases)
    require(all(row["status"] == "complete" for row in rows.values()),
            "The verified summaries must contain 20 complete rows.")
    return {f"{RESULTS_PATH.as_posix()}/{name}": data for name, data in (
        ("summary.json", summary_bytes), ("summary.csv", csv_bytes), ("audit.json", audit_bytes),
    )}


def contained_file(root, relative):
    path = root / relative
    require(path.is_file() and path.resolve() == path, f"Missing or redirected package file: {path}")
    return path.read_bytes()


def collect_payload(project, results, audit, figures_dir):
    code_root = project / "problem1"
    matrix_path = "configs/experiments.json"
    matrix_bytes = contained_file(code_root, matrix_path)
    payload = verified_files(results, audit, matrix_bytes)
    for name in CODE_FILES:
        payload[f"problem1/{name}"] = matrix_bytes if name == matrix_path else contained_file(code_root, name)
    payload["problem1/scripts/package_submission.py"] = Path(__file__).read_bytes()
    payload["README.md"] = BUNDLE_README.encode("utf-8")
    if figures_dir is not None:
        manifest_bytes = contained_file(figures_dir, FIGURE_MANIFEST)
        manifest = json.loads(manifest_bytes)
        results_prefix = RESULTS_PATH.as_posix()
        require(manifest["schema_version"] == 1
                and manifest["summary_sha256"] == sha256(payload[f"{results_prefix}/summary.json"])
                and manifest["audit_sha256"] == sha256(payload[f"{results_prefix}/audit.json"]),
                "Figures were not generated from the bundled verified summary and audit.")
        signatures = {f"{stem}.{suffix}": signature for stem in FIGURES
                      for suffix, signature in (("pdf", b"%PDF-"), ("png", b"\x89PNG\r\n\x1a\n"))}
        require(manifest["sha256"].keys() == signatures.keys(), "Unexpected figure manifest inventory.")
        for name, signature in signatures.items():
            data = contained_file(figures_dir, name)
            require(data.startswith(signature) and sha256(data) == manifest["sha256"][name],
                    f"Invalid or changed figure: {name}")
            payload[f"problem1/figures/{name}"] = data
        payload[f"problem1/figures/{FIGURE_MANIFEST}"] = manifest_bytes
    return payload


def write_bundle(output, payload):
    manifest = "".join(f"{sha256(payload[name])}  {name}\n" for name in sorted(payload))
    members = {**payload, "SHA256SUMS": manifest.encode("utf-8")}
    target = output.open("xb")
    try:
        with target, ZipFile(target, "w") as archive:
            for name in sorted(members):
                info = ZipInfo(name)
                info.create_system = 3
                mode = 0o755 if name.endswith(".sh") else 0o644
                info.external_attr = (stat.S_IFREG | mode) << 16
                archive.writestr(info, members[name], compress_type=ZIP_DEFLATED, compresslevel=9)
    except BaseException:
        output.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=PROJECT_ROOT)
    parser.add_argument("--results-dir", type=Path, help=f"Default: PROJECT/{RESULTS_PATH.as_posix()}")
    parser.add_argument("--audit", type=Path, required=True, help="PASS JSON emitted by verify_experiments.py")
    parser.add_argument("--figures-dir", type=Path, help="Optional completed plot_results.py output")
    parser.add_argument("--output", type=Path, required=True, help="Path for the new .zip")
    args = parser.parse_args()
    project = args.project.expanduser().resolve()
    results = (args.results_dir or project / RESULTS_PATH).expanduser().resolve()
    try:
        payload = collect_payload(project, results, args.audit.expanduser(),
                                  args.figures_dir.expanduser().resolve() if args.figures_dir else None)
        write_bundle(args.output.expanduser(), payload)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, csv.Error) as error:
        print(f"Project 1 bundle refused. {error}", file=sys.stderr)
        return 1
    print(f"Project 1 bundle created at {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
