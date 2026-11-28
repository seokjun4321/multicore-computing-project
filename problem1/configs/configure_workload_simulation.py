#!/usr/bin/env python3
"""Pinned gem5 configuration for one complete PARSEC ROI on switched O3 cores."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import m5
from _m5 import core as gem5_core
from gem5.coherence_protocol import CoherenceProtocol
from gem5.components.boards.x86_board import X86Board
from gem5.components.boards.mem_mode import MemMode
from gem5.components.cachehierarchies.ruby.mesi_two_level_cache_hierarchy import MESITwoLevelCacheHierarchy
from gem5.components.memory.single_channel import SingleChannelDDR3_1600
from gem5.components.processors.cpu_types import CPUTypes
from gem5.components.processors.simple_core import SimpleCore
from gem5.components.processors.simple_switchable_processor import SimpleSwitchableProcessor
from gem5.components.processors.switchable_processor import SwitchableProcessor
from gem5.isas import ISA
from gem5.resources.resource import DiskImageResource, KernelResource
from gem5.simulate.exit_event import ExitEvent
from gem5.simulate.simulator import Simulator
from gem5.utils.requires import requires

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from gem5_measurement_contract import (  # noqa: E402
    EVENT_ORDER, GEM5_VERSION, THREADED_BOOT_STRATEGY, add_matrix_arguments, inspect_configuration,
    matrix_profile, project_path, read_json, render_guest_script, require, resources, sha256,
    validate_events, write_json,
)


class SingleQueueX86Board(X86Board):
    """Override the stdlib KVM queues/quantum before C++ objects are created.

    A nonzero simQuantum delays exitSimLoop(), including O3 ROI boundaries.
    Setting only quantum=0 while retaining multiple queues is invalid. Set
    ALL connected objects to queue 0 at the final pre-instantiation stage.
    Multicore measurements restore the post-switch O3 checkpoint onto this single queue.
    """

    def _pre_instantiate(self, full_system=None):
        root = super()._pre_instantiate(full_system=full_system)
        for obj in root.descendants():
            obj.eventq_index = 0
        root.sim_quantum = 0
        return root


class IndexedMESIHierarchy(MESITwoLevelCacheHierarchy):
    """Correct the pinned L1 helper's byte-count-as-index-bit setting."""

    def incorporate_cache(self, board):
        super().incorporate_cache(board)
        line = int(board.get_cache_line_size())
        require(line == 64, "This pilot requires 64-byte cache lines")
        index_bit = line.bit_length() - 1
        self.ruby_system.clk_domain = board.get_clock_domain()
        for controller in self._l1_controllers:
            controller.L1Icache.start_index_bit = index_bit
            controller.L1Dcache.start_index_bit = index_bit
            controller.clk_domain = board.get_clock_domain()
            controller.enable_prefetch = False
            require(bool(controller.send_evictions), "X86 O3 requires eviction notifications")
        for controller in self._l2_controllers:
            controller.clk_domain = board.get_clock_domain()
            l2_model = getattr(self, "_l2_pipeline_model", None)
            if l2_model:
                # dataAccessLatency=1 is ONLY the initiation resource occupancy.
                # In the patched MESI protocol, l2_hit_data_latency independently
                # delays direct-hit data responses by ten cycles.
                controller.L2cache.resourceStalls = True
                controller.L2cache.dataArrayBanks = 1
                controller.L2cache.dataAccessLatency = l2_model["data_array_ii_cycles"]
                controller.l2_hit_data_latency = l2_model["hit_response_cycles"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, default=Path(__file__).with_name("workload-reference.json"))
    add_matrix_arguments(parser)
    parser.add_argument("--guest-file", type=Path, help="Effective archived guest script from the runner")
    parser.add_argument("--phase", choices=("direct", "boot", "restore"), default="direct")
    parser.add_argument("--boot-record", type=Path)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--boot-host-elapsed", type=float, default=0)
    args = parser.parse_args()
    profile_path = args.profile.expanduser().resolve()
    profile = matrix_profile(read_json(profile_path), args.benchmark, args.cores, args.width)
    require(gem5_core.gem5Version == GEM5_VERSION, "This configuration targets gem5 v24.1.0.3")
    h = profile["hardware"]
    split_boot = profile["execution"].get("boot_strategy") == THREADED_BOOT_STRATEGY
    require(split_boot == (args.phase != "direct"), "Execution phase disagrees with boot strategy")
    restore = args.phase == "restore"
    require(not restore or (args.boot_record and args.checkpoint and args.boot_host_elapsed > 0),
            "O3 restore requires checkpoint, switch record, and total boot host time")
    require(args.phase != "boot" or args.checkpoint, "Bootstrap requires a new checkpoint path")
    requires(isa_required=ISA.X86, coherence_protocol_required=CoherenceProtocol.MESI_TWO_LEVEL,
             kvm_required=True)
    resource_lock, resource_paths = resources(profile)
    guest_path = args.guest_file or project_path(profile["execution"]["guest_script"])
    guest = guest_path.read_bytes().decode("utf-8")
    if args.guest_file is None:
        guest = render_guest_script(guest, profile)
    require(guest.strip(), "Empty guest script")
    output = Path(m5.options.outdir)
    write_json(output / "gem5-request.json", {
        "schema_version": 1, "profile": profile, "profile_sha256": sha256(profile_path),
        "resource_lock": resource_lock,
        "resource_paths": {key: str(value) for key, value in resource_paths.items()},
        "resource_verification": "Acquisition hashes preserved and metadata/file sizes rechecked; the 24 GiB disk is not rehashed on every run.",
        "guest_script_sha256": hashlib.sha256(guest.encode()).hexdigest(),
        "gem5_version": gem5_core.gem5Version,
    })

    if restore:
        processor = SwitchableProcessor({
            "start": [SimpleCore(cpu_type=CPUTypes.KVM, core_id=i, isa=ISA.X86) for i in range(h["cores"])],
            "switch": [SimpleCore(cpu_type=CPUTypes.O3, core_id=i, isa=ISA.X86) for i in range(h["cores"])],
        }, starting_cores="switch")
    else:
        processor = SimpleSwitchableProcessor(starting_core_type=CPUTypes.KVM,
                                              switch_core_type=CPUTypes.O3,
                                              isa=ISA.X86, num_cores=h["cores"])
    # Preserve the same serialized processor paths across the two processes.
    for core in processor._switchable_cores["start"]:
        boot_cpu = core.get_simobject()
        boot_cpu.usePerf = False
        boot_cpu.numThreads = 1
    for core in processor._switchable_cores["switch"]:
        for name, value in h["cpu_parameters"].items():
            setattr(core.get_simobject(), name, value)
    cache = IndexedMESIHierarchy(**{key: h["cache"][key] for key in
        ("l1i_size", "l1i_assoc", "l1d_size", "l1d_assoc", "l2_size", "l2_assoc", "num_l2_banks")})
    cache._l2_pipeline_model = h["cache"].get("l2_pipeline_model")
    memory = SingleChannelDDR3_1600(size=h["memory"]["size"])
    board_type = X86Board if args.phase == "boot" else SingleQueueX86Board
    board = board_type(clk_freq=h["clock"], processor=processor, memory=memory, cache_hierarchy=cache)
    if restore:
        board.set_mem_mode(MemMode.TIMING)
    board.cache_line_size = h["cache_line_bytes"]
    board.set_kernel_disk_workload(
        kernel=KernelResource(local_path=str(resource_paths["kernel"])),
        disk_image=DiskImageResource(local_path=str(resource_paths["disk"]), root_partition="1"),
        readfile_contents=guest,
        checkpoint=args.checkpoint if restore else None,
    )
    board.exit_on_work_items = True
    m5.ticks.setGlobalFrequency(h["tick_frequency_hz"])

    record = {"schema_version": 1, "status": "INCOMPLETE", "events": [],
              "active_cpu_paths": [], "active_cpu_types": [], "active_cpu_python_classes": [],
              "active_memory_mode": None,
              "statistics_policy": "Exactly one reset at WORKBEGIN, with before/after probe dumps at the same tick; one ROI dump at WORKEND; final automatic dump is not ROI data."}
    host_started = time.monotonic() - args.boot_host_elapsed
    simulator = None
    boot_record = None
    if restore:
        boot_record = read_json(args.boot_record)
        require(boot_record["status"] == "CHECKPOINT_WRITTEN" and len(boot_record["events"]) == 1,
                "Bootstrap did not produce one confirmed CPU-switch event")
        for key in ("events", "active_cpu_paths", "active_cpu_types", "active_cpu_python_classes", "active_memory_mode"):
            record[key] = boot_record[key]
        write_json(output / "gem5-restore.json", {"checkpoint_tick": boot_record["checkpoint_tick"],
                                                     "switch_event": record["events"][0]})

    def check_active_cores(expected_paths=None):
        cpus = [core.get_simobject() for core in processor.get_cores()]
        paths = [cpu.path() for cpu in cpus]
        types = [cpu.type for cpu in cpus]
        classes = [type(cpu).__name__ for cpu in cpus]
        require(types == ["BaseO3CPU"] * h["cores"] and classes == ["X86O3CPU"] * h["cores"],
                "Not all active cores are X86O3CPU")
        require(expected_paths is None or paths == expected_paths, "Restored O3 CPU paths changed")
        require(all(not cpu.switchedOut() for cpu in cpus), "O3 remains switched out")
        require(all(core.get_simobject().switchedOut() for core in processor._switchable_cores["start"]),
                "A boot CPU core is still active")
        require(board.getMemoryMode() == m5.params.allEnums["MemoryMode"]("timing").getValue(),
                "O3 measurement requires timing memory mode")
        record.update(active_cpu_paths=paths, active_cpu_types=types,
                      active_cpu_python_classes=classes, active_memory_mode="timing")

    def handle_event():
        cause = simulator.get_last_exit_event_cause()
        event = ExitEvent.translate_exit_status(cause).name
        entry = {"event": event, "cause": cause,
                 "code": int(simulator.get_last_exit_event_code()),
                 "tick": int(m5.curTick()), "host_elapsed_seconds": time.monotonic() - host_started}
        index = len(record["events"])
        record["events"].append(entry)
        require(index < len(EVENT_ORDER) and event == EVENT_ORDER[index],
                "Unexpected event sequence at step {}: {}".format(index, event))
        require(entry["code"] == 0, "Nonzero simulator event code")
        if index == 0:
            require(cause == "m5_exit instruction encountered", "Switch request must be a guest m5 exit")
            processor.switch()
            check_active_cores()
            entry.update(action="SWITCH_TO_O3", switch_complete_tick=int(m5.curTick()))
        elif index == 1:
            require([core.get_simobject().path() for core in processor.get_cores()] ==
                    record["active_cpu_paths"], "Active core changed before ROI")
            # A pair of dumps proves child network statistics are actually reset.
            # No simulated time or benchmark work is advanced between them.
            probe_tick = int(m5.curTick())
            m5.stats.dump()
            m5.stats.reset()
            # v24.1 suppresses a second global dump at the same tick, even
            # after reset. Invalidate only its dump cache so the zero-state
            # probe is freshly prepared without advancing simulated time.
            require(m5.stats.lastDump == probe_tick, "Unexpected pinned stats dump cache")
            m5.stats.lastDump = -1
            m5.stats.dump()
            require(int(m5.curTick()) == probe_tick, "Reset probe advanced simulated time")
            entry["network_reset_probe"] = "before_and_after"
            entry["action"] = "RESET_STATS"
        elif index == 2:
            m5.stats.dump()
            entry["action"] = "DUMP_STATS"
        else:
            require(cause == "m5_exit instruction encountered", "Final exit must be a guest m5 exit")
            entry["action"] = "FINISH"
        with (output / "gem5-events.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")
        print("GEM5_EVENT={} tick={} action={}".format(event, entry["tick"], entry["action"]), flush=True)
        if args.phase == "boot":
            require(index == 0, "The threaded bootstrap must exit before benchmark work")
            started = time.monotonic()
            m5.checkpoint(str(args.checkpoint))
            record["checkpoint_tick"] = int(m5.curTick())
            record["checkpoint_serialization_host_seconds"] = time.monotonic() - started
            require(record["checkpoint_tick"] >= entry["switch_complete_tick"], "Checkpoint predates switch completion")
            print("GEM5_BOOT_CHECKPOINT_TICK={}".format(record["checkpoint_tick"]), flush=True)
            return True
        return index == 3

    simulator = Simulator(board=board, on_exit_event={event: handle_event for event in ExitEvent})
    try:
        # This release's _instantiate does not run the guest. Check generated
        # config before boot, so bad parameters do not waste a full O3 run.
        simulator._instantiate()
        actual, errors = inspect_configuration(output / "config.json", profile, args.phase)
        write_json(output / "gem5-config-check.json", {"status": "FAIL" if errors else "PASS",
                                                    "errors": errors, "actual": actual})
        require(not errors, "Generated configuration mismatch: " + "; ".join(errors))
        if restore:
            check_active_cores(record["active_cpu_paths"])
            require(int(m5.curTick()) == boot_record["checkpoint_tick"], "Restored checkpoint tick differs from boot record")
            with (output / "gem5-events.jsonl").open("x", encoding="utf-8") as handle:
                handle.write(json.dumps(record["events"][0]) + "\n")
        print("GEM5_CONFIG_CHECK=PASS; PHASE={}; SIM_QUANTUM={}".format(args.phase, actual["sim_quantum_ticks"]), flush=True)
        simulator.run()
        if args.phase == "boot":
            record["status"] = "CHECKPOINT_WRITTEN"
        else:
            record["status"] = "COMPLETE"
            validate_events(record, h["cores"])
    except Exception as error:
        record["status"] = "FAIL"
        record["error"] = str(error)
        raise
    finally:
        write_json(output / "gem5-event-record.json", record)


if __name__ == "__m5_main__":
    main()
