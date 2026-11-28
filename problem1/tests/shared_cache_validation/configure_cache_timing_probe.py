"""Small X86 SE probe: run same patched gem5 binary at 2 vs 10-cycle L2 direct hit.

Invocation (must be under gem5.opt, not CPython):
    gem5.opt --outdir=... --json-config=config.json --dump-config=config.ini \
        configure_cache_timing_probe.py --binary /abs/... --hit-cycles 10 --cores 1

The experiment is NOT the original FS/O3 project run. It exercises the same
patched MESI L2 controller and same memory/cache topology at low host cost.
"""
import argparse
import json
from pathlib import Path

import m5
from _m5 import core as gem5_core
from gem5.coherence_protocol import CoherenceProtocol
from gem5.components.boards.simple_board import SimpleBoard
from gem5.components.cachehierarchies.ruby.mesi_two_level_cache_hierarchy import MESITwoLevelCacheHierarchy
from gem5.components.memory.single_channel import SingleChannelDDR3_1600
from gem5.components.processors.simple_processor import SimpleProcessor
from gem5.components.processors.cpu_types import CPUTypes
from gem5.isas import ISA
from gem5.resources.resource import BinaryResource
from gem5.simulate.simulator import Simulator
from gem5.utils.requires import requires


class ExperimentalMESI(MESITwoLevelCacheHierarchy):
    def incorporate_cache(self, board):
        super().incorporate_cache(board)
        bits = int(board.get_cache_line_size()).bit_length() - 1
        if bits != 6:
            raise RuntimeError("Only 64-byte lines supported")
        self.ruby_system.clk_domain = board.get_clock_domain()
        for controller in self._l1_controllers:
            controller.L1Icache.start_index_bit = bits
            controller.L1Dcache.start_index_bit = bits
            controller.clk_domain = board.get_clock_domain()
            controller.enable_prefetch = False
        if len(self._l2_controllers) != 1:
            raise RuntimeError("Single shared L2 controller is required")
        for controller in self._l2_controllers:
            controller.clk_domain = board.get_clock_domain()
            controller.L2cache.start_index_bit = bits
            controller.L2cache.resourceStalls = True
            controller.L2cache.dataArrayBanks = 1
            controller.L2cache.dataAccessLatency = 1
            controller.l2_hit_data_latency = self._hit_cycles


def find_simobject_params(node, key, path=""):
    if isinstance(node, dict):
        if key in node:
            yield path, node
        for name, value in node.items():
            if isinstance(value, (dict, list)):
                yield from find_simobject_params(value, key, path + "." + str(name))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from find_simobject_params(value, key, path + "[" + str(index) + "]")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", type=Path, required=True)
    ap.add_argument("--hit-cycles", type=int, choices=(2, 10), required=True)
    ap.add_argument("--cores", type=int, choices=(1, 4), default=1)
    args = ap.parse_args()
    binary = args.binary.resolve(strict=True)
    requires(isa_required=ISA.X86,
             coherence_protocol_required=CoherenceProtocol.MESI_TWO_LEVEL)
    if gem5_core.gem5Version != "24.1.0.3":
        raise RuntimeError("Unexpected gem5 version: " + gem5_core.gem5Version)
    cache = ExperimentalMESI(
        l1d_size="32KiB", l1d_assoc=8,
        l1i_size="32KiB", l1i_assoc=8,
        l2_size="2MiB", l2_assoc=16, num_l2_banks=1)
    cache._hit_cycles = args.hit_cycles
    memory = SingleChannelDDR3_1600(size="2GiB")
    cpu = SimpleProcessor(cpu_type=CPUTypes.TIMING, isa=ISA.X86,
                          num_cores=args.cores)
    board = SimpleBoard(clk_freq="3GHz", processor=cpu,
                        memory=memory, cache_hierarchy=cache)
    board.cache_line_size = 64
    output = Path(m5.options.outdir)
    paths = [output / ("guest_core_%d.txt" % i) for i in range(args.cores)]
    resource = BinaryResource(local_path=str(binary))
    if args.cores == 1:
        board.set_se_binary_workload(binary=resource, stdout_file=paths[0])
    else:
        # gem5 v24.1.0.3 has set_se_binary_workload, but not
        # set_se_multi_binary_workload. First initialize SE mode and the
        # executable through the supported API. Then bind a distinct Process
        # with a distinct PID and output file to each core.
        board.set_se_binary_workload(binary=resource)
        from m5.objects import Process
        for core_index, core in enumerate(board.get_processor().get_cores()):
            proc = Process()
            proc.pid = 1000 + core_index
            proc.executable = str(binary)
            proc.cmd = [str(binary)]
            proc.output = str(paths[core_index])
            core.set_workload(proc)
    m5.ticks.setGlobalFrequency(10**12)
    sim = Simulator(board=board)
    sim._instantiate()
    config_path = output / "config.json"
    if not config_path.is_file():
        raise RuntimeError("Pass --json-config=config.json to gem5.opt")
    config = json.loads(config_path.read_text())
    controllers = list(find_simobject_params(config, "l2_hit_data_latency"))
    if len(controllers) != 1:
        raise RuntimeError("Expected exactly one L2 controller, saw %d" % len(controllers))
    ctrl_path, ctrl = controllers[0]
    l2_cache = ctrl.get("L2cache")
    if not isinstance(l2_cache, dict):
        raise RuntimeError("L2cache configuration not nested under controller")
    def intval(val):
        return int(str(val).strip())
    if intval(ctrl["l2_hit_data_latency"]) != args.hit_cycles:
        raise RuntimeError("L2 direct hit latency mismatch")
    for key, expected in (("dataAccessLatency", 1), ("dataArrayBanks", 1)):
        if intval(l2_cache.get(key, -1)) != expected:
            raise RuntimeError("L2 cache %s mismatch" % key)
    if str(l2_cache.get("resourceStalls")).lower() not in ("true", "1"):
        raise RuntimeError("L2 resource stalls are not enabled")
    manifest = {
        "schema": "cache-timing-se-probe-v1", "binary": str(binary),
        "cores": args.cores, "hit_response_cycles": args.hit_cycles,
        "expected_ii_cycles": 1, "configured_clock": "3GHz",
        "caveat": "TimingSimpleCPU SE; does not measure original FS O3 performance",
        "l2_controller_path": ctrl_path,
        "l2_settings": {
            "l2_hit_data_latency": ctrl["l2_hit_data_latency"],
            "L2cache.resourceStalls": l2_cache["resourceStalls"],
            "L2cache.dataAccessLatency": l2_cache["dataAccessLatency"],
            "L2cache.dataArrayBanks": l2_cache["dataArrayBanks"]}}
    (output / "cache_timing_probe_profile.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print("CACHE_TIMING_CONFIG_PROBE=PASS cores=%d hit=%d" % (args.cores, args.hit_cycles), flush=True)
    sim.run()
    print("CACHE_TIMING_PROBE_SIM_DONE tick=%d" % int(m5.curTick()), flush=True)


if __name__ == "__m5_main__":
    main()
