#!/usr/bin/env python3
"""Audit archived gem5 measurements and write a new JSON report.

Archived Python and shell files are hashed as data. PASS checks consistency of
the full-system O3 ROI evidence.
"""

import argparse
import datetime
from decimal import Decimal, InvalidOperation
import json
import math
from pathlib import Path, PurePosixPath
import re
import sys

# Keep this audit's imports from creating bytecode files beside source inputs.
sys.dont_write_bytecode = True

from gem5_measurement_contract import (
    GEM5_COMMIT, inspect_configuration, read_stat_blocks, require,
    select_roi_stats, sha256, stat_number, validate_events, validate_profile,
    walk_objects,
)
from run_gem5_workload import guest_errors, inspect_guest
from gem5_stats_reset import (
    PATCHED_SHA256, PATCH_SHA256, SOURCE, verify_network_reset,
)
from build_shared_cache_model import PATCH_SHA as L2_PATCH_SHA, SOURCE_AFTER as L2_SOURCE_SHA
from evidence_files import ARCHIVED_NAMES


THREADED_BOOT = "threaded_kvm_checkpoint_then_single_queue_o3"
ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError)
ARCHIVED_PROFILES = ("m2-o3-pilot.json", "m2-o3-l2-pipeline.json")


def snapshot_input_names(profile_name, profile):
    """Validate one complete input naming scheme used by the evidence writer."""
    archived = profile_name in ARCHIVED_PROFILES
    pipelined = "l2_pipeline_model" in profile["hardware"]["cache"]
    if archived:
        expected_profile = "m2-o3-l2-pipeline.json" if pipelined else "m2-o3-pilot.json"
        simulation = "m2_o3_pilot.py"
        host_sources = ("run_m2_pilot.py", "m2_contract.py", "run_m1_boot.py")
    else:
        expected_profile = "workload-shared-cache.json" if pipelined else "workload-reference.json"
        simulation = "configure_workload_simulation.py"
        host_sources = ("run_gem5_workload.py", "gem5_measurement_contract.py", "run_boot_inventory.py")
    require(profile_name == expected_profile, "Unsupported profile filename or mismatched L2 model")
    validate_profile(profile, archived=archived)
    guest = PurePosixPath(profile["execution"]["guest_script"]).name
    return (profile_name, simulation, guest, *host_sources, "resources.lock.json")


def evidence_filenames(directory, profile_name):
    """Use the same naming scheme for the main run and its boot phase."""
    archived = profile_name in ARCHIVED_PROFILES
    filenames = {}
    for current, original in ARCHIVED_NAMES.items():
        if not current.startswith("gem5-"):
            continue
        selected, other = (original, current) if archived else (current, original)
        for parent in (directory, directory / "boot"):
            path = parent / other
            require(not path.exists() and not path.is_symlink(), "Mixed evidence filenames: " + str(path))
        filenames[current] = selected
    return filenames


def regular_file(directory, relative):
    """Resolve only regular evidence members; recorded host paths are not read."""
    relative = Path(relative)
    require(not relative.is_absolute() and ".." not in relative.parts,
            "Invalid evidence-relative path: " + str(relative))
    current = directory
    for part in relative.parts:
        current = current / part
        require(not current.is_symlink(), "Symlink evidence member: " + str(relative))
    require(current.is_file(), "Missing regular evidence file: " + str(relative))
    return current


def strict_json(path):
    def pairs(items):
        obj = {}
        for key, value in items:
            require(key not in obj, "Duplicate JSON key: " + key)
            obj[key] = value
        return obj

    def constant(value):
        raise ValueError("Non-finite JSON constant: " + value)

    return json.loads(path.read_text(encoding="utf-8"),
                      object_pairs_hook=pairs, parse_constant=constant)


def compare_config_formats(config, ini_path):
    """Compare serialized fields, including ports, without stripping value spaces.

    configparser strips fixed-width MP bus names ('PCI   ') and empty QoS slots;
    preserving raw values avoids treating that parser normalization as a mismatch.
    JSON child nesting maps to named INI sections, not to direct parameters.
    """
    ini, section = {}, None
    for line in ini_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            require(section not in ini, "Duplicate INI object: " + section)
            ini[section] = {}
        elif section is not None and "=" in line:
            key, value = line.split("=", 1)
            require(key not in ini[section], "Duplicate INI parameter: " + key)
            ini[section][key] = value
        else:
            require(not line.strip() or line.lstrip().startswith(("#", ";")),
                    "Unrecognized INI line: " + line)

    objects = [obj for _, obj in walk_objects(config)]
    paths = [obj["path"] for obj in objects]
    require(len(paths) == len(set(paths)) and set(paths) == set(ini),
            "config.json/config.ini object paths differ or are duplicated")

    def representation(value):
        if isinstance(value, bool):
            return str(value).lower()
        if value is None:
            return "Null"
        if isinstance(value, dict):
            if "path" in value:
                return value["path"]
            if "peer" in value:
                return representation(value["peer"])
            raise ValueError("Unsupported JSON parameter representation")
        if isinstance(value, list):
            return " ".join(representation(item) for item in value)
        return str(value)

    def equivalent(left, right):
        if left == right:
            return True
        try:
            return Decimal(left) == Decimal(right)
        except InvalidOperation:
            return False

    children_by_parent = {path: [] for path in paths}
    for path in paths:
        if path == "root":
            continue
        parent, _, name = path.rpartition(".")
        children_by_parent[parent or "root"].append(name)
    matched, children, mismatches = 0, [], []
    for obj in objects:
        section = ini[obj["path"]]
        require(sorted(section.get("children", "").split()) == sorted(children_by_parent[obj["path"]]),
                "INI child topology differs from JSON paths: " + obj["path"])
        for key, value in obj.items():
            if key in ("cxx_class", "name", "path"):
                continue
            if key not in section:
                child_values = value if isinstance(value, list) else [value]
                require(all(isinstance(child, dict) and child.get("path") in ini
                            for child in child_values),
                        "JSON field absent from INI: " + obj["path"] + "." + key)
                children.append(obj["path"] + "." + key)
                continue
            left, right = representation(value), section[key]
            if equivalent(left, right):
                matched += 1
            else:
                mismatches.append(obj["path"] + "." + key)
        require(not (set(section) - set(obj) - {"children"}),
                "INI fields absent from JSON: " + obj["path"])
    require(not mismatches, "config.json/config.ini values differ: " + ", ".join(mismatches))
    return {"object_count": len(objects), "matching_field_count": matched,
            "child_topology_checked": True,
            "json_child_fields_represented_as_ini_sections": children,
            "scope": "Serialized parameter/type/port-peer consistency; not hardware calibration"}


def finite_number(value, name, integer=False, positive=False):
    require(isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value >= 0
            and (not positive or value > 0)
            and (not integer or isinstance(value, int)), "Invalid " + name)
    return value


def audit_evidence(evidence_dir):
    directory = Path(evidence_dir).expanduser().resolve()
    report = {
        "schema_version": 1, "purpose": "gem5_input_evidence_audit",
        "audited_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "supported_scope": "Audited full-system O3 PARSEC simsmall ROI",
        "evidence_directory": str(directory), "status": "FAIL", "checks": [],
        "errors": [], "warnings": [], "power_valid": False,
        "power_thermal_metrics_valid": False, "full_experiment_row_complete": False,
        "provenance": {"audited_file_sha256": {}, "input_snapshots": []},
        "limitations": [
            "Hashes establish internal consistency, not independent authenticity of the archive.",
            "Archived Python and shell files are read as data; only this repository's audit helpers run.",
            "Kernel, disk, gem5/guest binaries and prices.txt are not independently rehashed here.",
            "Guest output count/finite-value checks do not prove numerical-reference equivalence.",
            "Full-system ROI includes OS activity and is not calibration to a physical Intel CPU.",
            "Initial config has KVM active/O3 switched out; runtime active CPU is in the event record.",
            "ISA/MOVNTDQ, cache-policy and DRAM-organization model limitations remain.",
        ],
    }

    def attempt(name, operation):
        try:
            value = operation()
        except ERRORS as error:
            message = str(error)
            report["checks"].append({"name": name, "status": "FAIL", "detail": message})
            report["errors"].append(name + ": " + message)
            return None
        report["checks"].append({"name": name, "status": "PASS"})
        return value

    def member(name):
        path = regular_file(directory, name)
        report["provenance"]["audited_file_sha256"][str(name)] = sha256(path)
        return path

    def load_inputs():
        require(directory.is_dir(), "Evidence directory does not exist")
        profiles = sorted((directory / "inputs").glob("00-*"))
        require(len(profiles) == 1, "Expected exactly one archived measurement profile")
        profile_name = profiles[0].name[3:]
        profile = strict_json(member("inputs/" + profiles[0].name))
        require(isinstance(profile, dict), "Expected a JSON object for the measurement profile")
        base_inputs = snapshot_input_names(profile_name, profile)
        filenames = evidence_filenames(directory, profile_name)
        data = {name: strict_json(member(filenames.get(name, name))) for name in (
            "host_run.json", "gem5-request.json", "gem5-summary.json",
            "gem5-event-record.json", "gem5-config-check.json", "config.json",
        )}
        require(all(isinstance(value, dict) for value in data.values()), "Expected JSON objects for gem5 evidence")
        data["base_inputs"] = base_inputs
        data["filenames"] = filenames
        data["profile_name"] = profile_name
        data["profile"] = profile
        return data

    data = attempt("required_json_and_supported_profile", load_inputs)
    if data is None:
        report["readiness"] = {"ready_for_mapping_review": False, "mcpat_xml_ready": False}
        return report
    host, requested, summary, events, config = (
        data[name] for name in ("host_run.json", "gem5-request.json", "gem5-summary.json",
                               "gem5-event-record.json", "config.json"))
    filenames = data["filenames"]
    archived = data["profile_name"] in ARCHIVED_PROFILES
    profile = data["profile"]
    report["requested_profile"] = profile
    report["provenance"]["host_run"] = host
    report["provenance"]["audit_code_sha256"] = {
        name: sha256(Path(__file__).resolve().parent / name)
        for name in (Path(__file__).name, "gem5_measurement_contract.py", "run_gem5_workload.py",
                     "gem5_stats_reset.py", "evidence_files.py", "build_shared_cache_model.py")
    }

    def audit_input_hashes():
        recorded = host["input_sha256"]
        base_names = data["base_inputs"]
        require(isinstance(recorded, dict) and len(recorded) >= len(base_names),
                "Expected the seven base input snapshots and any declared additional inputs")
        by_basename = {}
        for path, digest in recorded.items():
            name = PurePosixPath(path).name
            require(name not in by_basename, "Duplicate recorded input basename: " + name)
            require(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest),
                    "Invalid recorded input SHA-256: " + name)
            by_basename[name] = (path, digest)
        guest_name = base_names[2]
        require(set(base_names).issubset(by_basename), "Missing base input snapshot names")
        snapshot_dir = directory / "inputs"
        require(snapshot_dir.is_dir() and not snapshot_dir.is_symlink(), "Invalid input snapshot directory")
        for index, name in enumerate(base_names):
            regular_file(directory, "inputs/{:02d}-{}".format(index, name))
        for name, (original, recorded_hash) in by_basename.items():
            candidates = [path for path in snapshot_dir.iterdir()
                          if re.fullmatch(r"[0-9]+-" + re.escape(name), path.name)]
            require(len(candidates) == 1, "Missing or ambiguous input snapshot: " + name)
            relative = candidates[0].relative_to(directory).as_posix()
            actual = sha256(member(relative))
            report["provenance"]["input_snapshots"].append({
                "snapshot": relative, "recorded_host_path": original,
                "recorded_sha256": recorded_hash, "actual_sha256": actual,
            })
            require(actual == recorded_hash, "Input SHA-256 mismatch: " + relative)
        require(requested["profile"] == profile, "Requested profile differs from snapshot")
        require(requested["profile_sha256"] == by_basename[data["profile_name"]][1],
                "Requested profile hash differs")
        require(requested["guest_script_sha256"] == by_basename[guest_name][1],
                "Requested guest script hash differs")
        require(requested["resource_lock"] == strict_json(member("inputs/06-resources.lock.json")),
                "Requested resource lock differs from snapshot")
        readfiles = sorted(directory.glob("readfile_*"))
        require(len(readfiles) == 1, "Expected exactly one saved guest readfile")
        require(sha256(member(readfiles[0].name)) == by_basename[guest_name][1],
                "Guest readfile differs from script snapshot")
        require(host["gem5_source_head"] == GEM5_COMMIT, "Unexpected gem5 source pin")
        return True

    input_hashes_ok = attempt("input_snapshot_hashes_and_requested_metadata", audit_input_hashes)

    def audit_configuration():
        actual, errors = inspect_configuration(member("config.json"), profile)
        require(not errors, "; ".join(errors))
        recorded = data["gem5-config-check.json"]
        require(recorded.get("status") == "PASS" and recorded.get("errors") == [],
                "Recorded config check did not pass")
        require(actual == recorded["actual"] == summary["configuration"],
                "Recomputed configuration differs from check/summary")
        report["configuration_check"] = actual
        objects = [obj for _, obj in walk_objects(config)]
        report["selected_configuration"] = {
            "cpu": [obj for obj in objects if obj["type"] == "BaseO3CPU"][0],
            "caches": [obj for obj in objects if obj["type"] == "RubyCache"],
            "memory_interfaces": [obj for obj in objects if obj["type"] == "DRAMInterface"],
            "voltage_domains": [obj for obj in objects if obj["type"] == "VoltageDomain"],
            "clock_period_ticks": actual["clock_period_ticks"],
            "effective_clock_hz": actual["effective_clock_hz"],
            "voltage_note": "Recorded gem5 voltage is not approval of a McPAT process/voltage assumption.",
        }
        return actual

    actual = attempt("requested_architecture_and_recorded_configuration", audit_configuration)
    formats = attempt("config_json_ini_consistency", lambda: compare_config_formats(config, member("config.ini")))
    if formats is not None:
        report["configuration_format_comparison"] = formats

    def audit_events():
        validate_events(events)
        require(events == summary["event_record"], "Event record differs from summary")
        lines = member(filenames["gem5-events.jsonl"]).read_text(encoding="utf-8").splitlines()
        require([json.loads(line) for line in lines] == events["events"],
                "JSONL events differ from final event record")
        cpus = events["active_cpu_paths"]
        objects = [obj for _, obj in walk_objects(config)]
        require(set(cpus) == {obj["path"] for obj in objects if obj["type"] == "BaseO3CPU"}
                and len(cpus) == profile["hardware"]["cores"],
                "Runtime active CPUs do not match the serialized O3 objects")
        elapsed = [finite_number(event["host_elapsed_seconds"], "event host elapsed")
                   for event in events["events"]]
        require(elapsed == sorted(elapsed), "Event host elapsed is not monotonic")
        report["event_record"] = events
        return True

    event_ok = attempt("runtime_event_sequence_and_active_cpu", audit_events)

    def audit_bootstrap():
        """Check the exact checkpoint handover before trusting a split-run ROI."""
        require(event_ok is True, "Runtime event audit must pass first")
        manifest = strict_json(member("bootstrap_manifest.json"))
        boot, snapshot, restore = (manifest[key] for key in ("boot", "checkpoint", "restore"))
        cores = profile["hardware"]["cores"]
        require(manifest["schema_version"] == 1 and manifest["status"] == "PASS"
                and manifest["method"] == THREADED_BOOT and manifest["cores"] == cores,
                "Bootstrap manifest does not match the requested run")
        require(manifest["guest_script_sha256"] == requested["guest_script_sha256"],
                "Bootstrap ran a different launcher")
        switch = events["events"][0]
        require(boot["switch_event"] == switch and boot["returncode"] == restore["returncode"] == 0,
                "Bootstrap does not hand over the recorded O3 switch")
        tick = snapshot["tick"]
        require(switch["switch_complete_tick"] <= tick < events["events"][1]["tick"]
                and tick == restore["checkpoint_tick"],
                "Restore checkpoint does not fall between O3 switch and WORKBEGIN")
        boot_event_name = "boot/" + filenames["gem5-event-record.json"]
        restore_name = filenames["gem5-restore.json"]
        for phase, required in ((boot, {"boot/config.json", "boot/console.txt", boot_event_name}),
                                (restore, {"config.json", filenames["gem5-events.jsonl"], restore_name,
                                           "board.pc.com_1.device", "board.pc.com_1.device.restore"})):
            hashes = phase["evidence_sha256"]
            require(required <= hashes.keys(), "Required phase evidence hashes are absent")
            for name, digest in hashes.items():
                require(sha256(member(name)) == digest, "Bootstrap evidence hash differs: " + name)
        boot_config_path = directory / "boot/config.json"
        boot_config = strict_json(boot_config_path)
        _, boot_errors = inspect_configuration(boot_config_path, profile, phase="boot")
        require(not boot_errors, "; ".join(boot_errors))
        boot_objects = [obj for _, obj in walk_objects(boot_config)]
        require(boot_config["sim_quantum"] == boot["sim_quantum_ticks"] > 0
                and sorted(obj["eventq_index"] for obj in boot_objects if obj["type"] == "X86KvmCPU")
                == list(range(1, cores + 1)), "Boot did not use native per-KVM-core event queues")
        require(config["sim_quantum"] == 0 and all(obj["eventq_index"] == 0
                for _, obj in walk_objects(config)), "Restored O3 ROI must run with zero quantum on queue 0")
        boot_console_path = directory / "boot/console.txt"
        boot_console = inspect_guest(boot_console_path, archived=archived)
        require(boot_console["markers"].get("WORKLOAD_SWITCH_REQUEST=1") == 1
                and not any(name.startswith(("WORKLOAD_BENCHMARK_EXIT_CODE", "WORKLOAD_GUEST_END"))
                            for name in boot_console["markers"])
                and b"[HOOKS]" not in boot_console_path.read_bytes(), "Unexpected benchmark activity during boot")
        boot_record = strict_json(directory / boot_event_name)
        restore_record = strict_json(directory / restore_name)
        require(boot_record["status"] == "CHECKPOINT_WRITTEN" and boot_record["events"] == [switch] and
                boot_record["checkpoint_tick"] == restore_record["checkpoint_tick"] == tick,
                "Bootstrap and restore event records differ from the manifest")
        root = PurePosixPath(snapshot["directory"])
        checkpoint_paths = snapshot["files"]
        require("m5.cpt" in checkpoint_paths, "Checkpoint state file is absent")
        size = 0
        for name, item in checkpoint_paths.items():
            path = member(str(root / name))
            actual_size = path.stat().st_size
            require(actual_size == item["size_bytes"] and sha256(path) == item["sha256"],
                    "Checkpoint evidence differs: " + name)
            size += actual_size
        require(size == snapshot["total_bytes"], "Checkpoint total size differs")
        state = (directory / root / "m5.cpt").read_text(encoding="utf-8")
        contexts = set(re.findall(r"^\[(board\.processor\.[^\]]+\.core\.xc\.0)\]$", state, re.M))
        require(contexts == {path + ".xc.0" for path in events["active_cpu_paths"]},
                "Checkpoint does not hold exactly the active O3 CPU contexts")
        require(re.findall(r"^curTick=(\d+)$", state, re.M) == [str(tick)],
                "Checkpoint serialized tick differs")
        require(re.findall(r"^cache_trace_size=(\d+)$", state, re.M) == ["0"],
                "KVM bootstrap unexpectedly saved Ruby timing-cache state")
        report["bootstrap"] = manifest

    if profile["execution"].get("boot_strategy") == THREADED_BOOT:
        attempt("threaded_boot_checkpoint_and_single_queue_restore", audit_bootstrap)

    def audit_roi():
        require(event_ok is True, "Runtime event audit must pass first")
        metrics, selected = select_roi_stats(member("stats.txt"), events)
        roi_path = member("roi_stats.txt")
        require(roi_path.read_bytes() == selected.encode("utf-8"),
                "roi_stats.txt is not the uniquely selected ROI block")
        metrics["roi_stats_sha256"] = sha256(roi_path)
        recorded = summary["roi_measurement"]
        additive_fields = {"core_cycles", "architectural_instructions", "architectural_ipc"}
        # Historical one-core summaries already contain these in their CPU entry.
        if profile["hardware"]["cores"] == 1 and additive_fields.isdisjoint(recorded):
            metrics = {name: value for name, value in metrics.items() if name not in additive_fields}
        require(metrics == recorded,
                "Recomputed ROI metrics/hash differ from the gem5 summary")
        report["roi_measurement"] = metrics
        blocks = read_stat_blocks(directory / "stats.txt")
        stats = blocks[metrics["statistics_dump_index"]][0]
        report["statistics_dumps"] = [
            {"index": index, "finalTick": stat_number(values, "finalTick", integer=True),
             "simTicks": stat_number(values, "simTicks", integer=True),
             "selected_roi": index == metrics["statistics_dump_index"]}
            for index, (values, _) in enumerate(blocks)
        ]
        return stats

    stats = attempt("unique_roi_bytes_hash_and_summary_metrics", audit_roi)

    def audit_guest():
        paths = sorted(directory.rglob("*.device"))
        consoles = [inspect_guest(member(path.relative_to(directory)), archived=archived) for path in paths]
        candidates = [item for item in consoles if item["markers"].get("WORKLOAD_GUEST_BEGIN", 0)]
        require(len(candidates) == 1, "Expected exactly one gem5 benchmark console")
        guest = candidates[0]
        errors = guest_errors(guest, profile)
        require(not errors, "; ".join(errors))
        relative = Path(guest["path"]).relative_to(directory)
        guest["path"] = str(PurePosixPath(summary["output_directory"]) / relative.as_posix())
        recorded_guest = summary["guest"]
        prefix = "M2_" if archived else "WORKLOAD_"
        markers = recorded_guest["markers"]
        require(isinstance(markers, dict) and all(key.startswith(prefix) for key in markers),
                "Summary guest markers use an unexpected protocol")
        normalized_markers = {"WORKLOAD_" + key[len(prefix):]: count for key, count in markers.items()}
        require(guest == dict(recorded_guest, markers=normalized_markers), "Guest evidence differs from summary")
        report["guest_validation"] = {"console": relative.as_posix(),
                                      "check_count": len(guest["checks"]),
                                      "artifact_info": guest["info"]}

    attempt("guest_completion_and_summary", audit_guest)

    def audit_summary_status():
        require(summary["status"] == "PASS" and summary["errors"] == []
                and summary["gem5_returncode"] == 0
                and summary["o3_roi_verified"] is True
                and summary["performance_pilot_valid"] is True,
                "Summary does not describe a successfully completed gem5 measurement")
        require(summary["run_id"] == profile["run_id"]
                and summary["purpose"] == profile["purpose"], "Summary identifies a different pilot")
        require(summary["power_thermal_metrics_valid"] is False
                and summary["full_experiment_row_complete"] is False,
                "The gem5 summary unexpectedly claims completed power/thermal estimates")
        seconds = finite_number(summary["host_elapsed_seconds"], "host elapsed", positive=True)
        rss = finite_number(summary["sampled_peak_gem5_rss_bytes"], "sampled peak RSS", integer=True)
        if event_ok:
            require(seconds >= events["events"][-1]["host_elapsed_seconds"],
                    "Whole-run host elapsed is shorter than the last event's elapsed time")
        report["host_observations"] = {
            "elapsed_seconds": seconds, "sampled_peak_gem5_rss_bytes": rss,
            "sampled_peak_gem5_rss_MiB": rss / 1024 ** 2,
            "scope": "Runner-recorded elapsed and sampled gem5 RSS; not independent timing or WSL total.",
        }

    attempt("summary_status_and_host_observations", audit_summary_status)

    def audit_timebases():
        require(stats is not None and actual is not None, "ROI/config audits must pass first")
        cpus = events["active_cpu_paths"]
        per_core = []
        suppressed = {}
        for cpu in cpus:
            cycles = stat_number(stats, cpu + ".numCycles", integer=True, positive=len(cpus) == 1)
            timing = {}
            for suffix in ("idleCycles", "quiesceCycles"):
                key = cpu + "." + suffix
                if key in stats:
                    timing[suffix] = stat_number(stats, key, integer=True)
                else:
                    # These two O3 scalars have self-prerequisites at the source pin.
                    timing[suffix] = 0
                    suppressed[key] = "src/cpu/o3/cpu.cc:355-359; prereq(self)"
            idle = timing["idleCycles"]
            quiesce = timing["quiesceCycles"]
            require(idle <= cycles, "idleCycles exceeds O3 numCycles")
            per_core.append({"path": cpu, "o3_numCycles": cycles, "o3_quiesceCycles": quiesce,
                             "o3_idleCycles_already_in_numCycles": idle,
                             "o3_numCycles_minus_idleCycles": cycles - idle})
        ticks = report["roi_measurement"]["roi_ticks"]
        period = actual["clock_period_ticks"]
        if len(cpus) == 1:
            require((cycles + quiesce) * period == ticks,
                    "ROI elapsed ticks != (numCycles + quiesceCycles) * clock period")
        report["timebases"] = {
            "roi_ticks": ticks, "tick_frequency_hz": report["roi_measurement"]["tick_frequency_hz"],
            "roi_seconds": report["roi_measurement"]["roi_seconds"],
            "clock_period_ticks": period, "effective_clock_hz": actual["effective_clock_hz"],
            "roi_elapsed_cycles": str(Decimal(ticks) / period) if ticks % period else ticks // period,
            "cpus": per_core,
            "identity": "The global ROI tick interval supplies the common modeled elapsed time.",
            "power_timebase": "Use complete ROI seconds after mapping review; do not use host time or numCycles/frequency as full elapsed time.",
        }
        if len(cpus) == 1:
            report["timebases"].update({key: value for key, value in per_core[0].items() if key != "path"})
        if suppressed:
            report["timebases"]["source_suppressed_zero_cycles"] = suppressed

    attempt("single_core_roi_cycle_accounting", audit_timebases)

    event_list = events.get("events", [])
    probe = (event_list[1].get("network_reset_probe")
             if isinstance(event_list, list) and len(event_list) > 1
             and isinstance(event_list[1], dict) else None)
    corrected_run_declared = (
        probe is not None or "statistics_reset_build" in host
        or "network_reset_check" in summary or "network_roi_activity_valid" in summary
        or (directory / filenames["gem5-network-reset.json"]).exists()
        or any((directory / ("inputs/" + name)).exists() for name in (
            "07-gem5_stats_reset.py", "08-gem5-simple-network-stats-reset.patch",
            "09-gem5-stats-reset-build.json")))

    def audit_corrected_network():
        require(input_hashes_ok is True and event_ok is True and stats is not None,
                "Input hash, event and ROI audits must pass before corrected network verification")
        require(probe == "before_and_after", "Corrected-run evidence lacks the WORKBEGIN reset probe marker")
        l2_pipeline = profile["hardware"]["cache"].get("l2_pipeline_model")
        if l2_pipeline:
            manifest_name = "inputs/13-l2-pipeline-build-current.json"
            expected = {"schema_version": 1, "status": "COMPLETE", "source_head": GEM5_COMMIT,
                        "patch_sha256": L2_PATCH_SHA, "source_sha256": L2_SOURCE_SHA,
                        "switch_sha256": PATCHED_SHA256}
            patch_checks = {
                "inputs/11-gem5-mesi-l2-pipelined-hit.patch": L2_PATCH_SHA,
                "inputs/12-MESI_Two_Level-L2cache.sm": L2_SOURCE_SHA,
            }
            source_names = {SOURCE, "src/mem/ruby/protocol/MESI_Two_Level-L2cache.sm"}
        else:
            manifest_name = "inputs/09-gem5-stats-reset-build.json"
            expected = {"schema_version": 1, "status": "BUILT", "gem5_source_head": GEM5_COMMIT,
                        "patch_sha256": PATCH_SHA256, "patched_source_sha256": PATCHED_SHA256,
                        "architecture_parameters_changed": False}
            patch_checks = {}
            source_names = {SOURCE}
        manifest = strict_json(member(manifest_name))
        require(all(manifest.get(key) == value for key, value in expected.items()),
                "Build manifest does not identify the required source/patch fix")
        host_manifest = dict(host["statistics_reset_build"])
        if "built_at_utc" in manifest and "built_at_utc" in host_manifest:
            require(datetime.datetime.fromisoformat(host_manifest["built_at_utc"]) ==
                    datetime.datetime.fromisoformat(manifest["built_at_utc"]), "Build timestamp differs")
            host_manifest["built_at_utc"] = manifest["built_at_utc"]
        require(host_manifest == manifest, "Host build record differs from the archived build manifest")
        binary_hash = host.get("gem5_binary_sha256")
        require(isinstance(binary_hash, str) and re.fullmatch(r"[0-9a-f]{64}", binary_hash)
                and manifest.get("gem5_binary_sha256") == binary_hash,
                "Run's recorded binary hash differs from the reset-fix build manifest")
        require(set(host["gem5_tracked_changes"].splitlines()) == source_names,
                "Corrected-run source changes differ from the expected patches")
        patch_checks["inputs/08-gem5-simple-network-stats-reset.patch"] = PATCH_SHA256
        hashed_snapshots = {item["snapshot"] for item in report["provenance"]["input_snapshots"]}
        required_snapshots = {manifest_name, "inputs/07-gem5_stats_reset.py", *patch_checks}
        if l2_pipeline:
            helper = ("m2_l2_build.py" if data["profile_name"] in ARCHIVED_PROFILES
                      else "build_shared_cache_model.py")
            required_snapshots.add("inputs/10-" + helper)
        require(required_snapshots <= hashed_snapshots,
                "Corrected-run proof files must be covered by the recorded input hashes")
        for name, digest in patch_checks.items():
            require(sha256(member(name)) == digest, "Archived patch/source fingerprint differs: " + name)
        recomputed = verify_network_reset(member("stats.txt"), events, member("config.json"))
        recorded = strict_json(member(filenames["gem5-network-reset.json"]))
        require(recomputed == recorded == summary.get("network_reset_check"),
                "Recomputed network reset proof differs from the standalone check or summary")
        require(summary.get("network_roi_activity_valid") is True,
                "Corrected-run summary does not mark network ROI forwarding activity valid")
        return {
            "build_manifest": manifest, "runtime_check": recomputed,
            "binary_provenance_scope": "Archived build manifest and run record have the same binary SHA-256. The executable is not present and was not independently rehashed by this audit.",
            "helper_policy": "Current trusted repository helper recomputed the probe; archived helper code was not executed.",
        }

    network_proof = (attempt("corrected_network_reset_proof", audit_corrected_network)
                     if corrected_run_declared else None)
    if network_proof is not None:
        report["network_reset_proof"] = network_proof
    network_valid = network_proof is not None and not report["errors"]

    if stats is not None:
        cpus = tuple(cpu + "." for cpu in events["active_cpu_paths"])
        usable = {key: value for key, value in stats.items() if ".power_state." not in key}
        report["raw_activity"] = {
            "encoding": "Exact stat value tokens as strings; NaN ratios remain strings. Missing fields are not zero.",
            "mapping_status": "Unmapped gem5 counters, not McPAT activity inputs",
            "cpu": {key: value for key, value in usable.items() if key.startswith(cpus)},
            "ruby_cache_controllers": {key: value for key, value in usable.items()
                                       if key.startswith(("board.cache_hierarchy.ruby_system.l1_controllers",
                                                          "board.cache_hierarchy.ruby_system.l2_controllers"))},
            "memory": {key: value for key, value in usable.items() if key.startswith("board.memory.")},
        }
        report["raw_network_diagnostics"] = {
            # Reset-valid forwarding counters still require a McPAT mapping.
            "mcpat_mapping_valid": False,
            "forwarding_totals_roi_valid": network_valid,
            "reset_status": ("verified_before_and_after" if network_valid
                             else "reset_unverified_or_known_invalid"),
            "reason": ("Recorded build provenance and independently recomputed WORKBEGIN reset proof passed."
                       if network_valid else "The pinned SimpleNetwork Switch reset omits the base Group reset, so subordinate throttle/message counters can retain pre-ROI traffic. A corrected source/build manifest alone is insufficient without reset verification for that execution."),
            "policy": "Raw network values remain diagnostic. Only explicitly verified forwarding totals are promoted; they are not McPAT flit/router energy inputs. Never substitute missing values with zero.",
            "verified_roi_forwarding_totals": (network_proof["runtime_check"]["totals"]["roi"]
                                                if network_valid else None),
            "counters": {key: value for key, value in usable.items()
                         if key.startswith("board.cache_hierarchy.ruby_system.network.")},
        }
        excluded = {key: value for key, value in stats.items() if ".power_state." in key}
        report["power_state_counter_policy"] = {
            "excluded_from_activity_mapping_count": len(excluded),
            "valid_roi_timebase": False,
            "reason": "Some state residency values span absolute/state lifetimes despite ROI stats reset. No power-state duration is used to derive ROI power/energy.",
            "examples_equal_to_absolute_finalTick": [key for key, value in excluded.items()
                                                    if value == stats["finalTick"]],
        }

    report["warnings"] = [
        {"code": "M3_MAPPING_PENDING", "message": "McPAT field semantics, missing activities and model assumptions need review; this is not an evidence-audit failure."},
        {"code": "POWER_STATE_COUNTERS_EXCLUDED", "message": "State residency counters are not assumed to cover only the ROI and are excluded from exported activity tables."},
        {"code": "GIT_STATUS_AT_RUN_ONLY", "message": "Recorded project HEAD/status describe execution time, not current local or remote Git state."},
    ]
    if network_valid:
        report["warnings"].append({"code": "NOC_FORWARDING_NOT_MCPAT_MAPPING",
                                   "message": "The reset proof validates forwarding counters, not a McPAT router/flit/energy mapping or every network statistic."})
    else:
        report["warnings"].append({"code": "NOC_RESET_UNVERIFIED_OR_INVALID",
                                   "message": "Network counters are diagnostic-only until the reset fix, recorded build/run binary identity and the execution's reset boundary are verified."})
    report["status"] = "FAIL" if report["errors"] else "PASS"
    report["readiness"] = {
        "ready_for_mapping_review": report["status"] == "PASS", "mcpat_xml_ready": False,
        "noc_roi_activity_valid": network_valid,
        "remaining": ([] if network_valid else ["Verify corrected NoC reset, recorded build/run binary identity and this execution's reset boundary"]) +
                     ["Audit gem5-to-McPAT counter semantics and missing inputs",
                      "Disclose process/voltage/leakage-temperature and component assumptions",
                      "Validate generated McPAT XML and output before reporting power"],
    }
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True,
                        help="Existing gem5 evidence directory (read-only)")
    parser.add_argument("--output", type=Path, required=True,
                        help="New audit JSON path; parent must exist, overwrite refused")
    args = parser.parse_args(argv)
    output = args.output.expanduser().absolute()
    try:
        require(not output.exists() and not output.is_symlink(), "Output already exists: " + str(output))
        report = audit_evidence(args.evidence_dir)
        # Serialize before opening, so serialization failures cannot leave a partial report.
        encoded = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        with output.open("x", encoding="utf-8") as handle:
            handle.write(encoded)
    except ERRORS as error:
        print("ERROR: " + str(error), file=sys.stderr)
        return 2
    print("M3_EVIDENCE_AUDIT=" + report["status"])
    print("POWER_VALID=NO; MCPAT_XML_READY=NO")
    print("AUDIT_REPORT=" + str(output))
    for error in report["errors"]:
        print("CHECK_FAILED: " + error)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
