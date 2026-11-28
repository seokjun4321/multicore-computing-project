#!/usr/bin/env python3
"""Validate a finished single-core gem5 run whose original supervisor exited early."""

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tempfile

from audit_gem5_evidence import audit_evidence, regular_file, strict_json
from evidence_files import ARCHIVED_NAMES, evidence_path
from gem5_measurement_contract import require, sha256, write_json
from run_gem5_workload import analyze


IDENTITY = ("pid", "process_start_ticks", "boot_id", "executable", "command", "outdir")
ORIGINAL_OUTPUTS = (
    "host_run.json", "gem5-request.json", "gem5-event-record.json", "gem5-events.jsonl",
    "gem5-config-check.json", "config.json", "config.ini", "gem5.log", "stats.txt",
)
RECOVERY_RECORD = "orphan_recovery.json"
EXIT_WITNESS = "orphan-exit-witness.jsonl"
RSS_OBSERVATION = "orphan-rss-observation.txt"


def recorded_time(record, name):
    value = datetime.datetime.fromisoformat(record[name])
    require(value.tzinfo is not None, f"Missing time zone in {name}")
    return value


def verify_kernel_exit(source, host, observation_bytes, *, log_directory=None):
    observations = [json.loads(line) for line in observation_bytes.splitlines()]
    relevant = [item for item in observations if item.get("outdir") == str(source)]
    require([item["event"] for item in relevant] == ["attached", "kernel_exit", "reaped"],
            "No complete kernel exit observation for the original output directory")
    attached, exiting, reaped = relevant
    identity = {key: attached[key] for key in IDENTITY}
    require(all({key: item[key] for key in IDENTITY} == identity for item in relevant),
            "The observed kernel exit belongs to a different process")
    require(type(identity["pid"]) is int and identity["pid"] > 1
            and identity["process_start_ticks"] > 0 and identity["boot_id"],
            "Kernel exit observation lacks a process identity")
    require(identity["command"] == host["command"]
            and identity["executable"] == host["command"][0],
            "The observed process does not match the saved gem5 command")
    log = regular_file(log_directory or source, "gem5.log").read_text(encoding="utf-8", errors="replace")
    logged_pids = re.findall(r"^gem5 executing on [^\n]+, pid (\d+)\s*$", log, re.M)
    require(logged_pids == [str(identity["pid"])], "The gem5 log does not match the observed PID")
    require(type(reaped["wait_status"]) is int and exiting["wait_status"] == reaped["wait_status"]
            == reaped["exit_event_status"], "The Linux exit event and final wait status differ")
    returncode = os.waitstatus_to_exitcode(reaped["wait_status"])
    require(returncode == reaped["returncode"] == 0, f"gem5 did not exit normally with code 0 ({returncode})")
    times = [recorded_time(host, "started_at_utc")]
    times.extend(recorded_time(item, "observed_at_utc") for item in relevant)
    require(times == sorted(times) and times[2] > times[0], "Inconsistent observed process times")
    return relevant, returncode, (times[2] - times[0]).total_seconds()


def rss_observation(records, sidecar):
    for record in reversed(records):
        value = record.get("vmhwm_bytes")
        if type(value) is int and value > 0:
            label = "at Linux exit" if record["event"] == "kernel_exit" else "at witness attachment"
            return value, f"Kernel VmHWM {label}."
    require(sidecar is not None, "The witness did not record VmHWM. Supply the independent RSS observation.")
    pid = records[0]["pid"]
    text = sidecar.decode("utf-8")
    readings = re.findall(rf"^/proc/{pid}/status:VmHWM:[ \t]+(\d+) kB\s*$", text, re.M)
    require(len(readings) == 1 and int(readings[0]) > 0, "Expected one /proc VmHWM sample for the observed PID")
    return int(readings[0]) * 1024, "Kernel VmHWM recorded while gem5 was running after supervisor loss."


def archived_inputs(directory, host):
    verified = {}
    for original, digest in host["input_sha256"].items():
        name = PurePosixPath(original).name
        matches = [entry for entry in (directory / "inputs").iterdir()
                   if re.fullmatch(r"[0-9]+-" + re.escape(name), entry.name)]
        require(len(matches) == 1, f"Missing or ambiguous archived input for {name}")
        snapshot = regular_file(directory, "inputs/" + matches[0].name)
        require(str(snapshot) not in verified and sha256(snapshot) == digest,
                f"Archived input does not match the original SHA-256 for {name}")
        verified[str(snapshot)] = digest
    return verified


def verify_recovered_exit(directory):
    """Reconcile the preserved kernel observer records with this recovered run."""
    proof_path = regular_file(directory, RECOVERY_RECORD)
    witness_path = regular_file(directory, EXIT_WITNESS)
    proof = strict_json(proof_path)
    require(proof["schema_version"] == 1 and set(proof["raw_sha256"]) == {evidence_path(directory, name).name for name in ORIGINAL_OUTPUTS},
            "Incomplete interrupted-run provenance")
    files = {RECOVERY_RECORD: sha256(proof_path), EXIT_WITNESS: sha256(witness_path)}
    require(files[EXIT_WITNESS] == proof["exit_witness_input_sha256"],
            "Archived exit witness SHA-256 differs")
    for name, digest in proof["raw_sha256"].items():
        require(sha256(regular_file(directory, name)) == digest,
                "Recovered raw output differs: " + name)

    memory = None
    if proof["memory_sidecar_sha256"] is not None:
        sidecar = regular_file(directory, RSS_OBSERVATION)
        files[RSS_OBSERVATION] = sha256(sidecar)
        require(files[RSS_OBSERVATION] == proof["memory_sidecar_sha256"],
                "Archived memory observation SHA-256 differs")
        memory = sidecar.read_bytes()
    host = strict_json(regular_file(directory, "host_run.json"))
    original = Path(proof["original_run_directory"])
    records, code, elapsed = verify_kernel_exit(original, host, witness_path.read_bytes(),
                                                 log_directory=directory)
    rss, _ = rss_observation(records, memory)
    summary = strict_json(regular_file(directory, evidence_path(directory, "gem5-summary.json").name))
    require(records == proof["exit_witness_records"] and code == summary["gem5_returncode"]
            and elapsed == summary["host_elapsed_seconds"] and rss == summary["sampled_peak_gem5_rss_bytes"],
            "Interrupted-run observation disagrees with the recovered summary")
    return files


def recover(source, destination, witness, memory):
    require(source.is_dir() and not evidence_path(source, "gem5-summary.json").exists(),
            "Recovery requires an original run without a supervisor summary")
    require(source.parent == destination.parent and source != destination,
            "Place the recovered evidence in a new sibling directory")
    require(not destination.exists() and not destination.is_symlink(), "Recovery destination already exists")

    host = strict_json(regular_file(source, "host_run.json"))
    profile = strict_json(regular_file(source, evidence_path(source, "gem5-request.json").name))["profile"]
    require(profile["hardware"]["cores"] == 1 and not host.get("bootstrap_manifest"),
            "Only the single-process, one-core gem5 run can be recovered here")
    witness_bytes = witness.read_bytes()
    records, returncode, elapsed = verify_kernel_exit(source, host, witness_bytes)
    memory_bytes = memory.read_bytes() if memory else None
    rss, rss_note = rss_observation(records, memory_bytes)
    events = strict_json(regular_file(source, evidence_path(source, "gem5-event-record.json").name))
    require(events["status"] == "COMPLETE" and elapsed >= events["events"][-1]["host_elapsed_seconds"],
            "gem5 did not record a complete event chain within the observed host interval")
    archived_inputs(source, host)
    raw_names = [evidence_path(source, name).name for name in ORIGINAL_OUTPUTS]
    original_hashes = {name: sha256(regular_file(source, name)) for name in raw_names}

    # Publish only after the normal analyzer and the full downstream evidence audit both pass.
    quarantine = Path(tempfile.mkdtemp(prefix=f".{destination.name}-validate-", dir=destination.parent))
    work = quarantine / "evidence"
    print("Recovery validation directory:", quarantine, flush=True)
    shutil.copytree(source, work, symlinks=True)
    require(all(sha256(regular_file(work, name)) == digest for name, digest in original_hashes.items()),
            "A copied original output differs from the completed simulation")
    summary = analyze(work, profile, returncode, None, elapsed, rss, archived_inputs(work, host))
    summary["output_directory"] = str(destination)
    if summary["guest"] is not None:
        relative_console = Path(summary["guest"]["path"]).relative_to(work)
        summary["guest"]["path"] = str(destination / relative_console)
    summary["rss_note"] = rss_note + " A pre-exit reading is a lower bound for the full run."
    summary["host_elapsed_note"] = "Wall time from original launch record to witnessed Linux exit event."
    summary_name = ("gem5-summary.json" if (work / "gem5-request.json").is_file()
                    else ARCHIVED_NAMES["gem5-summary.json"])
    write_json(work / summary_name, summary)
    (work / EXIT_WITNESS).write_bytes(witness_bytes)
    if memory_bytes is not None:
        (work / RSS_OBSERVATION).write_bytes(memory_bytes)
    write_json(work / RECOVERY_RECORD, {
        "schema_version": 1,
        "original_run_directory": str(source),
        "raw_sha256": original_hashes,
        "exit_witness_records": records,
        "exit_witness_input_sha256": hashlib.sha256(witness_bytes).hexdigest(),
        "memory_sidecar_sha256": hashlib.sha256(memory_bytes).hexdigest() if memory_bytes else None,
        "rss_scope": summary["rss_note"],
        "elapsed_scope": summary["host_elapsed_note"],
    })
    require(summary["status"] == "PASS", "; ".join(summary["errors"]))
    verify_recovered_exit(work)

    audit = audit_evidence(work)
    require(audit["status"] == "PASS", "; ".join(audit["errors"]))
    require(not destination.exists() and not destination.is_symlink(), "Recovery destination appeared during audit")
    work.rename(destination)
    quarantine.rmdir()
    print("Recovered and audited:", destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("recovered", type=Path)
    parser.add_argument("--witness", required=True, type=Path, help="Kernel exit observation JSON Lines file")
    parser.add_argument("--rss-observation", type=Path, help="Optional saved /proc VmHWM sample")
    args = parser.parse_args()
    source = args.original.resolve(strict=True)
    destination = args.recovered.absolute()
    recover(source, destination, args.witness, args.rss_observation)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        sys.exit(f"Recovery refused: {error}")
