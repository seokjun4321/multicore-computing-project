"""Measurement contracts shared by the gem5 host runner and simulator configuration."""

from collections import Counter
from copy import deepcopy
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
from pathlib import Path
import shlex

ROOT = Path(__file__).resolve().parents[1]
GEM5_COMMIT = "b9da2bfe1e21f6efa2730edd4e80e58c5d965458"
GEM5_VERSION = "24.1.0.3"
EVENT_ORDER = ["EXIT", "WORKBEGIN", "WORKEND", "EXIT"]
MATRIX_CONFIGS = {(1, 4), (4, 2), (4, 4), (4, 8), (8, 4)}
MATRIX_BENCHMARKS = ("blackscholes", "canneal", "freqmine", "streamcluster")
WIDTH_PARAMETERS = ("fetchWidth", "issueWidth", "commitWidth")
REFERENCE_PURPOSE = "blackscholes_full_roi_reference"
MATRIX_PURPOSE = "parsec_full_roi_matrix"
ARCHIVED_REFERENCE_PURPOSE = "m2_blackscholes_full_roi_pilot"
ARCHIVED_MATRIX_PURPOSE = "m2_parsec_full_roi_matrix"
MATRIX_GUEST = "scripts/run_guest_benchmark.sh"
THREADED_BOOT_STRATEGY = "threaded_kvm_checkpoint_then_single_queue_o3"
THREADED_BOOT_GUARD = "0.015"
THREADED_BOOT_QUANTUM_TICKS = 10 ** 9


def matrix_profile(base, benchmark=None, cores=None, width=None):
    validate_profile(base)
    if (benchmark, cores, width) == (None, None, None):
        return base
    require(base["purpose"] == REFERENCE_PURPOSE and
            "l2_pipeline_model" in base["hardware"]["cache"],
            "Matrix overrides require the corrected L2 pilot profile")
    benchmark = base["workload"]["benchmark"] if benchmark is None else benchmark
    cores = base["hardware"]["cores"] if cores is None else cores
    width = base["hardware"]["cpu_parameters"]["fetchWidth"] if width is None else width
    profile = deepcopy(base)
    profile.update(purpose=MATRIX_PURPOSE, run_id=f"{benchmark}_c{cores}_w{width}_l2pipe10",
                   status="Problem 1 corrected-L2 full-ROI performance configuration")
    profile["workload"].update(benchmark=benchmark, workers=cores)
    profile["hardware"]["cores"] = cores
    if cores > 1:
        profile["execution"].update(
            boot_strategy=THREADED_BOOT_STRATEGY,
            boot_quantum_ticks=THREADED_BOOT_QUANTUM_TICKS,
            boot_guard_seconds=THREADED_BOOT_GUARD,
            event_queue_policy="Separate KVM queues only in the boot process; all O3 ROI objects use queue 0",
        )
    profile["hardware"]["cpu_parameters"].update(dict.fromkeys(WIDTH_PARAMETERS, width))
    profile["execution"]["guest_script"] = MATRIX_GUEST
    validate_profile(profile)
    return profile


def add_matrix_arguments(parser):
    parser.add_argument("--benchmark", choices=MATRIX_BENCHMARKS)
    parser.add_argument("--cores", type=int, choices=(1, 4, 8))
    parser.add_argument("--width", type=int, choices=(2, 4, 8))


def render_guest_script(source, profile):
    if profile["purpose"] != MATRIX_PURPOSE:
        return source
    shebang, script = source.split("\n", 1)
    workload = profile["workload"]
    guard = profile["execution"].get("boot_guard_seconds", "0")
    return (f"{shebang}\nWORKLOAD_BENCHMARK={shlex.quote(workload['benchmark'])}\n"
            f"WORKLOAD_WORKERS={workload['workers']}\nWORKLOAD_BOOT_GUARD={guard}\n{script}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    with Path(path).open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False, allow_nan=False)
        handle.write("\n")


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def project_path(value):
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def quantity(value, units):
    for unit, multiplier in sorted(units.items(), key=lambda item: len(item[0]), reverse=True):
        if isinstance(value, str) and value.endswith(unit):
            number = float(value[:-len(unit)]) * multiplier
            require(math.isfinite(number) and number > 0, "Quantity must be positive: " + value)
            return number
    raise ValueError("Unsupported quantity: " + str(value))


SIZE_UNITS = {"B": 1, "KiB": 1024, "MiB": 1024 ** 2, "GiB": 1024 ** 3}
TIME_UNITS = {"ps": 1, "ns": 1000, "us": 10 ** 6, "ms": 10 ** 9, "s": 10 ** 12}


def validate_profile(profile, *, archived=False):
    purpose = profile.get("purpose")
    reference_purpose = ARCHIVED_REFERENCE_PURPOSE if archived else REFERENCE_PURPOSE
    matrix_purpose = ARCHIVED_MATRIX_PURPOSE if archived else MATRIX_PURPOSE
    require(profile.get("schema_version") == 1 and
            purpose in (reference_purpose, matrix_purpose), "Unsupported gem5 measurement profile purpose")
    require(profile.get("gem5_version") == GEM5_VERSION and
            profile.get("gem5_commit") == GEM5_COMMIT, "Unexpected gem5 pin")
    h, w, e = profile["hardware"], profile["workload"], profile["execution"]
    if purpose == matrix_purpose:
        guest_script = "scripts/m2_guest_parsec.sh" if archived else MATRIX_GUEST
    else:
        guest_script = ("scripts/m2_guest_blackscholes.sh" if archived
                        else "scripts/run_guest_blackscholes.sh")
    require(e["guest_script"] == guest_script, "Unexpected guest script path for this workload")
    require(w["benchmark"] in MATRIX_BENCHMARKS and w["input"] == "simsmall" and
            w["build"] == "amd64-linux.gcc-hooks" and w["workers"] == h["cores"],
            "Expected a supported simsmall/gcc-hooks workload with one worker per core")
    require(h["isa"] == "X86" and h["boot_cpu"] == "KVM" and h["measurement_cpu"] == "O3",
            "Unexpected X86 boot CPU or O3 measurement CPU")
    p = h["cpu_parameters"]
    width = p["fetchWidth"]
    require(p["numThreads"] == 1 and all(p[key] == width for key in WIDTH_PARAMETERS),
            "Expected equal fetch/issue/commit widths and no SMT")
    if purpose == matrix_purpose:
        require((h["cores"], width) in MATRIX_CONFIGS and
                "l2_pipeline_model" in h["cache"], "Unsupported corrected-L2 matrix configuration")
        if h["cores"] > 1:
            require(e.get("boot_strategy") == THREADED_BOOT_STRATEGY and
                    e.get("boot_quantum_ticks") == THREADED_BOOT_QUANTUM_TICKS and
                    e.get("boot_guard_seconds") == THREADED_BOOT_GUARD,
                    "Multicore requires threaded KVM boot followed by single-queue O3 restore")
    else:
        require((w["benchmark"], h["cores"], width) == ("blackscholes", 1, 4),
                "The legacy pilot is blackscholes c1w4")
    require(all(isinstance(value, (int, bool)) and value > 0 for value in p.values()),
            "CPU parameters must be positive integers/true booleans")
    require(h["tick_frequency_hz"] == 10 ** 12 and h["cache_line_bytes"] == 64 and
            h["coherence_protocol"] == "MESI_Two_Level", "Unexpected tick/cache/protocol contract")
    c = h["cache"]
    require(c["num_l2_banks"] == 1 and c["l1_start_index_bit"] == 6 and
            c["l2_start_index_bit"] == 6 and c["enable_prefetch"] is False and
            c["replacement_policy"] == "TreePLRURP", "Unexpected cache indexing/prefetch policy")
    if "l2_pipeline_model" in c:
        require(c["l2_pipeline_model"] == {
            "hit_response_cycles": 10,
            "data_array_ii_cycles": 1,
            "single_bank": True,
            "enable_resource_stalls": True,
            "scope": "direct_l2_cache_hits_and_data_array_initiations",
        }, "Unreviewed experimental L2 latency/throughput combination")
        require(profile.get("run_id") == f"{w['benchmark']}_c{h['cores']}_w{width}_l2pipe10",
                "Corrected-L2 run ID must identify the actual configuration")
    for kind in ("l1i", "l1d", "l2"):
        size = int(quantity(c[kind + "_size"], SIZE_UNITS))
        assoc = c[kind + "_assoc"]
        require(isinstance(assoc, int) and assoc > 0 and assoc & (assoc - 1) == 0,
                "TreePLRU associativity must be a positive power of two")
        sets = size // (64 * assoc)
        require(size % (64 * assoc) == 0 and sets > 1 and sets & (sets - 1) == 0,
                "Cache set count must be a power of two larger than one")
    require(h["memory"]["model"] == "SingleChannelDDR3_1600" and
            h["memory"]["interface"] == "DDR3_1600_8x8" and
            h["memory"]["channels"] == 1 and h["memory"]["size"] == "2GiB",
            "Expected the disclosed DDR3/2 GiB pilot model")
    quantity(h["clock"], {"Hz": 1, "kHz": 1000, "MHz": 10 ** 6, "GHz": 10 ** 9})
    require(e["use_perf"] is False and e["sim_quantum_ticks"] == 0 and
            e["instruction_limit"] is None and e["simulated_time_limit"] is None and
            e["power_thermal_metrics"] is False, "Unexpected execution/measurement limits")


def resources(profile):
    lock_path = project_path(profile["execution"]["resource_lock"])
    lock = read_json(lock_path)
    require(lock.get("schema_version") == 1 and
            lock.get("kind") == "project1-parsec-resource-acquisition" and
            lock.get("status") == "acquisition_only", "Invalid acquisition lock")
    expected = {
        "kernel": ("x86-linux-kernel-4.19.83", 24487616,
                   "28228eac2eea81ee3ce36305b7641c18",
                   "f1a296c98297e5b04b621ca0ad0eeddd2a916153613ffd5e5fd629deff5dcfc2"),
        "disk": ("x86-parsec", 25769803776,
                 "19131e62c5b10f137948ec5975391477",
                 "581f15b067019245377fa0a03ead430b9ce6cbc9674148aa9fbd5c091e3489b5"),
    }
    entries = lock.get("resources", [])
    require(len(entries) == 2 and {x.get("role") for x in entries} == set(expected),
            "Expected exactly the acquired kernel and disk")
    paths = {}
    for entry in entries:
        role = entry["role"]
        identity, size, md5, sha = expected[role]
        require(entry.get("id") == identity and entry.get("size_bytes") == size and
                entry.get("expected_md5") == entry.get("md5") == md5 and
                entry.get("sha256") == sha, "Acquisition identity/hash changed: " + role)
        path = project_path(entry["local_path"])
        require(not path.is_symlink() and path.is_file() and path.stat().st_size == size,
                "Missing or size-mismatched resource: " + str(path))
        if role == "disk":
            require(entry.get("root_partition") == "1", "Unexpected root partition")
        paths[role] = path.resolve()
    return lock, paths


def walk_objects(value, path="root"):
    if isinstance(value, dict):
        if isinstance(value.get("type"), str):
            yield path, value
        for key, child in value.items():
            yield from walk_objects(child, path + "." + key)
    elif isinstance(value, list):
        for i, child in enumerate(value):
            yield from walk_objects(child, "{}[{}]".format(path, i))


def inspect_configuration(path, profile, phase=None):
    """Check serialized parameters before spending time simulating the guest."""
    config = read_json(path)
    objects = list(walk_objects(config))
    h, c, p = profile["hardware"], profile["hardware"]["cache"], profile["hardware"]["cpu_parameters"]
    errors = []

    def check(ok, message):
        if not ok:
            errors.append(message)

    by_type = lambda kind: [(name, obj) for name, obj in objects if obj["type"] == kind]
    # X86O3CPU is the Python configuration class. It inherits the serialized
    # SimObject type BaseO3CPU; requiring type='X86O3CPU' would reject good runs.
    split_boot = profile["execution"].get("boot_strategy") == THREADED_BOOT_STRATEGY
    threaded = split_boot and phase == "boot"
    restored = split_boot and not threaded
    boot_cpus, o3 = by_type("X86KvmCPU"), by_type("BaseO3CPU")
    check(len(boot_cpus) == len(o3) == h["cores"], "KVM and O3 core counts differ from profile")
    for _, cpu in boot_cpus:
        check(cpu.get("usePerf") is False and cpu.get("numThreads") == 1 and
              cpu.get("switched_out") is restored, "Unexpected boot CPU state")
    for name, cpu in o3:
        for key, value in p.items():
            check(cpu.get(key) == value, name + "." + key + " differs from profile")
        check(cpu.get("switched_out") is not restored, "Unexpected O3 startup state")
        check(cpu.get("branchPred", {}).get("type") == "TournamentBP", "Unexpected branch predictor")
        check(isinstance(cpu.get("isa"), list) and len(cpu["isa"]) == 1 and
              cpu["isa"][0].get("type") == "X86ISA", "O3 must have exactly one X86 ISA context")
    if threaded:
        check(config.get("sim_quantum") == THREADED_BOOT_QUANTUM_TICKS, "Unexpected threaded boot quantum")
        check({obj.get("eventq_index") for _, obj in boot_cpus} == set(range(1, h["cores"] + 1)),
              "KVM CPUs must use distinct sequential bootstrap event queues")
        check(all(obj.get("eventq_index") == 0 for _, obj in objects if obj["type"] != "X86KvmCPU"),
              "Every non-KVM SimObject must use queue 0")
    else:
        check(config.get("sim_quantum") == 0, "Nonzero sim_quantum can shift ROI exits")
        check(all(obj.get("eventq_index") == 0 for _, obj in objects), "Every SimObject must use queue 0")
    board = config.get("board", {})
    check(board.get("cache_line_size") == 64, "Unexpected cache line size")
    check(board.get("exit_on_work_items") is True, "Work-item exit handling must be enabled")
    clock_hz = quantity(h["clock"], {"Hz": 1, "kHz": 1000, "MHz": 10 ** 6, "GHz": 10 ** 9})
    expected_period = round(h["tick_frequency_hz"] / clock_hz)
    check(board.get("clk_domain", {}).get("clock") == [expected_period], "Unexpected board clock period")
    caches = by_type("RubyCache")
    expected_caches = Counter((int(quantity(c[kind + "_size"], SIZE_UNITS)), c[kind + "_assoc"],
                              kind == "l1i", 6) for kind in ("l1i", "l1d", "l2")
                              for _ in range(1 if kind == "l2" else h["cores"]))
    observed_caches = Counter((obj.get("size"), obj.get("assoc"), obj.get("is_icache"),
                               obj.get("start_index_bit")) for _, obj in caches)
    check(observed_caches == expected_caches, "Cache size/associativity/role/index mismatch")
    for name, obj in caches:
        check(obj.get("replacement_policy", {}).get("type") == "TreePLRURP", name + " replacement policy changed")
    l1 = by_type("MESI_Two_Level_L1Cache_Controller")
    l2 = by_type("MESI_Two_Level_L2Cache_Controller")
    check(len(l1) == h["cores"] and len(l2) == 1, "Expected one L1 controller per core and one L2 bank")
    for name, obj in l1 + l2:
        check(obj.get("transitions_per_cycle") == c["transitions_per_cycle"], name + " transition bandwidth changed")
        check(obj.get("clk_domain") == "board.clk_domain", name + " is not on board clock")
    for name, obj in l1:
        check(obj.get("enable_prefetch") is False and obj.get("send_evictions") is True,
              name + " prefetch/eviction policy mismatch")
        for attribute, kind in (("L1Icache", "l1i"), ("L1Dcache", "l1d")):
            child = obj.get(attribute, {})
            check(isinstance(child, dict) and child.get("type") == "RubyCache" and
                  child.get("size") == int(quantity(c[kind + "_size"], SIZE_UNITS)) and
                  child.get("assoc") == c[kind + "_assoc"], name + "." + attribute + " ownership/config mismatch")
    for name, obj in l2:
        child = obj.get("L2cache", {})
        check(isinstance(child, dict) and child.get("type") == "RubyCache" and
              child.get("size") == int(quantity(c["l2_size"], SIZE_UNITS)) and
              child.get("assoc") == c["l2_assoc"], name + ".L2cache ownership/config mismatch")
        if "l2_pipeline_model" in c:
            check(child.get("resourceStalls") is True,
                  name + ".L2cache must enable data-array resource stalls")
            check(child.get("dataArrayBanks") == 1 and
                  child.get("dataAccessLatency") == 1,
                  name + ".L2cache must model one bank initiation per cycle")
            check(obj.get("l2_hit_data_latency") == 10,
                  name + ".l2_hit_data_latency must be 10 cycles")
    clocked_types = {"X86KvmCPU", "BaseO3CPU", "RubySystem", "RubySequencer", "SimpleNetwork", "Switch"}
    clock_references = {}
    for name, obj in objects:
        if obj["type"] in clocked_types:
            clock_references[name] = obj.get("clk_domain")
            check(obj.get("clk_domain") == "board.clk_domain", name + " is not on board clock")
    drams = by_type("DRAMInterface")
    check(len(drams) == 1 and len(by_type("MemCtrl")) == 1, "Expected one DDR3 channel/controller")
    for name, obj in drams:
        memory = h["memory"]
        expected = {"range": "0:{}".format(int(quantity(memory["size"], SIZE_UNITS))),
                    "device_size": int(quantity(memory["device_size"], SIZE_UNITS))}
        expected.update({key: memory[key] for key in
                         ("devices_per_rank", "ranks_per_channel", "banks_per_rank")})
        expected.update({key: round(quantity(memory[key], TIME_UNITS)) for key in
                         ("tCK", "tRCD", "tCL", "tRP", "tRFC")})
        for key, value in expected.items():
            check(obj.get(key) == value, name + "." + key + " differs from DDR3 pilot contract")
    summary = {
        "o3_objects": [name for name, _ in o3],
        "cpu_parameters": [{key: obj.get(key) for key in p} for _, obj in o3],
        "cache_objects": [{"path": name, "size": obj.get("size"), "assoc": obj.get("assoc"),
                           "start_index_bit": obj.get("start_index_bit")} for name, obj in caches],
        "all_event_queues_zero": all(obj.get("eventq_index") == 0 for _, obj in objects),
        "sim_quantum_ticks": config.get("sim_quantum"),
        "clock_period_ticks": expected_period,
        "effective_clock_hz": h["tick_frequency_hz"] / expected_period,
        "clock_references": clock_references,
        "memory_range": [obj.get("range") for _, obj in drams],
        "checked_object_count": len(objects),
    }
    return summary, errors


def validate_events(record, expected_cores=None):
    events = record.get("events", [])
    require(record.get("status") == "COMPLETE", "Simulation event record is incomplete")
    require([x.get("event") for x in events] == EVENT_ORDER, "Unexpected or incomplete ROI event order")
    require(all(x.get("code") == 0 for x in events), "Nonzero gem5 exit code")
    ticks = [x["tick"] for x in events]
    require(all(isinstance(tick, int) and tick >= 0 for tick in ticks) and
            ticks[0] <= ticks[1] < ticks[2] <= ticks[3], "Invalid ROI tick ordering")
    require(events[0].get("action") == "SWITCH_TO_O3" and
            events[1].get("action") == "RESET_STATS" and
            events[2].get("action") == "DUMP_STATS" and
            events[3].get("action") == "FINISH", "Unexpected ROI actions")
    paths = record.get("active_cpu_paths", [])
    count = len(paths)
    require(count in {1, 4, 8} and len(set(paths)) == count and
            (expected_cores is None or count == expected_cores) and
            record.get("active_cpu_types") == ["BaseO3CPU"] * count and
            record.get("active_cpu_python_classes") == ["X86O3CPU"] * count,
            "ROI was not measured on the expected distinct O3 cores")
    require(record.get("active_memory_mode") == "timing", "ROI must use timing memory mode")
    require(events[0].get("switch_complete_tick", ticks[1] + 1) <= ticks[1],
            "O3 switch did not complete before ROI")
    return ticks[1], ticks[2]


def read_stat_blocks(path):
    blocks, current, raw = [], None, []
    for line in Path(path).read_text(encoding="utf-8").splitlines(keepends=True):
        if "Begin Simulation Statistics" in line:
            require(current is None, "Nested/incomplete statistics dump")
            current, raw = {}, [line]
        elif "End Simulation Statistics" in line and current is not None:
            raw.append(line)
            blocks.append((current, "".join(raw)))
            current, raw = None, []
        elif current is not None:
            raw.append(line)
            fields = line.split()
            if len(fields) >= 2 and not line.lstrip().startswith("#"):
                require(fields[0] not in current, "Duplicate statistic key: " + fields[0])
                current[fields[0]] = fields[1]
    require(current is None and blocks, "No complete statistics dump")
    return blocks


def stat_number(stats, key, integer=False, positive=False):
    require(key in stats, "Missing required statistic: " + key)
    try:
        value = Decimal(stats[key])
    except InvalidOperation as error:
        raise ValueError("Invalid statistic: " + key) from error
    require(value.is_finite() and value >= 0 and (not positive or value > 0), "Invalid statistic value: " + key)
    if integer:
        require(value == value.to_integral_value(), "Nonintegral counter: " + key)
        return int(value)
    return float(value)


def select_roi_stats(path, event_record):
    begin, end = validate_events(event_record)
    blocks = read_stat_blocks(path)
    matches = [(i, values, raw) for i, (values, raw) in enumerate(blocks)
               if values.get("finalTick") == str(end) and values.get("simTicks") == str(end - begin)]
    require(len(matches) == 1, "Expected exactly one dump matching both ROI ticks and end tick")
    index, stats, raw = matches[0]
    frequency = stat_number(stats, "simFreq", integer=True, positive=True)
    require(frequency == 10 ** 12, "Unexpected global tick frequency")
    cpus = []
    for cpu_path in event_record["active_cpu_paths"]:
        cycles = stat_number(stats, cpu_path + ".numCycles", integer=True)
        insts = stat_number(stats, cpu_path + ".commitStats0.numInsts", integer=True)
        ops = stat_number(stats, cpu_path + ".commitStats0.numOps", integer=True)
        require(ops >= insts, "Retired operations are fewer than architectural instructions")
        require(cycles > 0 or ops == 0, "Inactive core retired operations without cycles")
        cpus.append({"path": cpu_path, "cycles": cycles, "architectural_instructions": insts,
                     "retired_operations": ops, "architectural_ipc": insts / cycles if cycles else None,
                     "operations_per_cycle": ops / cycles if cycles else None})
    cycles = sum(cpu["cycles"] for cpu in cpus)
    insts = sum(cpu["architectural_instructions"] for cpu in cpus)
    require(cycles > 0 and insts > 0, "ROI contains no committed work")
    return {
        "statistics_dump_index": index, "total_statistics_dumps": len(blocks),
        "roi_begin_tick": begin, "roi_end_tick": end, "roi_ticks": end - begin,
        "tick_frequency_hz": frequency, "roi_seconds": (end - begin) / frequency,
        "cpus": cpus,
        "core_cycles": cycles, "architectural_instructions": insts, "architectural_ipc": insts / cycles,
        "scope": "Full-system O3 statistics during the complete PARSEC ROI, including OS activity in that interval",
        "not_equated": "Global simInsts and architectural numInsts have different definitions; no equality assumed.",
    }, raw
