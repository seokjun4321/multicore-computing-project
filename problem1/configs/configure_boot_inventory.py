#!/usr/bin/env python3
"""gem5 v24.1.0.3: temporary KVM boot/file inventory; no benchmark or ROI run."""

import argparse
import hashlib
import json
from pathlib import Path
import re

import m5
from _m5 import core as gem5_core
from gem5.coherence_protocol import CoherenceProtocol
from gem5.components.boards.x86_board import X86Board
from gem5.components.cachehierarchies.ruby.mesi_two_level_cache_hierarchy import (
    MESITwoLevelCacheHierarchy,
)
from gem5.components.memory.simple import SingleChannelSimpleMemory
from gem5.components.processors.cpu_types import CPUTypes
from gem5.components.processors.simple_processor import SimpleProcessor
from gem5.isas import ISA
from gem5.resources.resource import DiskImageResource, KernelResource
from gem5.simulate.exit_event import ExitEvent
from gem5.simulate.simulator import Simulator
from gem5.utils.requires import requires

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def project_path(value):
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def write_record(path, record):
    # The host runner creates a new outdir; never replace earlier run records.
    with path.open("x", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, default=Path(__file__).with_name("boot-inventory.json"))
    args = parser.parse_args()
    profile_path = args.profile.expanduser().resolve()
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    require(profile.get("schema_version") == 1
            and profile.get("purpose") == "configure_boot_inventory_only", "Not a boot inventory profile")
    hardware, execution = profile["hardware"], profile["execution"]
    require(hardware["isa"] == "X86" and hardware["cpu_type"] == "KVM"
            and hardware["cores"] == 1 and hardware["threads_per_core"] == 1
            and hardware["coherence_protocol"] == "MESI_Two_Level"
            and hardware["memory"]["model"] == "SingleChannelSimpleMemory",
            "This configuration supports only the disclosed single-core KVM boot profile")
    require(execution["use_perf"] is False and execution["benchmark_execution"] is False
            and execution["roi_measurement"] is False, "Boot-only execution flags must remain false")
    require(gem5_core.gem5Version == "24.1.0.3", "This configuration targets gem5 v24.1.0.3")
    requires(isa_required=ISA.X86,
             coherence_protocol_required=CoherenceProtocol.MESI_TWO_LEVEL, kvm_required=True)

    lock_path = project_path(execution["resource_lock"])
    resource_lock = json.loads(lock_path.read_text(encoding="utf-8"))
    require(resource_lock.get("schema_version") == 1
            and resource_lock.get("kind") == "project1-parsec-resource-acquisition"
            and resource_lock.get("status") == "acquisition_only", "Invalid acquisition lock")
    entries = resource_lock.get("resources", [])
    require(len(entries) == 2 and {entry.get("role") for entry in entries} == {"kernel", "disk"},
            "Both acquired resources are required")
    expected = {
        "kernel": ("x86-linux-kernel-4.19.83", 24487616, "28228eac2eea81ee3ce36305b7641c18"),
        "disk": ("x86-parsec", 25769803776, "19131e62c5b10f137948ec5975391477"),
    }
    paths = {}
    for entry in entries:
        role = entry["role"]
        identity, length, md5 = expected[role]
        require(entry.get("id") == identity and entry.get("size_bytes") == length
                and entry.get("expected_md5") == entry.get("md5") == md5
                and re.fullmatch(r"[0-9a-f]{64}", entry.get("sha256", "")),
                "Unexpected acquired metadata for {}".format(role))
        path = project_path(entry["local_path"])
        require(not path.is_symlink() and path.is_file() and path.stat().st_size == length,
                "Missing or size-mismatched local {}: {}".format(role, path))
        if role == "disk":
            require(entry.get("root_partition") == "1", "Disk root partition must be '1'")
        paths[role] = path.resolve()

    guest_path = project_path(execution["guest_script"])
    guest_bytes = guest_path.read_bytes()
    guest_script = guest_bytes.decode("utf-8")
    require(guest_script.strip(), "Guest inventory script is empty")
    output = Path(m5.options.outdir)
    write_record(output / "inventory-request.json", {
        "schema_version": 1, "purpose": profile["purpose"], "gem5_version": gem5_core.gem5Version,
        "profile_path": str(profile_path), "profile": profile,
        "resource_lock_path": str(lock_path.resolve()), "resource_lock": resource_lock,
        "resource_paths": {role: str(path) for role, path in paths.items()},
        "resource_verification": "Previously verified acquisition hashes; this run rechecks file sizes only.",
        "guest_script_path": str(guest_path.resolve()),
        "guest_script_sha256": hashlib.sha256(guest_bytes).hexdigest(),
        "statistics_purpose": "Boot diagnostics only; not O3, ROI, cache-performance or power measurements.",
    })

    processor = SimpleProcessor(cpu_type=CPUTypes.KVM, isa=ISA.X86, num_cores=hardware["cores"])
    for cpu in processor.get_cores():
        cpu.get_simobject().numThreads = hardware["threads_per_core"]
        cpu.get_simobject().usePerf = execution["use_perf"]
    # The pinned MESI L1 component disables prefetching. One L2 bank means 256 KiB total.
    cache = MESITwoLevelCacheHierarchy(**{key: hardware["cache"][key] for key in (
        "l1i_size", "l1i_assoc", "l1d_size", "l1d_assoc", "l2_size", "l2_assoc", "num_l2_banks")})
    memory = SingleChannelSimpleMemory(**{key: hardware["memory"][key] for key in (
        "latency", "latency_var", "bandwidth", "size")})
    board = X86Board(clk_freq=hardware["clock"], processor=processor,
                     memory=memory, cache_hierarchy=cache)
    board.cache_line_size = hardware["cache_line_bytes"]
    board.set_kernel_disk_workload(
        kernel=KernelResource(local_path=str(paths["kernel"])),
        disk_image=DiskImageResource(local_path=str(paths["disk"]), root_partition="1"),
        readfile_contents=guest_script,
    )
    # Simulator/stdlib creates Root and KVM event queues and sets a 1 ms quantum.
    # KVM uses atomic_noncaching; there is no CPU switch or benchmark launch here.
    simulator = Simulator(board=board)
    simulator.run()
    cause = simulator.get_last_exit_event_cause()
    write_record(output / "inventory-exit.json", {
        "schema_version": 1,
        "exit_event": ExitEvent.translate_exit_status(cause).name,
        "cause": cause, "code": int(simulator.get_last_exit_event_code()),
        "tick": int(simulator.get_current_tick()),
    })
    # The host runner evaluates the exit AND the flushed guest console after gem5 exits.


# gem5 executes configuration files with __name__ set to '__m5_main__'.
if __name__ == "__m5_main__":
    main()
